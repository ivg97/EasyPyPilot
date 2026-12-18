"""Docker-isolated command execution for project checks.

The workspace is mounted into the container; the host home directory,
secrets and network namespace options are controlled explicitly.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from easypypilot.infrastructure.sandbox.base import CommandResult

Executor = Callable[[list[str], int], subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class DockerConfig:
    image: str = "python:3.12-slim"
    network: str = "bridge"
    memory: str = "4g"
    cpus: str = "2"
    docker_binary: str = "docker"
    extra_args: tuple[str, ...] = field(default_factory=tuple)


class DockerRunner:
    """Runs project check commands inside a disposable container."""

    def __init__(
        self,
        config: DockerConfig | None = None,
        *,
        executor: Executor | None = None,
    ) -> None:
        self._config = config or DockerConfig()
        self._executor = executor

    def build_command(
        self,
        command: str,
        *,
        cwd: Path,
        env: Mapping[str, str] | None = None,
    ) -> list[str]:
        config = self._config
        args = [
            config.docker_binary,
            "run",
            "--rm",
            "--network",
            config.network,
            "-v",
            f"{cwd}:/workspace:rw",
            "-w",
            "/workspace",
            "--memory",
            config.memory,
            "--cpus",
            config.cpus,
        ]
        for key, value in (env or {}).items():
            args.extend(["-e", f"{key}={value}"])
        args.extend(config.extra_args)
        args.extend([config.image, "sh", "-lc", command])
        return args

    def run(
        self,
        command: str,
        *,
        cwd: Path,
        timeout: int = 1800,
        env: Mapping[str, str] | None = None,
    ) -> CommandResult:
        args = self.build_command(command, cwd=cwd, env=env)
        executor = self._executor or self._default_executor
        completed = executor(args, timeout)
        return CommandResult(completed.returncode, completed.stdout, completed.stderr)

    @staticmethod
    def _default_executor(args: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
