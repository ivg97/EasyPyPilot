from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from easypypilot.application.agent_executor import AgentExecutor
from easypypilot.application.budget import BudgetService
from easypypilot.application.outbox import OutboxChannel, OutboxDispatcher
from easypypilot.application.pipeline import Pipeline, PipelineDeps
from easypypilot.application.ports import AgentRequest, AgentResult, CodingAgent, IncomingTask
from easypypilot.application.review import (
    ExecutorReviewer,
    Reviewer,
    ReviewFinding,
    ReviewRequest,
    ReviewResult,
)
from easypypilot.config.service import SettingsService
from easypypilot.domain.agent import AgentInfo
from easypypilot.domain.states import TaskState
from easypypilot.infrastructure.git.forge.service import ForgeService
from easypypilot.infrastructure.git.workspaces import WorkspaceManager
from easypypilot.infrastructure.llm.registry import ModelRegistry
from easypypilot.infrastructure.llm.router import ModelRouter
from easypypilot.infrastructure.storage.artifacts import ArtifactStore
from easypypilot.infrastructure.storage.memory import MemoryStore
from easypypilot.infrastructure.storage.repositories.agents import AgentRepository
from easypypilot.infrastructure.storage.repositories.outbox import OutboxRepository
from easypypilot.infrastructure.storage.repositories.projects import Project, ProjectRepository
from easypypilot.infrastructure.storage.repositories.questions import QuestionRepository
from easypypilot.infrastructure.storage.repositories.runs import StatsRepository, StepRunRepository
from easypypilot.infrastructure.storage.repositories.settings import SettingsRepository
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository
from easypypilot.infrastructure.storage.repositories.usage import UsageRepository

ROOT = Path(__file__).resolve().parents[2]

TASK_MD = """\
## Контекст
Демо-задача.
## Требования
- Создать new_module.
## Критерии приёмки
- [ ] Модуль импортируется
## Проект
demo
"""


class FakeAgent:
    name = "fake"

    def __init__(
        self, filename: str | None = "new_module.py", summaries: list[str] | None = None
    ) -> None:
        self._filename = filename
        self._summaries = list(summaries or [])
        self.calls: list[AgentRequest] = []
        self.resumed: list[str] = []

    def run(self, request: AgentRequest) -> AgentResult:
        return self._execute(request)

    def resume(self, request: AgentRequest, session_id: str) -> AgentResult:
        self.resumed.append(session_id)
        return self._execute(request)

    def _execute(self, request: AgentRequest) -> AgentResult:
        self.calls.append(request)
        if self._filename:
            (request.workspace / self._filename).write_text("value = 1\n", encoding="utf-8")
        summary = self._summaries.pop(0) if self._summaries else "готово"
        return AgentResult(ok=True, exit_code=0, summary=summary, session_id="sess-1")


class FakeReviewer:
    name = "fake-reviewer"

    def __init__(self, verdicts: list[bool] | None = None) -> None:
        self._verdicts = list(verdicts or [True])
        self.requests: list[ReviewRequest] = []

    def review(self, request: ReviewRequest) -> ReviewResult:
        self.requests.append(request)
        approved = (
            self._verdicts.pop(0) if len(self._verdicts) > 1 else self._verdicts[0]
        )
        findings = [] if approved else [ReviewFinding("major", "исправь X")]
        summary = "VERDICT: APPROVED" if approved else (
            "VERDICT: CHANGES_REQUIRED\nFINDINGS:\n- [major] X"
        )
        return ReviewResult(approved=approved, findings=findings, summary=summary)


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-b", "main")
    git(path, "config", "user.email", "test@example.com")
    git(path, "config", "user.name", "Test")
    (path / "app.py").write_text("print('hi')\n", encoding="utf-8")
    git(path, "add", "-A")
    git(path, "commit", "-m", "init")
    git(path, "branch", "develop")
    return path


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return init_repo(tmp_path / "demo")


