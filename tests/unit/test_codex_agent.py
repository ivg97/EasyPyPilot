from __future__ import annotations

from pathlib import Path

from easypypilot.application.ports import AgentRequest
from easypypilot.infrastructure.agents.codex import CodexAgent


def make_script(tmp_path: Path, body: str) -> Path:
    script = tmp_path / "codex"
    script.write_text(body, encoding="utf-8")
    script.chmod(0o755)
    return script


def test_build_command(tmp_path: Path) -> None:
    agent = CodexAgent(executable="/usr/bin/codex", extra_args=("--sandbox", "workspace-write"))
    request = AgentRequest(prompt="Сделай задачу", workspace=tmp_path, model="gpt-5-codex")
    command = agent.build_command(request)
    assert command == [
        "/usr/bin/codex",
        "exec",
        "--json",
        "--cd",
        str(tmp_path),
        "--model",
        "gpt-5-codex",
        "--sandbox",
        "workspace-write",
        "Сделай задачу",
    ]


def test_run_parses_events(tmp_path: Path) -> None:
    script = make_script(
        tmp_path,
        """#!/usr/bin/env bash
cat <<'EOF'
{"type":"thread.started","thread_id":"th-1"}
{"type":"item.completed","item":{"type":"agent_message","text":"готово"}}
{"type":"item.completed","item":{"type":"agent_message","text":"тесты зелёные"}}
{"usage":{"input_tokens":10,"output_tokens":5}}
EOF
""",
    )
    agent = CodexAgent(executable=str(script))
    result = agent.run(AgentRequest(prompt="do", workspace=tmp_path, timeout_seconds=30))

    assert result.ok
    assert result.exit_code == 0
    assert result.session_id == "th-1"
    assert "готово" in result.summary
    assert "тесты зелёные" in result.summary
    assert (result.tokens_in, result.tokens_out) == (10, 5)


def test_run_reports_failure(tmp_path: Path) -> None:
    script = make_script(tmp_path, "#!/usr/bin/env bash\necho 'boom' >&2\nexit 3\n")
    agent = CodexAgent(executable=str(script))
    result = agent.run(AgentRequest(prompt="do", workspace=tmp_path, timeout_seconds=30))
    assert not result.ok
    assert result.exit_code == 3
    assert "boom" in result.summary


def test_run_reports_timeout(tmp_path: Path) -> None:
    script = make_script(tmp_path, "#!/usr/bin/env bash\nsleep 5\n")
    agent = CodexAgent(executable=str(script))
    result = agent.run(AgentRequest(prompt="do", workspace=tmp_path, timeout_seconds=0.2))
    assert not result.ok
    assert "Таймаут" in result.summary


def test_run_reports_missing_binary(tmp_path: Path) -> None:
    agent = CodexAgent(executable=str(tmp_path / "nope"))
    result = agent.run(AgentRequest(prompt="do", workspace=tmp_path))
    assert not result.ok
    assert "не найден" in result.summary


def test_resume_builds_resume_command(tmp_path: Path) -> None:
    args_file = tmp_path / "args.txt"
    script = make_script(
        tmp_path,
        """#!/usr/bin/env bash
echo "$@" > "$ARGS_FILE"
echo '{"type":"thread.started","thread_id":"th-1"}'
""",
    )
    agent = CodexAgent(executable=str(script))
    request = AgentRequest(
        prompt="продолжай",
        workspace=tmp_path,
        env={"ARGS_FILE": str(args_file)},
        timeout_seconds=30,
    )

    result = agent.resume(request, "th-1")

    assert result.ok
    recorded = args_file.read_text(encoding="utf-8")
    assert "resume th-1 продолжай" in recorded
