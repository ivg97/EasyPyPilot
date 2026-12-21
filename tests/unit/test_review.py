from __future__ import annotations

from pathlib import Path

from easypypilot.application.agent_executor import ExecutionOutcome
from easypypilot.application.ports import AgentRequest, AgentResult
from easypypilot.application.review import (
    AgentReviewer,
    ExecutorReviewer,
    ReviewRequest,
    parse_review_output,
)


def test_parse_approved() -> None:
    result = parse_review_output("Всё хорошо\nVERDICT: APPROVED")
    assert result.approved
    assert result.findings == []


def test_parse_changes_required_with_findings() -> None:
    text = (
        "Проверил.\n"
        "VERDICT: CHANGES_REQUIRED\n"
        "FINDINGS:\n"
        "- [critical] auth.py: утечка токена в лог\n"
        "- [minor] tests: нет теста на ошибку\n"
    )
    result = parse_review_output(text)
    assert not result.approved
    assert [(item.severity, item.text) for item in result.findings] == [
        ("critical", "auth.py: утечка токена в лог"),
        ("minor", "tests: нет теста на ошибку"),
    ]


def test_missing_verdict_is_not_approved() -> None:
    result = parse_review_output("Мне кажется, всё нормально.")
    assert not result.approved
    assert result.findings[0].severity == "major"


def test_agent_reviewer_renders_prompt_and_parses(tmp_path: Path) -> None:
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "review.md").write_text("Ревью $task_key\n```$diff```", encoding="utf-8")

    captured: list[AgentRequest] = []

    class StubAgent:
        name = "stub"

        def run(self, request: AgentRequest) -> AgentResult:
            captured.append(request)
            return AgentResult(ok=True, exit_code=0, summary="VERDICT: APPROVED")

    reviewer = AgentReviewer(StubAgent(), prompts_dir=prompts)
    result = reviewer.review(
        ReviewRequest(
            task_key="EPP-1",
            title="t",
            requirements="r",
            acceptance=["a"],
            diff="diff text",
            test_report="ok",
            workspace=tmp_path,
        )
    )

    assert result.approved
    assert "EPP-1" in captured[0].prompt
    assert "diff text" in captured[0].prompt


def test_executor_reviewer_routes_with_exclusions(tmp_path: Path) -> None:
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "review.md").write_text("Ревью $task_key", encoding="utf-8")

    class StubExecutor:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        def execute(
            self,
            request: AgentRequest,
            *,
            capability: str = "implement",
            task_id: str | None = None,
            session_id: str | None = None,
            exclude: frozenset[str] | set[str] = frozenset(),
        ) -> ExecutionOutcome:
            self.calls.append(
                {
                    "capability": capability,
                    "exclude": set(exclude),
                    "prompt": request.prompt,
                    "task_id": task_id,
                }
            )
            return ExecutionOutcome(
                AgentResult(ok=True, exit_code=0, summary="VERDICT: APPROVED"),
                agent="opencode",
                model="free",
                tried=["opencode"],
            )

    executor = StubExecutor()
    reviewer = ExecutorReviewer(executor, prompts_dir=prompts)  # type: ignore[arg-type]
    result = reviewer.review(
        ReviewRequest(
            task_key="EPP-2",
            title="t",
            requirements="r",
            acceptance=[],
            diff="d",
            test_report="ok",
            workspace=tmp_path,
            exclude_agents=frozenset({"codex"}),
            local_task_id="t1",
        )
    )

    assert result.approved
    assert "opencode" in result.summary
    assert executor.calls[0]["capability"] == "review"
    assert executor.calls[0]["exclude"] == {"codex"}
    assert executor.calls[0]["task_id"] == "t1"
    assert "EPP-2" in executor.calls[0]["prompt"]
