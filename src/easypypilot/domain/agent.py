"""Agent (CLI executor) description."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class AgentInfo:
    name: str
    kind: str
    executable: str
    enabled: bool = True
    default_model: str | None = None
    cost_mode: str = "free"  # free | subscription | api
    models: list[str] = field(default_factory=list)
    limits: dict[str, Any] = field(default_factory=dict)