def make_pipeline(
    database,
    repo: Path,
    tmp_path: Path,
    *,
    agent: CodingAgent | None = None,
    check: str = "true",
    reviewer: Reviewer | None = None,
    projects: list[Project] | None = None,
    executor: AgentExecutor | None = None,
    budget: BudgetService | None = None,
    memory: MemoryStore | None = None,
    sandbox: object | None = None,
) -> tuple[Pipeline, OutboxRepository]:
    settings = SettingsService(SettingsRepository(database.session_factory))
    project_repository = ProjectRepository(database.session_factory)
    if projects is None:
        projects = [
            Project(
                name="demo",
                path=repo,
                forge="github",
                remote_url="git@github.com:owner/demo.git",
                default_branch="main",
                develop_branch="develop",
                strategy="gitflow",
                checks={"test": check},
            )
        ]
    for project in projects:
        project_repository.upsert(project)
    outbox = OutboxRepository(database.session_factory)
    deps = PipelineDeps(
        settings=settings,
        tasks=TaskRepository(database.session_factory),
        projects=project_repository,
        channel=OutboxChannel(outbox),
        agent=agent or FakeAgent(),
        workspaces=WorkspaceManager(tmp_path / "workspaces"),
        forge=ForgeService(),
        artifacts=ArtifactStore(tmp_path / "artifacts"),
        prompts_dir=ROOT / "prompts",
        questions=QuestionRepository(database.session_factory),
        reviewer=reviewer or FakeReviewer(),
        executor=executor,
        budget=budget,
        memory=memory,
        sandbox=sandbox,  # type: ignore[arg-type]
    )
    return Pipeline(deps), outbox


def incoming(task_id: str = "7", description: str = TASK_MD) -> IncomingTask:
    return IncomingTask(external_id=task_id, title="Добавить модуль", description_md=description)


def test_happy_path(database, repo: Path, tmp_path: Path) -> None:
    check = f'{sys.executable} -c "import new_module"'
    pipeline, outbox = make_pipeline(database, repo, tmp_path, check=check)

    result = pipeline.handle(incoming())

    assert result.ok, result.message
    assert result.change_url == (
        "https://github.com/owner/demo/compare/develop...feature/EPP-7-dobavit-modul"
    )
    workspace = tmp_path / "workspaces" / "EPP-7" / "demo"
    assert (workspace / "new_module.py").exists()
    assert "✅" in (tmp_path / "artifacts" / "EPP-7" / "report.md").read_text(encoding="utf-8")
    report = (tmp_path / "artifacts" / "EPP-7" / "report.md").read_text(encoding="utf-8")
    assert "git apply" not in report  # committed mode has no patch artifact

    task = TaskRepository(database.session_factory).get_by_yougile("7")
    assert task is not None
    assert task.status is TaskState.READY_FOR_REVIEW

    kinds = [row.kind for row in outbox.pending()]
    assert "yougile.comment" in kinds
    assert "yougile.move" in kinds
    assert "telegram.send" in kinds


def test_outbox_can_be_dispatched(database, repo: Path, tmp_path: Path) -> None:
    check = f'{sys.executable} -c "import new_module"'
    pipeline, outbox = make_pipeline(database, repo, tmp_path, check=check)
    pipeline.handle(incoming())

    sent: list[str] = []
    dispatcher = OutboxDispatcher(
        outbox,
        {
            "yougile.comment": lambda payload: sent.append("comment"),
            "yougile.move": lambda payload: sent.append("move"),
            "telegram.send": lambda payload: sent.append("telegram"),
        },
    )
    assert dispatcher.dispatch() == len(sent)
    assert outbox.pending() == []


