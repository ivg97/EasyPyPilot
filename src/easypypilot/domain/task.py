"""Task entity."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from easypypilot.domain.states import (
    InvalidTransitionError,
    TaskState,
    can_transition,
    ensure_transition,
)


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class Task:
    """A YouGile card mirrored into local state.

    The entity only enforces invariants; persistence lives in infrastructure.
    """

    id: str
    key: str
    title: str
    status: TaskState = TaskState.NEW
    yougile_id: str | None = None
    board_id: str | None = None
    column_id: str | None = None
    description_md: str = ""
    profile: str = "simple_fix"
    task_type: str = "feature"
    priority: str = "normal"
    projects: list[str] = field(default_factory=list)
    attempts: int = 0
    fix_attempts: int = 0
    round: int = 0
    version: int = 1
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)

    def transition_to(self, target: TaskState) -> None:
        """Move the task to ``target`` or raise if the transition is invalid."""
        ensure_transition(self.status, target)
        self.status = target
        self.updated_at = utcnow()
        self.version += 1

    def register_attempt(self) -> None:
        self.attempts += 1

    def register_fix(self) -> None:
        self.fix_attempts += 1

    def requeue(self) -> None:
        """Return an unfinished task to the queue (used after a restart)."""
        if self.status is TaskState.QUEUED:
            return
        if can_transition(self.status, TaskState.QUEUED):
            self.transition_to(TaskState.QUEUED)
            return
        if can_transition(self.status, TaskState.PAUSED_OFFLINE):
            self.transition_to(TaskState.PAUSED_OFFLINE)
            self.transition_to(TaskState.QUEUED)
            return
        raise InvalidTransitionError(self.status, TaskState.QUEUED)
