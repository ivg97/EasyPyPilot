"""Task execution pipeline (M1: simple_fix profile).

Flow: triage -> implement -> verify -> report.
Every external side effect goes through the outbox channel.
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from string import Template
from uuid import uuid4

from easypypilot.application.agent_executor import AgentExecutor
from easypypilot.application.budget import BudgetService
from easypypilot.application.outbox import OutboxChannel
from easypypilot.application.ports import AgentRequest, AgentResult, CodingAgent, IncomingTask
from easypypilot.application.review import Reviewer, ReviewRequest, ReviewResult
from easypypilot.config.service import SettingsService
from easypypilot.domain.question import Question
from easypypilot.domain.states import InvalidTransitionError, TaskState
from easypypilot.domain.task import Task
from easypypilot.infrastructure.git.branch_strategy import plan_branch, task_ref
from easypypilot.infrastructure.git.forge.base import ChangeRequest
from easypypilot.infrastructure.git.forge.service import ForgeService
from easypypilot.infrastructure.git.workspaces import GitError, Workspace, WorkspaceManager
from easypypilot.infrastructure.observability.metrics import (
    observe_fix_attempts,
    observe_review_findings,
)
from easypypilot.infrastructure.sandbox.base import CommandRunner
from easypypilot.infrastructure.storage.artifacts import ArtifactStore
from easypypilot.infrastructure.storage.memory import MemoryStore
from easypypilot.infrastructure.storage.repositories.projects import Project, ProjectRepository
from easypypilot.infrastructure.storage.repositories.questions import QuestionRepository
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository
from easypypilot.infrastructure.trackers.yougile.mapper import (
    ParsedTask,
    parse_task_template,
    render_task_artifact,
)

COLUMN_BY_STATE = {
    "todo": "todo",
    "in_progress": "in_progress",
    "waiting": "waiting",
    "review": "review",
    "error": "error",
}

RESTARTABLE_STATES = frozenset(
    {TaskState.NEW, TaskState.QUEUED, TaskState.NEEDS_REWORK, TaskState.BLOCKED, TaskState.FAILED}
)


def extract_question(text: str) -> str | None:
    """Extract ``❓ ...`` lines from an agent answer."""
    lines = [
        line.strip() for line in text.splitlines() if line.strip().startswith("❓")
    ]
    if not lines:
        return None
    return "\n".join(lines)[:4000]


@dataclass
class PipelineDeps:
    settings: SettingsService
    tasks: TaskRepository
    projects: ProjectRepository
    channel: OutboxChannel
    agent: CodingAgent
    workspaces: WorkspaceManager
    forge: ForgeService
    artifacts: ArtifactStore
    prompts_dir: Path
    questions: QuestionRepository | None = None
    reviewer: Reviewer | None = None
    executor: AgentExecutor | None = None
    budget: BudgetService | None = None
    memory: MemoryStore | None = None
    sandbox: CommandRunner | None = None
    git_tokens: Mapping[str, str] = field(default_factory=dict)
    task_prefix: str = "EPP"


@dataclass
class PipelineResult:
    task_key: str
    ok: bool
    message: str
    change_url: str | None = None
    change_urls: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


@dataclass
class RepoWorkspace:
    """One project of a task: its worktree, branch plan and MR target."""

    project: Project
    workspace: Workspace
    base_branch: str
    target_branch: str


@dataclass
class VerifyResult:
    ok: bool
    report: str


class Pipeline:
    def __init__(self, deps: PipelineDeps) -> None:
        self._deps = deps

    def handle(self, incoming: IncomingTask) -> PipelineResult:
        parsed = parse_task_template(incoming.description_md)
        key = task_ref(
            incoming.display_id or incoming.external_id, self._deps.task_prefix
        )

        existing = self._deps.tasks.get_by_yougile(incoming.external_id)
        if existing is not None and existing.status not in RESTARTABLE_STATES:
            return PipelineResult(
                task_key=existing.key,
                ok=True,
                message=f"Задача уже в состоянии {existing.status.value}, пропускаю",
            )

        task = existing or Task(
            id=uuid4().hex,
            key=key,
            title=incoming.title,
            yougile_id=incoming.external_id,
            description_md=incoming.description_md,
        )
        if existing is not None and existing.status in {TaskState.BLOCKED, TaskState.FAILED}:
            task.requeue()
        self._deps.tasks.save(task)

        self._deps.artifacts.write(
            task.key, "task.md", render_task_artifact(incoming, parsed)
        )

        if not parsed.valid:
            self._transition(task, TaskState.WAITING_ANSWER)
            self._deps.tasks.save(task)
            text = "❓ Не хватает данных для запуска:\n" + "\n".join(
                f"- {problem}" for problem in parsed.problems
            )
            self._deps.channel.comment(incoming.external_id, text)
            self._deps.channel.move(incoming.external_id, "todo")
            self._deps.channel.notify(f"{task.key}: нужны уточнения по задаче")
            return PipelineResult(task_key=task.key, ok=False, message="needs clarification")

        if task.status is TaskState.NEW:
            self._transition(task, TaskState.TRIAGED)
            self._deps.tasks.save(task)

        if self._deps.budget is not None and not self._deps.budget.can_start_task():
            return self._fail(
                task,
                "Месячный бюджет на платные API исчерпан",
                "Измени budget.mode / budget.monthly_limit_usd или дождись нового месяца.",
            )

        projects, missing = self._resolve_projects(parsed.projects)
        if missing:
            return self._fail(
                task,
                "Проекты не найдены в реестре",
                "Нет проектов: " + ", ".join(missing),
            )
        if not projects:
            return self._fail(
                task,
                "Не удалось выбрать проекты",
                "Укажи проекты в разделе «Проект» или настрой реестр проектов.",
            )

        task_type = parsed.options.get("тип", "feature")
        explicit_branch = parsed.options.get("ветка")
        no_push = parsed.options.get("пуш", "").lower() in {"не делать", "нет"}
        no_commit = (
            parsed.options.get("коммиты", "").lower() in {"не делать", "нет"}
            or bool(explicit_branch)  # a commit on a detached HEAD would be lost
        )
        base_override = parsed.options.get("ветка от")
        primary_plan = plan_branch(
            external_id=incoming.display_id or incoming.external_id,
            title=incoming.title,
            task_type=task_type,
            strategy=projects[0].strategy,
            default_branch=projects[0].default_branch,
            develop_branch=projects[0].develop_branch,
            task_prefix=self._deps.task_prefix,
        )
        branch_name = explicit_branch or primary_plan.name

        task.projects = [project.name for project in projects]
        task.task_type = task_type
        task.profile = parsed.options.get("профиль") or (
            "simple_fix" if task_type in {"docs", "chore"} else "feature"
        )
        self._deps.tasks.save(task)

        flags: list[str] = []
        if no_commit:
            flags.append("без коммитов")
        if no_push:
            flags.append("без push")
        self._deps.channel.comment(
            incoming.external_id,
            f"▶ {task.key}: беру в работу\n"
            f"Проекты: {', '.join(project.name for project in projects)}\n"
            f"Ветка: {branch_name}"
            + (f"\nОграничения: {', '.join(flags)}" if flags else ""),
        )
        self._deps.channel.move(incoming.external_id, "in_progress")

        units: list[RepoWorkspace] = []
        for project in projects:
            plan = plan_branch(
                external_id=incoming.display_id or incoming.external_id,
                title=incoming.title,
                task_type=task_type,
                strategy=project.strategy,
                default_branch=project.default_branch,
                develop_branch=project.develop_branch,
                task_prefix=self._deps.task_prefix,
            )
            if explicit_branch:
                base_branch = explicit_branch
                target_branch = explicit_branch
            else:
                base_branch = base_override or plan.base
                target_branch = base_override or plan.target
            try:
                workspace = self._deps.workspaces.prepare(
                    project_name=project.name,
                    project_path=project.path,
                    task_key=task.key,
                    branch=branch_name,
                    base_branch=base_branch,
                    detach=bool(explicit_branch),
                )
            except GitError as exc:
                return self._fail(
                    task,
                    f"Не удалось подготовить рабочую копию {project.name}",
                    str(exc),
                )
            units.append(
                RepoWorkspace(
                    project=project,
                    workspace=workspace,
                    base_branch=base_branch,
                    target_branch=target_branch,
                )
            )

        self._transition(task, TaskState.IMPLEMENTING)
        self._deps.tasks.save(task)

        dialog = self._deps.artifacts.read(task.key, "questions.md")
        all_projects = ", ".join(project.name for project in projects)
        agents_used: set[str] = set()

        for unit in units:
            session_id = (
                self._deps.artifacts.read(
                    task.key, f"session.{unit.project.name}.txt"
                ).strip()
                or None
            )
            prompt = self._render_prompt(
                task,
                incoming,
                parsed,
                unit.workspace.path,
                template_name="continue.md" if dialog else "implement.md",
                dialog=dialog,
                project_name=unit.project.name,
                repositories=all_projects,
                project_memory=(
                    self._deps.memory.context(unit.project.name)
                    if self._deps.memory is not None
                    else ""
                ),
            )
            self._deps.artifacts.write(task.key, f"prompt.{unit.project.name}.md", prompt)
            request = AgentRequest(
                prompt=prompt,
                workspace=unit.workspace.path,
                timeout_seconds=int(self._deps.settings.get("agent.timeout_seconds")),
                model=self._deps.settings.get("agent.codex.model"),
            )
            result = self._invoke_agent(request, task, session_id, agents_used)
            run_id = uuid4().hex[:8]
            self._deps.artifacts.run_log(task.key, run_id).write_text(
                f"project={unit.project.name}\nexit_code={result.exit_code}\n\n"
                f"{result.summary}\n",
                encoding="utf-8",
            )
            self._remember_session(task, unit.project.name, result)
            waiting = self._maybe_wait_for_answer(
                task, incoming, result, project_name=unit.project.name
            )
            if waiting is not None:
                return waiting
            if not result.ok:
                return self._fail(
                    task,
                    f"Агент завершился с ошибкой в {unit.project.name} "
                    f"(exit {result.exit_code})",
                    result.summary,
                )
            self._finalize_workspace(
                task,
                unit,
                f"{task.key}: {incoming.title} ({unit.project.name})",
                no_commit=no_commit,
            )

        self._transition(task, TaskState.VERIFYING)
        self._deps.tasks.save(task)
        verify = self._verify_many(units)
        self._deps.artifacts.write(task.key, "test_report.md", verify.report)
        if not verify.ok:
            return self._fail(task, "Проверки не прошли", verify.report)

        review: ReviewResult | None = None
        if task.profile == "feature":
            if self._deps.reviewer is None:
                return self._fail(
                    task, "Ревьюер не настроен, а профиль задачи требует ревью"
                )
            max_fix = int(self._deps.settings.get("autonomy.max_fix_attempts"))
            while True:
                self._transition(task, TaskState.REVIEWING)
                self._deps.tasks.save(task)
                review = self._review(task, parsed, units, verify, agents_used)
                self._deps.artifacts.write(task.key, "review.md", review.summary)
                observe_review_findings([finding.severity for finding in review.findings])
                if review.approved:
                    break
                if task.fix_attempts >= max_fix:
                    observe_fix_attempts(task.fix_attempts)
                    return self._fail(
                        task,
                        f"Ревью не одобрило изменения после {task.fix_attempts} исправлений",
                        review.summary,
                    )
                task.register_fix()
                self._transition(task, TaskState.FIXING)
                self._deps.tasks.save(task)
                for unit in units:
                    fix_request = AgentRequest(
                        prompt=self._render_fix_prompt(
                            task,
                            review,
                            verify,
                            unit.workspace.path,
                            project_name=unit.project.name,
                        ),
                        workspace=unit.workspace.path,
                        timeout_seconds=int(self._deps.settings.get("agent.timeout_seconds")),
                        model=self._deps.settings.get("agent.codex.model"),
                    )
                    fix_result = self._invoke_agent(
                        fix_request, task, None, agents_used, capability="fix"
                    )
                    fix_run_id = uuid4().hex[:8]
                    self._deps.artifacts.run_log(task.key, fix_run_id).write_text(
                        f"project={unit.project.name}\nexit_code={fix_result.exit_code}\n\n"
                        f"{fix_result.summary}\n",
                        encoding="utf-8",
                    )
                    self._remember_session(task, unit.project.name, fix_result)
                    waiting = self._maybe_wait_for_answer(
                        task, incoming, fix_result, project_name=unit.project.name
                    )
                    if waiting is not None:
                        observe_fix_attempts(task.fix_attempts)
                        return waiting
                    if not fix_result.ok:
                        observe_fix_attempts(task.fix_attempts)
                        return self._fail(
                            task,
                            f"Агент не смог исправить замечания в {unit.project.name} "
                            f"(exit {fix_result.exit_code})",
                            fix_result.summary,
                        )
                    self._finalize_workspace(
                        task,
                        unit,
                        f"{task.key}: fix review findings "
                        f"(round {task.fix_attempts}, {unit.project.name})",
                        no_commit=no_commit,
                    )
                self._transition(task, TaskState.VERIFYING)
                self._deps.tasks.save(task)
                verify = self._verify_many(units)
                self._deps.artifacts.append(
                    task.key,
                    "test_report.md",
                    f"\n\n---\n\n## Повторная проверка #{task.fix_attempts}\n\n{verify.report}",
                )
                if not verify.ok:
                    observe_fix_attempts(task.fix_attempts)
                    return self._fail(
                        task, "Проверки не прошли после исправлений", verify.report
                    )
            observe_fix_attempts(task.fix_attempts)

        notes: list[str] = []
        notes.extend(self._auto_transfer(task, parsed, units, no_commit=no_commit))
        change_urls: dict[str, str] = {}
        diff_stats: dict[str, str] = {}
        push_enabled = (
            bool(self._deps.settings.get("permissions.push_branch")) and not no_push
        )
        if explicit_branch:
            notes.append(
                f"Detached worktree от `{branch_name}`: изменения не закоммичены в ветку."
            )
        for unit in units:
            if push_enabled:
                try:
                    self._deps.workspaces.push(
                        unit.workspace,
                        token=self._deps.git_tokens.get(unit.project.forge),
                        username=(
                            "x-access-token" if unit.project.forge == "github" else "oauth2"
                        ),
                    )
                except GitError as exc:
                    notes.append(f"{unit.project.name}: ветка не запушена: {exc}")
            if no_push:
                change_urls[unit.project.name] = "не создавался: push отключён задачей"
            else:
                change_urls[unit.project.name] = self._deps.forge.create_change_request(
                    ChangeRequest(
                        project_name=unit.project.name,
                        forge=unit.project.forge,
                        remote_url=unit.project.remote_url or "",
                        base=unit.target_branch,
                        head=branch_name,
                        title=f"{task.key} [{unit.project.name}]: {incoming.title}",
                        body=f"Автоматические изменения EasyPyPilot по задаче {task.key}.",
                    )
                )
            try:
                diff_stats[unit.project.name] = self._deps.workspaces.diff_stat(
                    unit.workspace, unit.base_branch
                )
            except GitError:
                diff_stats[unit.project.name] = ""

        self._transition(task, TaskState.READY_FOR_REVIEW)
        self._deps.tasks.save(task)

        report = self._build_report(
            task=task,
            units=units,
            branch=branch_name,
            change_urls=change_urls,
            verify=verify,
            diff_stats=diff_stats,
            notes=notes,
            review=review,
            agents_used=sorted(agents_used),
            no_commit=no_commit,
        )
        self._deps.artifacts.write(task.key, "report.md", report)
        self._propose_memory(task, incoming, units, branch_name, change_urls, review, agents_used)
        self._deps.channel.comment(incoming.external_id, report)
        self._deps.channel.notify(f"{task.key}: готово к проверке")
        self._deps.channel.move(incoming.external_id, "review")

        return PipelineResult(
            task_key=task.key,
            ok=True,
            message="ready for review",
            change_url=next(iter(change_urls.values()), None),
            change_urls=change_urls,
            notes=notes,
        )

    # --- helpers ---------------------------------------------------------
    def _resolve_projects(self, names: list[str]) -> tuple[list[Project], list[str]]:
        wanted = [name for name in names if name.lower() != "auto"]
        if not wanted:
            return [project for project in self._deps.projects.list() if project.enabled], []
        found: list[Project] = []
        missing: list[str] = []
        for name in wanted:
            project = self._deps.projects.get(name)
            if project is None:
                missing.append(name)
            else:
                found.append(project)
        return found, missing

    def _render_prompt(
        self,
        task: Task,
        incoming: IncomingTask,
        parsed: ParsedTask,
        workspace: Path,
        *,
        template_name: str = "implement.md",
        dialog: str = "",
        project_name: str = "",
        repositories: str = "",
        project_memory: str = "",
    ) -> str:
        template_path = self._deps.prompts_dir / template_name
        template = (
            Template(template_path.read_text(encoding="utf-8"))
            if template_path.exists()
            else Template("$title\n\n$requirements\n\n$acceptance")
        )
        acceptance = "\n".join(f"- [ ] {item}" for item in parsed.acceptance)
        return template.safe_substitute(
            task_key=task.key,
            title=incoming.title,
            context=parsed.context,
            requirements=parsed.requirements,
            acceptance=acceptance or "—",
            projects=", ".join(parsed.projects) or "auto",
            workspace=str(workspace),
            task_file=str(self._deps.artifacts.task_dir(task.key) / "task.md"),
            dialog=dialog or "—",
            project_name=project_name or "—",
            repositories=repositories or project_name or "—",
            project_memory=project_memory or "—",
        )

    def _review(
        self,
        task: Task,
        parsed: ParsedTask,
        units: list[RepoWorkspace],
        verify: VerifyResult,
        agents_used: set[str],
    ) -> ReviewResult:
        assert self._deps.reviewer is not None
        chunks: list[str] = []
        for unit in units:
            try:
                diff = self._deps.workspaces.diff(unit.workspace, unit.base_branch)
            except GitError:
                diff = ""
            chunks.append(f"### {unit.project.name}\n```diff\n{diff}\n```")
        return self._deps.reviewer.review(
            ReviewRequest(
                task_key=task.key,
                title=task.title,
                requirements=parsed.requirements,
                acceptance=parsed.acceptance,
                diff="\n\n".join(chunks)[:30000],
                test_report=verify.report,
                workspace=units[0].workspace.path,
                exclude_agents=frozenset(agents_used),
                local_task_id=task.id,
            )
        )

    def _render_fix_prompt(
        self,
        task: Task,
        review: ReviewResult,
        verify: VerifyResult,
        workspace: Path,
        *,
        project_name: str = "",
    ) -> str:
        template_path = self._deps.prompts_dir / "fix.md"
        template = (
            Template(template_path.read_text(encoding="utf-8"))
            if template_path.exists()
            else Template("$findings")
        )
        findings = (
            "\n".join(f"- [{item.severity}] {item.text}" for item in review.findings)
            or review.summary
        )
        return template.safe_substitute(
            task_key=task.key,
            workspace=str(workspace),
            findings=findings,
            test_report=verify.report,
            project_name=project_name or "—",
        )

    def resume(self, task_key: str, answer: str) -> Task | None:
        """Answer the open question of a task and put it back into the queue."""
        task = self._deps.tasks.get_by_key(task_key)
        if task is None or self._deps.questions is None:
            return None
        question = self._deps.questions.get_open_by_task(task.id)
        if question is None or not self._deps.questions.answer(question.id, answer):
            return None

        self._deps.artifacts.append(
            task.key,
            "questions.md",
            f"\n### Ответ {datetime.now(UTC).isoformat()}\n{answer}\n",
        )
        task.requeue()
        self._deps.tasks.save(task)
        if task.yougile_id:
            self._deps.channel.comment(
                task.yougile_id, f"✅ Ответ получен, продолжаю:\n{answer[:1000]}"
            )
            self._deps.channel.move(task.yougile_id, "todo")
        return task

    def _remember_session(self, task: Task, project_name: str, result: AgentResult) -> None:
        if result.session_id:
            self._deps.artifacts.write(
                task.key, f"session.{project_name}.txt", result.session_id
            )

    def _maybe_wait_for_answer(
        self,
        task: Task,
        incoming: IncomingTask,
        result: AgentResult,
        *,
        project_name: str | None = None,
    ) -> PipelineResult | None:
        text = extract_question(result.summary)
        if not text:
            return None
        if project_name:
            text = f"[{project_name}] {text}"
        if self._deps.questions is None:
            return self._fail(task, "Агенту нужен ответ, но хранилище вопросов не настроено", text)

        question = Question(id=uuid4().hex, task_id=task.id, text=text)
        self._deps.questions.create(question)
        self._deps.artifacts.append(
            task.key,
            "questions.md",
            f"\n### Вопрос {question.asked_at.isoformat()}\n{text}\n",
        )
        if not self._transition(task, TaskState.WAITING_ANSWER):
            return self._fail(
                task, "Не удалось перевести задачу в ожидание ответа", text
            )
        self._deps.tasks.save(task)
        if incoming.external_id:
            self._deps.channel.comment(
                incoming.external_id,
                f"❓ {text}\n\nОтветьте комментарием к задаче или в Telegram.",
            )
            self._deps.channel.notify(f"{task.key}: нужен ответ на вопрос")
            self._deps.channel.move(incoming.external_id, "waiting")
        return PipelineResult(task_key=task.key, ok=False, message="waiting for answer")

    def _finalize_workspace(
        self, task: Task, unit: RepoWorkspace, message: str, *, no_commit: bool
    ) -> None:
        """Commit the worktree or refresh the patch artifact (no-commit mode)."""
        if not no_commit:
            self._deps.workspaces.commit_all(unit.workspace, message)
            return
        try:
            patch = self._deps.workspaces.diff(unit.workspace, unit.base_branch)
        except GitError:
            patch = ""
        self._deps.artifacts.write(
            task.key, f"changes.{unit.project.name}.patch", patch
        )

    def _invoke_agent(
        self,
        request: AgentRequest,
        task: Task,
        session_id: str | None,
        agents_used: set[str],
        *,
        capability: str = "implement",
    ) -> AgentResult:
        if self._deps.executor is not None:
            outcome = self._deps.executor.execute(
                request, capability=capability, task_id=task.id, session_id=session_id
            )
            agents_used.add(outcome.agent)
            return outcome.result
        resume = getattr(self._deps.agent, "resume", None)
        if session_id and callable(resume):
            return resume(request, session_id)
        return self._deps.agent.run(request)

    def _propose_memory(
        self,
        task: Task,
        incoming: IncomingTask,
        units: list[RepoWorkspace],
        branch: str,
        change_urls: dict[str, str],
        review: ReviewResult | None,
        agents_used: set[str],
    ) -> None:
        """Queue memory entries for human approval (never applied automatically)."""
        if self._deps.memory is None:
            return
        verdict = "не проводилось" if review is None else (
            "одобрено" if review.approved else "с замечаниями"
        )
        for unit in units:
            self._deps.memory.propose(
                unit.project.name,
                "decisions",
                f"Задача {task.key}: {incoming.title}\n"
                f"Ветка: {branch}\n"
                f"MR/PR: {change_urls.get(unit.project.name, '—')}\n"
                f"Ревью: {verdict}\n"
                f"Исполнители: {', '.join(sorted(agents_used)) or '—'}",
                source=task.key,
            )

    def _auto_transfer(
        self,
        task: Task,
        parsed: ParsedTask,
        units: list[RepoWorkspace],
        *,
        no_commit: bool,
    ) -> list[str]:
        """Apply the patch to the main checkout when the card explicitly asks.

        Requires ``permissions.apply_patch`` (default false): a card cannot
        write into the user's checkout on its own.
        """
        requested = parsed.options.get("перенос", "").strip().lower()
        if requested not in {"auto", "авто", "да", "патч", "применить"}:
            return []
        if not no_commit:
            return ["Перенос не нужен: изменения закоммичены в ветку."]
        if not bool(self._deps.settings.get("permissions.apply_patch")):
            return ["Перенос запрошен, но permissions.apply_patch=false."]

        notes: list[str] = []
        for unit in units:
            patch = self._deps.artifacts.file_path(
                task.key, f"changes.{unit.project.name}.patch"
            )
            if not patch.exists():
                notes.append(f"{unit.project.name}: патч не найден, перенос пропущен.")
                continue
            current = self._deps.workspaces.current_branch(unit.project.path)
            if current != unit.target_branch:
                notes.append(
                    f"{unit.project.name}: чекаут на `{current}`, ожидалась "
                    f"`{unit.target_branch}` — перенос пропущен."
                )
                continue
            check = subprocess.run(
                ["git", "apply", "--check", str(patch)],
                cwd=unit.project.path,
                capture_output=True,
                text=True,
            )
            if check.returncode != 0:
                notes.append(
                    f"{unit.project.name}: патч не применяется — "
                    f"{check.stderr.strip()[:500]}"
                )
                continue
            applied = subprocess.run(
                ["git", "apply", str(patch)],
                cwd=unit.project.path,
                capture_output=True,
                text=True,
            )
            if applied.returncode == 0:
                notes.append(
                    f"{unit.project.name}: патч применён в {unit.project.path} "
                    "(без коммита)."
                )
            else:
                notes.append(
                    f"{unit.project.name}: ошибка применения — "
                    f"{applied.stderr.strip()[:500]}"
                )
        return notes

    def _verify_many(self, units: list[RepoWorkspace]) -> VerifyResult:
        reports: list[str] = []
        for unit in units:
            result = self._verify(unit.project, unit.workspace.path)
            reports.append(f"## Проект {unit.project.name}\n\n{result.report}")
            if not result.ok:
                return VerifyResult(ok=False, report="\n\n".join(reports))
        return VerifyResult(ok=True, report="\n\n".join(reports))

    def _verify(self, project: Project, workspace: Path) -> VerifyResult:
        if not project.checks:
            return VerifyResult(ok=True, report="Проверки для проекта не настроены.")
        lines = [f"# Проверки проекта {project.name}", ""]
        for name, command in project.checks.items():
            try:
                if self._deps.sandbox is not None:
                    outcome = self._deps.sandbox.run(command, cwd=workspace, timeout=1800)
                    passed = outcome.returncode == 0
                    output = (outcome.stdout + outcome.stderr).strip()
                else:
                    completed = subprocess.run(
                        command,
                        shell=True,
                        cwd=workspace,
                        capture_output=True,
                        text=True,
                        timeout=1800,
                    )
                    passed = completed.returncode == 0
                    output = (completed.stdout + completed.stderr).strip()
            except subprocess.TimeoutExpired:
                passed = False
                output = "таймаут 1800 с"
            lines.extend(
                [
                    f"## {name}: {'OK' if passed else 'FAILED'}",
                    "```",
                    output[-4000:],
                    "```",
                    "",
                ]
            )
            if not passed:
                return VerifyResult(ok=False, report="\n".join(lines))
        return VerifyResult(ok=True, report="\n".join(lines))

    def _build_report(
        self,
        *,
        task: Task,
        units: list[RepoWorkspace],
        branch: str,
        change_urls: dict[str, str],
        verify: VerifyResult,
        diff_stats: dict[str, str],
        notes: list[str],
        review: ReviewResult | None = None,
        agents_used: list[str] | None = None,
        no_commit: bool = False,
    ) -> str:
        lines = [
            "## ✅ Готово к проверке",
            "",
            f"Задача: {task.key}",
            f"Ветка: `{branch}`",
            f"Проектов: {len(units)}",
            "",
            "Тесты: пройдены" if verify.ok else "Тесты: НЕ пройдены",
        ]
        if agents_used:
            lines.append(f"Исполнители: {', '.join(agents_used)}")
        if review is not None:
            verdict = "одобрено" if review.approved else "с замечаниями"
            lines.append(f"Ревью: {verdict} ({len(review.findings)} замечаний)")
            lines.append(f"Попыток исправления: {task.fix_attempts}")
        lines.append("")
        for unit in units:
            lines.append(f"### {unit.project.name}")
            lines.append(f"- Ветка: `{branch}` → `{unit.target_branch}`")
            lines.append(
                f"- MR/PR: {change_urls.get(unit.project.name, '—')}"
            )
            if no_commit:
                patch_path = self._deps.artifacts.file_path(
                    task.key, f"changes.{unit.project.name}.patch"
                )
                lines.append(f"- Патч: `{patch_path}`")
                lines.append(f"- Перенос проекта: `git apply {patch_path}`")
            stat = diff_stats.get(unit.project.name)
            if stat:
                lines.extend(["```", stat.strip(), "```"])
            lines.append("")
        if notes:
            lines.extend(["## Заметки", *[f"- {note}" for note in notes]])
        return "\n".join(lines)

    def _fail(self, task: Task, reason: str, details: str = "") -> PipelineResult:
        self._transition(task, TaskState.BLOCKED)
        self._deps.tasks.save(task)
        report = f"## ⚠️ Остановлено\n\n{reason}"
        if details:
            report += f"\n\n```\n{details[-4000:]}\n```"
        self._deps.artifacts.write(task.key, "report.md", report)
        if task.yougile_id:
            self._deps.channel.comment(task.yougile_id, report)
            self._deps.channel.move(task.yougile_id, "error")
        self._deps.channel.notify(f"{task.key}: {reason}")
        return PipelineResult(task_key=task.key, ok=False, message=reason)

    @staticmethod
    def _transition(task: Task, target: TaskState) -> bool:
        try:
            task.transition_to(target)
        except InvalidTransitionError:
            return False
        return True