def test_failed_checks_block_task(database, repo: Path, tmp_path: Path) -> None:
    check = f'{sys.executable} -c "import missing_module"'
    pipeline, outbox = make_pipeline(
        database, repo, tmp_path, agent=FakeAgent(filename=None), check=check
    )

    result = pipeline.handle(incoming())

    assert not result.ok
    task = TaskRepository(database.session_factory).get_by_yougile("7")
    assert task is not None
    assert task.status is TaskState.BLOCKED
    moves = [row.payload_json["column"] for row in outbox.pending() if row.kind == "yougile.move"]
    assert "error" in moves
    report = (tmp_path / "artifacts" / "EPP-7" / "report.md").read_text(encoding="utf-8")
    assert "Проверки не прошли" in report


def test_invalid_template_waits_for_answer(database, repo: Path, tmp_path: Path) -> None:
    pipeline, outbox = make_pipeline(database, repo, tmp_path)

    result = pipeline.handle(incoming(description="## Контекст\nТолько контекст\n"))

    assert not result.ok
    task = TaskRepository(database.session_factory).get_by_yougile("7")
    assert task is not None
    assert task.status is TaskState.WAITING_ANSWER
    moves = [row.payload_json["column"] for row in outbox.pending() if row.kind == "yougile.move"]
    assert moves == ["todo"]


def test_missing_project_is_blocked(database, repo: Path, tmp_path: Path) -> None:
    description = TASK_MD.replace("## Проект\ndemo", "## Проект\nunknown")
    pipeline, _ = make_pipeline(database, repo, tmp_path)

    result = pipeline.handle(incoming(description=description))

    assert not result.ok
    task = TaskRepository(database.session_factory).get_by_yougile("7")
    assert task is not None
    assert task.status is TaskState.BLOCKED


def test_multi_repo_task(database, repo: Path, tmp_path: Path) -> None:
    other = init_repo(tmp_path / "other")
    check = f'{sys.executable} -c "import new_module"'
    projects = [
        Project(
            name="demo",
            path=repo,
            forge="github",
            remote_url="git@github.com:owner/demo.git",
            default_branch="main",
            develop_branch="develop",
            strategy="gitflow",
            checks={"test": check},
        ),
        Project(
            name="other",
            path=other,
            forge="gitlab",
            remote_url="git@gitlab.com:group/other.git",
            default_branch="main",
            develop_branch="develop",
            strategy="gitflow",
            checks={"test": check},
        ),
    ]
    pipeline, _ = make_pipeline(
        database, repo, tmp_path, check=check, projects=projects
    )
    description = TASK_MD.replace("## Проект\ndemo", "## Проект\ndemo, other")

    result = pipeline.handle(incoming(description=description))

    assert result.ok, result.message
    assert set(result.change_urls) == {"demo", "other"}
    assert result.change_urls["demo"] == (
        "https://github.com/owner/demo/compare/develop...feature/EPP-7-dobavit-modul"
    )
    assert result.change_urls["other"] == (
        "https://gitlab.com/group/other/-/compare/develop...feature/EPP-7-dobavit-modul"
    )
    assert (tmp_path / "workspaces" / "EPP-7" / "demo" / "new_module.py").exists()
    assert (tmp_path / "workspaces" / "EPP-7" / "other" / "new_module.py").exists()
    report = (tmp_path / "artifacts" / "EPP-7" / "report.md").read_text(encoding="utf-8")
    assert "### demo" in report
    assert "### other" in report
    task = TaskRepository(database.session_factory).get_by_yougile("7")
    assert task is not None
    assert task.status is TaskState.READY_FOR_REVIEW


def test_feature_profile_runs_review(database, repo: Path, tmp_path: Path) -> None:
    check = f'{sys.executable} -c "import new_module"'
    reviewer = FakeReviewer([True])
    pipeline, _ = make_pipeline(
        database, repo, tmp_path, check=check, reviewer=reviewer
    )

    result = pipeline.handle(incoming())

    assert result.ok, result.message
    assert len(reviewer.requests) == 1
    report = (tmp_path / "artifacts" / "EPP-7" / "report.md").read_text(encoding="utf-8")
    assert "Ревью: одобрено" in report
    assert (tmp_path / "artifacts" / "EPP-7" / "review.md").exists()


