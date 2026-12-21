"""Independent AI review of a task's changes."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from string import Template
from typing import Protocol

from easypypilot.application.agent_executor import AgentExecutor
from easypypilot.application.ports import AgentRequest, CodingAgent

_VERDICT_RE = re.compile(r"^\s*VERDICT:\s*(?P<value>APPROVED|CHANGES_REQUIRED)", re.IGNORECASE)
_FINDING_RE = re.compile(
    r"^\s*[-*]\s*\[(?P<severity>critical|major|minor)\]\s*(?P<text>.+)$", re.IGNORECASE
)


@dataclass(frozen=True)
class ReviewFinding:
    severity: str
    text: str


@dataclass
class ReviewResult:
    approved: bool
    findings: list[ReviewFinding] = field(default_factory=list)
    summary: str = ""


@dataclass(frozen=True)
class ReviewRequest:
    task_key: str
    title: str
    requirements: str
    acceptance: list[str]
    diff: str
    test_report: str
    workspace: Path
    exclude_agents: frozenset[str] = field(default_factory=frozenset)
    local_task_id: str | None = None


class Reviewer(Protocol):
    name: str

    def review(self, request: ReviewRequest) -> ReviewResult: ...


def parse_review_output(text: str) -> ReviewResult:
    """Parse a reviewer answer.

    Expected format::

        VERDICT: APPROVED | CHANGES_REQUIRED
        FINDINGS:
        - [major] path/to/file.py: описание
    """
    approved = False
    verdict_seen = False
    findings: list[ReviewFinding] = []
    for line in text.splitlines():
        verdict = _VERDICT_RE.match(line)
        if verdict:
            verdict_seen = True
            approved = verdict.group("value").upper() == "APPROVED"
            continue
        finding = _FINDING_RE.match(line)
        if finding:
            findings.append(
                ReviewFinding(
                    severity=finding.group("severity").lower(),
                    text=finding.group("text").strip(),
                )
            )
    if not verdict_seen:
        findings.append(ReviewFinding("major", "Ревьюер не вернул VERDICT"))
        approved = False
    elif not approved and not findings:
        findings.append(ReviewFinding("major", "Изменения требуют доработки"))
    return ReviewResult(approved=approved, findings=findings, summary=text)


def render_review_prompt(request: ReviewRequest, prompts_dir: Path) -> str:
    template_path = prompts_dir / "review.md"
    template = (
        Template(template_path.read_text(encoding="utf-8"))
        if template_path.exists()
        else Template("$requirements\n\n$diff")
    )
    return template.safe_substitute(
        task_key=request.task_key,
        title=request.title,
        requirements=request.requirements,
        acceptance="\n".join(f"- [ ] {item}" for item in request.acceptance) or "—",
        diff=request.diff or "—",
        test_report=request.test_report or "—",
        workspace=str(request.workspace),
    )


class AgentReviewer:
    """Runs a review prompt through a coding agent and parses the verdict."""

    name = "agent-reviewer"

    def __init__(
        self,
        agent: CodingAgent,
        *,
        prompts_dir: Path,
        model: str | None = None,
        timeout_seconds: int = 1800,
    ) -> None:
        self._agent = agent
        self._prompts_dir = prompts_dir
        self._model = model
        self._timeout_seconds = timeout_seconds

    def review(self, request: ReviewRequest) -> ReviewResult:
        prompt = render_review_prompt(request, self._prompts_dir)
        result = self._agent.run(
            AgentRequest(
                prompt=prompt,
                workspace=request.workspace,
                model=self._model,
                timeout_seconds=self._timeout_seconds,
            )
        )
        return parse_review_output(result.summary)


class ExecutorReviewer:
    """Review through the agent router, excluding the implementing agents."""

    name = "executor-reviewer"

    def __init__(
        self,
        executor: AgentExecutor,
        *,
        prompts_dir: Path,
        model: str | None = None,
        timeout_seconds: int = 1800,
    ) -> None:
        self._executor = executor
        self._prompts_dir = prompts_dir
        self._model = model
        self._timeout_seconds = timeout_seconds

    def review(self, request: ReviewRequest) -> ReviewResult:
        prompt = render_review_prompt(request, self._prompts_dir)
        outcome = self._executor.execute(
            AgentRequest(
                prompt=prompt,
                workspace=request.workspace,
                model=self._model,
                timeout_seconds=self._timeout_seconds,
            ),
            capability="review",
            exclude=request.exclude_agents,
            task_id=request.local_task_id,
        )
        parsed = parse_review_output(outcome.result.summary)
        header = f"Исполнитель ревью: {outcome.agent} ({outcome.model or 'default'})"
        return ReviewResult(
            approved=parsed.approved,
            findings=parsed.findings,
            summary=f"{header}\n\n{parsed.summary}",
        )
