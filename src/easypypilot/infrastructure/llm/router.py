"""Static model router: picks an agent chain from DB policy."""

from __future__ import annotations

from dataclasses import dataclass

from easypypilot.config.service import SettingsService
from easypypilot.infrastructure.llm.registry import ModelRegistry


@dataclass(frozen=True)
class RouteDecision:
    capability: str
    chain: tuple[str, ...]
    models: dict[str, str | None]
    reason: str


class ModelRouter:
    def __init__(
        self, settings: SettingsService, registry: ModelRegistry | None = None
    ) -> None:
        self._settings = settings
        self._registry = registry

    def route(
        self,
        capability: str = "implement",
        *,
        exclude: frozenset[str] | set[str] = frozenset(),
    ) -> RouteDecision:
        chain: list[str] = []
        policy = self._settings.get("routing.policy")
        if isinstance(policy, dict):
            raw = policy.get(capability)
            if isinstance(raw, list):
                chain = [str(item) for item in raw]
        if not chain:
            fallback = self._settings.get("routing.fallback")
            if isinstance(fallback, list):
                chain = [str(item) for item in fallback]
        if not chain:
            chain = ["codex"]

        chain = [name for name in chain if name not in exclude]

        if self._registry is not None:
            enabled = {agent.name for agent in self._registry.available()}
            if enabled:
                chain = [name for name in chain if name in enabled]

        if not chain:
            return RouteDecision(
                capability=capability,
                chain=(),
                models={},
                reason="no_agent_available",
            )

        models: dict[str, str | None] = {}
        if self._registry is not None:
            for name in chain:
                agent = self._registry.get(name)
                models[name] = agent.default_model if agent is not None else None

        return RouteDecision(
            capability=capability,
            chain=tuple(chain),
            models=models,
            reason=f"policy:{capability}",
        )