def test_review_rejection_triggers_fix_and_recheck(database, repo: Path, tmp_path: Path) -> None:
    check = f'{sys.executable} -c "import new_module"'
    agent = FakeAgent()
    reviewer = FakeReviewer([False, True])
    pipeline, _ = make_pipeline(
        database, repo, tmp_path, agent=agent, check=check, reviewer=reviewer
    )

    result = pipeline.handle(incoming())

    assert result.ok, result.message
    assert len(agent.calls) == 2  # implement + fix
    assert len(reviewer.requests) == 2
    task = TaskRepository(database.session_factory).get_by_yougile("7")
    assert task is not None
    assert task.fix_attempts == 1
    assert task.status is TaskState.READY_FOR_REVIEW


def test_review_rejection_exhausts_attempts(database, repo: Path, tmp_path: Path) -> None:
    check = f'{sys.executable} -c "import new_module"'
    agent = FakeAgent()
    reviewer = FakeReviewer([False])
    pipeline, _ = make_pipeline(
        database, repo, tmp_path, agent=agent, check=check, reviewer=reviewer
    )

    result = pipeline.handle(incoming())

    assert not result.ok
    task = TaskRepository(database.session_factory).get_by_yougile("7")
    assert task is not None
    assert task.status is TaskState.BLOCKED
    assert task.fix_attempts == 3
    assert len(reviewer.requests) == 4  # initial review + one per fix attempt
    assert len(agent.calls) == 4


def test_simple_fix_profile_skips_review(database, repo: Path, tmp_path: Path) -> None:
    class ExplodingReviewer:
        name = "boom"

        def review(self, request: ReviewRequest) -> ReviewResult:
            raise AssertionError("ревьюер не должен вызываться для simple_fix")

    description = TASK_MD + "\n## Дополнительно\n- профиль: simple_fix\n"
    pipeline, _ = make_pipeline(
        database, repo, tmp_path, reviewer=ExplodingReviewer()  # type: ignore[arg-type]
    )

    result = pipeline.handle(incoming(description=description))

    assert result.ok, result.message


def test_question_pauses_task_and_answer_resumes_session(
    database, repo: Path, tmp_path: Path
) -> None:
    check = f'{sys.executable} -c "import new_module"'
    agent = FakeAgent(summaries=["❓ Вопрос: какой TTL использовать?", "готово"])
    pipeline, outbox = make_pipeline(
        database, repo, tmp_path, agent=agent, check=check
    )

    first = pipeline.handle(incoming())
    assert not first.ok
    tasks = TaskRepository(database.session_factory)
    task = tasks.get_by_yougile("7")
    assert task is not None
    assert task.status is TaskState.WAITING_ANSWER

    questions = QuestionRepository(database.session_factory)
    question = questions.get_open_by_task(task.id)
    assert question is not None
    assert "TTL" in question.text
    moves = [row.payload_json["column"] for row in outbox.pending() if row.kind == "yougile.move"]
    assert moves[-1] == "waiting"

    resumed = pipeline.resume("EPP-7", "TTL 600 секунд")
    assert resumed is not None
    assert resumed.status is TaskState.QUEUED

    second = pipeline.handle(incoming())
    assert second.ok, second.message
    assert agent.resumed == ["sess-1"]
    assert "TTL 600 секунд" in agent.calls[-1].prompt


