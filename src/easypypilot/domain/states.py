"""Task state machine.

Pure domain logic: no IO, no framework imports. The state machine is the
single source of truth for what a task may do next.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum


class TaskState(StrEnum):
    """Lifecycle states of a task (see docs/spec.md)."""

    NEW = "new"
    TRIAGED = "triaged"
    QUEUED = "queued"
    PLANNING = "planning"
    IMPLEMENTING = "implementing"
    VERIFYING = "verifying"
    REVIEWING = "reviewing"
    FIXING = "fixing"
    WAITING_ANSWER = "waiting_answer"
    READY_FOR_REVIEW = "ready_for_review"
    NEEDS_REWORK = "needs_rework"
    ACCEPTED = "accepted"
    BLOCKED = "blocked"
    FAILED = "failed"
    PAUSED_OFFLINE = "paused_offline"


#: Allowed transitions. Anything not listed here is rejected.
TRANSITIONS: Mapping[TaskState, frozenset[TaskState]] = {
    TaskState.NEW: frozenset(
        {TaskState.TRIAGED, TaskState.WAITING_ANSWER, TaskState.FAILED, TaskState.PAUSED_OFFLINE}
    ),
    TaskState.TRIAGED: frozenset(
        {
            TaskState.QUEUED,
            TaskState.IMPLEMENTING,
            TaskState.WAITING_ANSWER,
            TaskState.BLOCKED,
            TaskState.FAILED,
            TaskState.PAUSED_OFFLINE,
        }
    ),
    TaskState.QUEUED: frozenset(
        {TaskState.PLANNING, TaskState.IMPLEMENTING, TaskState.BLOCKED, TaskState.FAILED,
         TaskState.PAUSED_OFFLINE}
    ),
    TaskState.PLANNING: frozenset(
        {
            TaskState.IMPLEMENTING,
            TaskState.WAITING_ANSWER,
            TaskState.BLOCKED,
            TaskState.FAILED,
            TaskState.PAUSED_OFFLINE,
        }
    ),
    TaskState.IMPLEMENTING: frozenset(
        {
            TaskState.VERIFYING,
            TaskState.WAITING_ANSWER,
            TaskState.BLOCKED,
            TaskState.FAILED,
            TaskState.PAUSED_OFFLINE,
        }
    ),
    TaskState.VERIFYING: frozenset(
        {
            TaskState.REVIEWING,
            TaskState.FIXING,
            TaskState.READY_FOR_REVIEW,
            TaskState.BLOCKED,
            TaskState.FAILED,
            TaskState.PAUSED_OFFLINE,
        }
    ),
    TaskState.REVIEWING: frozenset(
        {
            TaskState.FIXING,
            TaskState.READY_FOR_REVIEW,
            TaskState.BLOCKED,
            TaskState.FAILED,
            TaskState.PAUSED_OFFLINE,
        }
    ),
    TaskState.FIXING: frozenset(
        {
            TaskState.VERIFYING,
            TaskState.REVIEWING,
            TaskState.WAITING_ANSWER,
            TaskState.BLOCKED,
            TaskState.FAILED,
            TaskState.PAUSED_OFFLINE,
        }
    ),
    TaskState.WAITING_ANSWER: frozenset(
        {
            TaskState.PLANNING,
            TaskState.IMPLEMENTING,
            TaskState.QUEUED,
            TaskState.BLOCKED,
            TaskState.FAILED,
            TaskState.PAUSED_OFFLINE,
        }
    ),
    TaskState.PAUSED_OFFLINE: frozenset(
        {TaskState.QUEUED, TaskState.WAITING_ANSWER, TaskState.BLOCKED, TaskState.FAILED}
    ),
    TaskState.READY_FOR_REVIEW: frozenset(
        {TaskState.ACCEPTED, TaskState.NEEDS_REWORK, TaskState.BLOCKED}
    ),
    TaskState.NEEDS_REWORK: frozenset(
        {TaskState.QUEUED, TaskState.BLOCKED, TaskState.FAILED}
    ),
    TaskState.BLOCKED: frozenset({TaskState.QUEUED, TaskState.NEEDS_REWORK, TaskState.FAILED}),
    TaskState.ACCEPTED: frozenset(),
    TaskState.FAILED: frozenset({TaskState.NEEDS_REWORK}),
}


class InvalidTransitionError(ValueError):
    """Raised when a task is moved to a state that is not reachable."""

    def __init__(self, source: TaskState, target: TaskState) -> None:
        self.source = source
        self.target = target
        super().__init__(f"Недопустимый переход: {source.value} -> {target.value}")


def can_transition(source: TaskState, target: TaskState) -> bool:
    """Return True if ``source -> target`` is allowed."""
    return target in TRANSITIONS.get(source, frozenset())


def ensure_transition(source: TaskState, target: TaskState) -> None:
    """Raise :class:`InvalidTransitionError` if the transition is not allowed."""
    if not can_transition(source, target):
        raise InvalidTransitionError(source, target)


#: States in which a task is still being worked on (used for recovery).
ACTIVE_STATES = frozenset(
    {
        TaskState.NEW,
        TaskState.TRIAGED,
        TaskState.QUEUED,
        TaskState.PLANNING,
        TaskState.IMPLEMENTING,
        TaskState.VERIFYING,
        TaskState.REVIEWING,
        TaskState.FIXING,
        TaskState.WAITING_ANSWER,
        TaskState.PAUSED_OFFLINE,
    }
)


#: Our own column identifiers. Real YouGile column ids are mapped in the DB.
YOUGILE_COLUMN_BY_STATE: Mapping[TaskState, str | None] = {
    TaskState.NEW: "todo",
    TaskState.TRIAGED: "in_progress",
    TaskState.QUEUED: "in_progress",
    TaskState.PLANNING: "in_progress",
    TaskState.IMPLEMENTING: "in_progress",
    TaskState.VERIFYING: "in_progress",
    TaskState.REVIEWING: "in_progress",
    TaskState.FIXING: "in_progress",
    TaskState.WAITING_ANSWER: "waiting",
    TaskState.READY_FOR_REVIEW: "review",
    TaskState.NEEDS_REWORK: "rework",
    TaskState.ACCEPTED: "done",
    TaskState.BLOCKED: "error",
    TaskState.FAILED: "error",
    TaskState.PAUSED_OFFLINE: None,  # column is kept as-is
}


def yougile_column_for(state: TaskState) -> str | None:
    """Return the logical YouGile column for a state (None = keep current)."""
    return YOUGILE_COLUMN_BY_STATE[state]
