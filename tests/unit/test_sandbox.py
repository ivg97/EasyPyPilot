from __future__ import annotations

import subprocess
from pathlib import Path

from easypypilot.infrastructure.sandbox.docker import DockerConfig, DockerRunner


def test_build_command_mounts_only_workspace(tmp_path: Path) -> None:
    runner = DockerRunner(
        DockerConfig(image="python:3.12-slim", memory="2g", cpus="1", network="none")
    )

    command = runner.build_command("pytest -q", cwd=tmp_path, env={"FOO": "bar"})

    assert command[:3] == ["docker", "run", "--rm"]
    assert f"{tmp_path}:/workspace:rw" in command
    assert command[command.index("-w") + 1] == "/workspace"
    assert command[command.index("--network") + 1] == "none"
    assert command[command.index("--memory") + 1] == "2g"
    assert command[command.index("--cpus") + 1] == "1"
    assert "FOO=bar" in command
    assert command[-4:] == ["python:3.12-slim", "sh", "-lc", "pytest -q"]
    assert str(Path.home()) not in " ".join(command)


def test_run_maps_executor_result(tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def executor(args: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
        captured["args"] = args
        captured["timeout"] = timeout
        return subprocess.CompletedProcess(args, 2, stdout="out", stderr="err")

    runner = DockerRunner(executor=executor)

    result = runner.run("false", cwd=tmp_path, timeout=42)

    assert result.returncode == 2
    assert result.stdout == "out"
    assert result.stderr == "err"
    assert captured["timeout"] == 42
    assert isinstance(captured["args"], list)