def test_pipeline_processes_next_task_while_first_waits(
    database, repo: Path, tmp_path: Path
) -> None:
    check = f'{sys.executable} -c "import new_module"'
    agent = FakeAgent(summaries=["❓ Вопрос: что делать?", "готово"])
    pipeline, _ = make_pipeline(database, repo, tmp_path, agent=agent, check=check)

    first = pipeline.handle(incoming("7"))
    second = pipeline.handle(incoming("8"))

    assert first.message == "waiting for answer"
    assert second.ok, second.message
    tasks = TaskRepository(database.session_factory)
    assert tasks.get_by_yougile("7").status is TaskState.WAITING_ANSWER  # type: ignore[union-attr]
    assert tasks.get_by_yougile("8").status is TaskState.READY_FOR_REVIEW  # type: ignore[union-attr]


class LimitAgent:
    name = "limit"

    def __init__(self) -> None:
        self.calls = 0

    def run(self, request: AgentRequest) -> AgentResult:
        self.calls += 1
        return AgentResult(ok=False, exit_code=1, summary="usage limit reached")


def test_executor_falls_back_when_primary_hits_limit(
    database, repo: Path, tmp_path: Path
) -> None:
    settings = SettingsService(SettingsRepository(database.session_factory))
    settings.set("routing.policy", {"implement": ["codex", "opencode"], "fix": ["codex"]})
    agent_repo = AgentRepository(database.session_factory)
    agent_repo.upsert(AgentInfo(name="codex", kind="codex", executable="codex"))
    agent_repo.upsert(AgentInfo(name="opencode", kind="opencode", executable="opencode"))
    router = ModelRouter(settings, ModelRegistry(agent_repo))
    primary = LimitAgent()
    fallback = FakeAgent()
    executor = AgentExecutor(router, {"codex": primary, "opencode": fallback})
    check = f'{sys.executable} -c "import new_module"'

    pipeline, _ = make_pipeline(
        database, repo, tmp_path, check=check, executor=executor
    )
    result = pipeline.handle(incoming())

    assert result.ok, result.message
    assert primary.calls == 1
    assert len(fallback.calls) == 1
    report = (tmp_path / "artifacts" / "EPP-7" / "report.md").read_text(encoding="utf-8")
    assert "Исполнители: opencode" in report


def test_exhausted_budget_blocks_task(database, repo: Path, tmp_path: Path) -> None:
    settings = SettingsService(SettingsRepository(database.session_factory))
    usage = UsageRepository(database.session_factory)
    usage.record(
        task_id=None,
        provider="openrouter",
        model="m",
        tokens_in=0,
        tokens_out=0,
        cost_usd=101.0,
    )
    budget = BudgetService(settings, usage)

    pipeline, _ = make_pipeline(database, repo, tmp_path, budget=budget)
    result = pipeline.handle(incoming())

    assert not result.ok
    task = TaskRepository(database.session_factory).get_by_yougile("7")
    assert task is not None
    assert task.status is TaskState.BLOCKED


def test_successful_task_proposes_memory(database, repo: Path, tmp_path: Path) -> None:
    memory = MemoryStore(tmp_path / "memory")
    pipeline, _ = make_pipeline(database, repo, tmp_path, memory=memory)

    result = pipeline.handle(incoming())

    assert result.ok, result.message
    proposals = memory.list_pending("demo")
    assert len(proposals) == 1
    assert proposals[0].kind == "decisions"
    assert "EPP-7" in proposals[0].content


def test_project_memory_is_used_in_prompt(database, repo: Path, tmp_path: Path) -> None:
    memory = MemoryStore(tmp_path / "memory")
    memory.path("demo", "architecture").write_text("Используем FastAPI", encoding="utf-8")
    agent = FakeAgent()
    pipeline, _ = make_pipeline(database, repo, tmp_path, agent=agent, memory=memory)

    result = pipeline.handle(incoming())

    assert result.ok, result.message
    assert "Используем FastAPI" in agent.calls[0].prompt


