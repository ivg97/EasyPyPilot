"""Agent registry and model discovery (``opencode models``)."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import replace

from easypypilot.domain.agent import AgentInfo
from easypypilot.infrastructure.storage.repositories.agents import AgentRepository

CommandRunner = Callable[[list[str]], str]


class ModelDiscoveryError(RuntimeError):
    """Could not discover models of an agent."""


def run_command(command: list[str]) -> str:
    result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise ModelDiscoveryError(
            f"{' '.join(command)}: {result.stderr.strip()[:500] or result.returncode}"
        )
    return result.stdout


def discover_opencode_models(
    executable: str = "opencode", runner: CommandRunner = run_command
) -> list[str]:
    """Parse ``opencode models`` output into provider/model ids."""
    output = runner([executable, "models"])
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    tokens = [line.split()[0] for line in lines if not line.startswith("#")]
    with_slash = [token for token in tokens if "/" in token]
    return sorted(set(with_slash or tokens))


class ModelRegistry:
    """Thin facade over the agents table."""

    def __init__(self, agents: AgentRepository) -> None:
        self._agents = agents

    def get(self, name: str) -> AgentInfo | None:
        return self._agents.get(name)

    def available(self) -> list[AgentInfo]:
        return [agent for agent in self._agents.list() if agent.enabled]

    def register(self, agent: AgentInfo) -> None:
        self._agents.upsert(agent)

    def register_discovered(
        self,
        *,
        name: str,
        kind: str,
        executable: str,
        models: list[str],
        cost_mode: str = "free",
        default_model: str | None = None,
    ) -> AgentInfo:
        existing = self.get(name)
        if existing is None:
            info = AgentInfo(
                name=name,
                kind=kind,
                executable=executable,
                cost_mode=cost_mode,
                models=models,
                default_model=default_model,
            )
        else:
            info = replace(
                existing,
                enabled=True,
                executable=executable,
                cost_mode=cost_mode,
                models=models,
                default_model=default_model or existing.default_model,
            )
        self.register(info)
        return info
