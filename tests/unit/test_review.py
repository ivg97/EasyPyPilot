from __future__ import annotations

from pathlib import Path

from easypypilot.application.ports import AgentRequest, AgentResult
from easypypilot.application.review import (
    AgentReviewer,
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