def test_sandbox_runner_is_used_for_checks(
    database, repo: Path, tmp_path: Path
) -> None:
    from easypypilot.infrastructure.sandbox.base import CommandResult

    class FakeSandbox:
        def __init__(self) -> None:
            self.calls: list[tuple[str, Path]] = []

        def run(self, command: str, *, cwd: Path, timeout: int = 1800, env=None) -> CommandResult:
            self.calls.append((command, cwd))
            return CommandResult(returncode=0, stdout="ok")

    sandbox = FakeSandbox()
    pipeline, _ = make_pipeline(database, repo, tmp_path, sandbox=sandbox)

    result = pipeline.handle(incoming())

    assert result.ok, result.message
    assert sandbox.calls
    assert sandbox.calls[0][0] == "true"


class ReviewAgent:
    name = "review-agent"

    def __init__(self) -> None:
        self.calls = 0

    def run(self, request: AgentRequest) -> AgentResult:
        self.calls += 1
        return AgentResult(
            ok=True,
            exit_code=0,
            summary="VERDICT: APPROVED\nFINDINGS:\n- Замечаний нет",
        )


def test_review_uses_router_and_excludes_implementer(
    database, repo: Path, tmp_path: Path
) -> None:
    settings = SettingsService(SettingsRepository(database.session_factory))
    settings.set(
        "routing.policy",
        {"implement": ["codex"], "fix": ["codex"], "review": ["codex", "opencode"]},
    )
    agent_repo = AgentRepository(database.session_factory)
    agent_repo.upsert(AgentInfo(name="codex", kind="codex", executable="codex"))
    agent_repo.upsert(AgentInfo(name="opencode", kind="opencode", executable="opencode"))
    router = ModelRouter(settings, ModelRegistry(agent_repo))
    implementer = FakeAgent()
    review_agent = ReviewAgent()
    executor = AgentExecutor(
        router,
        {"codex": implementer, "opencode": review_agent},
        step_runs=StepRunRepository(database.session_factory),
    )
    reviewer = ExecutorReviewer(executor, prompts_dir=ROOT / "prompts")
    check = f'{sys.executable} -c "import new_module"'

    pipeline, _ = make_pipeline(
        database,
        repo,
        tmp_path,
        check=check,
        executor=executor,
        reviewer=reviewer,
    )

    result = pipeline.handle(incoming())

    assert result.ok, result.message
    assert len(implementer.calls) == 1  # только реализация
    assert review_agent.calls == 1  # ревью ушло в OpenCode
    report = (tmp_path / "artifacts" / "EPP-7" / "report.md").read_text(encoding="utf-8")
    assert "Ревью: одобрено" in report
    stats = StatsRepository(database.session_factory).model_task_stats()
    assert {item.agent for item in stats} == {"codex", "opencode"}


def test_no_commit_no_push_options(database, repo: Path, tmp_path: Path) -> None:
    description = TASK_MD + "\n## Дополнительно\n- коммиты не делать\n- не пушить\n"
    pipeline, _ = make_pipeline(database, repo, tmp_path)

    result = pipeline.handle(incoming(description=description))

    assert result.ok, result.message
    workspace = tmp_path / "workspaces" / "EPP-7" / "demo"
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "new_module.py" in status  # not committed
    patch = (tmp_path / "artifacts" / "EPP-7" / "changes.demo.patch").read_text(
        encoding="utf-8"
    )
    assert "new_module.py" in patch
    report = (tmp_path / "artifacts" / "EPP-7" / "report.md").read_text(encoding="utf-8")
    assert "push отключён задачей" in report
    patch_path = tmp_path / "artifacts" / "EPP-7" / "changes.demo.patch"
    assert f"git apply {patch_path}" in report
    assert f"Патч: `{patch_path}`" in report


def test_explicit_branch_uses_detached_worktree(
    database, repo: Path, tmp_path: Path
) -> None:
    subprocess.run(["git", "branch", "shared"], cwd=repo, check=True)
    description = (
        TASK_MD
        + "\n## Дополнительно\n- использовать ветку shared (править в ней)\n"
    )
    pipeline, _ = make_pipeline(database, repo, tmp_path)

    result = pipeline.handle(incoming(description=description))

    assert result.ok, result.message
    workspace = tmp_path / "workspaces" / "EPP-7" / "demo"
    head = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert head == "HEAD"  # detached: the main checkout keeps its branch
    assert (tmp_path / "artifacts" / "EPP-7" / "changes.demo.patch").exists()


