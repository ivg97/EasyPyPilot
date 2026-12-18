"""Ports (protocols) the application depends on.

Infrastructure implements them; the application never imports concrete
adapters.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class IncomingTask:
    """A card ready to be processed, normalized from the tracker."""

    external_id: str
    title: str
    description_md: str
    display_id: str | None = None


@dataclass(frozen=True)
class AgentRequest:
    prompt: str
    workspace: Path
    timeout_seconds: int = 3600
    model: str | None = None
    env: Mapping[str, str] = field(default_factory=dict)


@dataclass
class AgentResult:
    ok: bool
    exit_code: int
    summary: str = ""
    session_id: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0


class CodingAgent(Protocol):
    name: str

    def run(self, request: AgentRequest) -> AgentResult: ...


class TaskSource(Protocol):
    """Reads ready tasks and applies side effects in the tracker."""

    def fetch_ready(self) -> list[IncomingTask]: ...

    def comment(self, external_id: str, text: str) -> None: ...

    def move(self, external_id: str, column: str) -> None: ...


class Notifier(Protocol):
    def send(self, text: str) -> None: ...


class UsageMeter(Protocol):
    """Records token/cost usage of an agent run."""

    def record(
        self,
        *,
        task_id: str | None,
        provider: str,
        model: str,
        tokens_in: int,
        tokens_out: int,
        cost_usd: float,
    ) -> None: ...


class UsageReader(Protocol):
    """Reads aggregated spend for the current month."""

    def month_totals(self, now: datetime | None = None) -> dict[str, float]: ...


class StepRunMeter(Protocol):
    """Records a pipeline step execution."""

    def start(
        self,
        *,
        task_id: str,
        run_id: str,
        step: str,
        agent: str | None = None,
        model: str | None = None,
        attempt: int = 1,
    ) -> str: ...

    def finish(
        self,
        step_run_id: str,
        *,
        status: str,
        tokens_in: int = 0,
        tokens_out: int = 0,
        cost_usd: float = 0.0,
        error: str | None = None,
    ) -> None: ...


class AgentRunMeter(Protocol):
    """Records one agent process invocation."""

    def record(
        self,
        *,
        task_id: str,
        step_run_id: str | None,
        agent: str,
        model: str,
        session_id: str | None,
        exit_code: int,
    ) -> str: ...
