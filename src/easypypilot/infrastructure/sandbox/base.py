"""Command runner abstraction: local or containerized."""

from __future__ import annotations

import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


class CommandRunner(Protocol):
    def run(
        self,
        command: str,
        *,
        cwd: Path,
        timeout: int = 1800,
        env: Mapping[str, str] | None = None,
    ) -> CommandResult: ...


class LocalRunner:
    """Runs a shell command directly on the host (trusted projects only)."""

    def run(
        self,
        command: str,
        *,
        cwd: Path,
        timeout: int = 1800,
        env: Mapping[str, str] | None = None,
    ) -> CommandResult:
        completed = subprocess.run(
            command,
            shell=True,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=dict(env) if env is not None else None,
        )
        return CommandResult(completed.returncode, completed.stdout, completed.stderr)