class FixChangingAgent(FakeAgent):
    def __init__(self) -> None:
        super().__init__()
        self.round = 0

    def run(self, request: AgentRequest) -> AgentResult:
        self.round += 1
        self.calls.append(request)
        (request.workspace / "new_module.py").write_text(
            f"value = {self.round}\n", encoding="utf-8"
        )
        return AgentResult(ok=True, exit_code=0, summary="готово", session_id="sess-1")


def test_no_commit_applies_to_fix_loop(database, repo: Path, tmp_path: Path) -> None:
    check = f'{sys.executable} -c "import new_module"'
    reviewer = FakeReviewer([False, True])
    description = TASK_MD + "\n## Дополнительно\n- коммиты не делать\n"
    pipeline, _ = make_pipeline(
        database,
        repo,
        tmp_path,
        agent=FixChangingAgent(),
        check=check,
        reviewer=reviewer,
    )

    result = pipeline.handle(incoming(description=description))

    assert result.ok, result.message
    workspace = tmp_path / "workspaces" / "EPP-7" / "demo"
    log = subprocess.run(
        ["git", "log", "--oneline", "-3"],
        cwd=workspace,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "EPP-7" not in log  # no commits from the fix loop
    patch = (tmp_path / "artifacts" / "EPP-7" / "changes.demo.patch").read_text(
        encoding="utf-8"
    )
    assert "value = 2" in patch  # the fix round is included in the patch


def test_auto_transfer_requires_permission(database, repo: Path, tmp_path: Path) -> None:
    description = (
        TASK_MD + "\n## Дополнительно\n- коммиты не делать\n- перенос: auto\n"
    )
    pipeline, _ = make_pipeline(database, repo, tmp_path)

    result = pipeline.handle(incoming(description=description))

    assert result.ok, result.message
    report = (tmp_path / "artifacts" / "EPP-7" / "report.md").read_text(encoding="utf-8")
    assert "permissions.apply_patch=false" in report
    assert not (repo / "new_module.py").exists()


def test_auto_transfer_applies_patch_when_allowed(
    database, repo: Path, tmp_path: Path
) -> None:
    SettingsService(SettingsRepository(database.session_factory)).set(
        "permissions.apply_patch", True
    )
    git(repo, "checkout", "develop")
    description = (
        TASK_MD + "\n## Дополнительно\n- коммиты не делать\n- перенос: auto\n"
    )
    pipeline, _ = make_pipeline(database, repo, tmp_path)

    result = pipeline.handle(incoming(description=description))

    assert result.ok, result.message
    assert (repo / "new_module.py").exists()  # applied, not committed
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "new_module.py" in status
    report = (tmp_path / "artifacts" / "EPP-7" / "report.md").read_text(encoding="utf-8")
    assert "патч применён" in report


def test_auto_transfer_skips_wrong_branch(database, repo: Path, tmp_path: Path) -> None:
    SettingsService(SettingsRepository(database.session_factory)).set(
        "permissions.apply_patch", True
    )
    # main checkout stays on "main", while the MR target is "develop"
    description = (
        TASK_MD + "\n## Дополнительно\n- коммиты не делать\n- перенос: auto\n"
    )
    pipeline, _ = make_pipeline(database, repo, tmp_path)

    result = pipeline.handle(incoming(description=description))

    assert result.ok, result.message
    assert not (repo / "new_module.py").exists()
    report = (tmp_path / "artifacts" / "EPP-7" / "report.md").read_text(encoding="utf-8")
    assert "перенос пропущен" in report
