from __future__ import annotations

from pathlib import Path

from easypypilot.application.ports import AgentRequest
from easypypilot.infrastructure.agents.opencode import OpenCodeAgent, parse_opencode_events
from easypypilot.infrastructure.agents.qwen import QwenAgent, parse_qwen_events


def test_opencode_build_command(tmp_path: Path) -> None:
    agent = OpenCodeAgent(executable="opencode")
    request = AgentRequest(prompt="сделай", workspace=tmp_path, model="opencode/big-pickle")
    assert agent.build_command(request) == [
        "opencode",
        "run",
        "--format",
        "json",
        "--dir",
        str(tmp_path),
        "--model",
        "opencode/big-pickle",
        "сделай",
    ]
    assert agent.build_command(request, "ses-1")[-2:] == ["--session", "ses-1"] or (
        "--session" in agent.build_command(request, "ses-1")
    )


def test_opencode_resume_includes_session(tmp_path: Path) -> None:
    command = OpenCodeAgent().build_command(
        AgentRequest(prompt="p", workspace=tmp_path), "ses-1"
    )
    assert "--session" in command
    assert command[command.index("--session") + 1] == "ses-1"


def test_opencode_event_parsing() -> None:
    output = "\n".join(
        [
            '{"type":"step_start","sessionID":"ses-1"}',
            '{"type":"text","part":{"type":"text","text":"готово"},"sessionID":"ses-1"}',
            '{"type":"step_finish","part":{"tokens":{"input":10,"output":5}}}',
        ]
    )
    parsed = parse_opencode_events(output)
    assert parsed.session_id == "ses-1"
    assert parsed.messages == ["готово"]
    assert (parsed.tokens_in, parsed.tokens_out) == (10, 5)


def test_qwen_build_command(tmp_path: Path) -> None:
    agent = QwenAgent(executable="qwen")
    request = AgentRequest(prompt="сделай", workspace=tmp_path, model="qwen3-coder")
    assert agent.build_command(request) == [
        "qwen",
        "-o",
        "stream-json",
        "-m",
        "qwen3-coder",
        "сделай",
    ]
    resume = agent.build_command(request, "sess-9")
    assert resume[resume.index("-r") + 1] == "sess-9"


def test_qwen_event_parsing() -> None:
    output = "\n".join(
        [
            '{"type":"system","subtype":"init","session_id":"sess-9"}',
            '{"type":"assistant","message":{"content":[{"type":"text","text":"ответ"}]},'
            '"session_id":"sess-9"}',
            '{"type":"result","subtype":"success","result":"ответ","usage":'
            '{"input_tokens":7,"output_tokens":3}}',
        ]
    )
    parsed = parse_qwen_events(output)
    assert parsed.session_id == "sess-9"
    assert parsed.messages == ["ответ"]
    assert (parsed.tokens_in, parsed.tokens_out) == (7, 3)


def test_qwen_result_fallback_when_no_assistant_message() -> None:
    parsed = parse_qwen_events(
        '{"type":"result","subtype":"success","result":"итог","session_id":"s"}'
    )
    assert parsed.messages == ["итог"]
