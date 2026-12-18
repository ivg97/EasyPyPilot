from __future__ import annotations

from itertools import pairwise

import pytest

from easypypilot.domain.states import (
    TRANSITIONS,
    InvalidTransitionError,
    TaskState,
    can_transition,
    ensure_transition,
    yougile_column_for,
)

HAPPY_PATH = [
    TaskState.NEW,
    TaskState.TRIAGED,
    TaskState.QUEUED,
    TaskState.PLANNING,
    TaskState.IMPLEMENTING,
    TaskState.VERIFYING,
    TaskState.REVIEWING,
    TaskState.READY_FOR_REVIEW,
    TaskState.ACCEPTED,
]


def test_happy_path_is_allowed() -> None:
    for source, target in pairwise(HAPPY_PATH):
        assert can_transition(source, target), (source, target)


def test_invalid_transition_rejected() -> None:
    assert not can_transition(TaskState.NEW, TaskState.ACCEPTED)
    with pytest.raises(InvalidTransitionError):
        ensure_transition(TaskState.NEW, TaskState.ACCEPTED)


def test_accepted_is_terminal() -> None:
    assert TRANSITIONS[TaskState.ACCEPTED] == frozenset()


def test_fix_loop_is_allowed() -> None:
    assert can_transition(TaskState.VERIFYING, TaskState.FIXING)
    assert can_transition(TaskState.FIXING, TaskState.VERIFYING)
    assert can_transition(TaskState.REVIEWING, TaskState.FIXING)


def test_yougile_column_mapping() -> None:
    assert yougile_column_for(TaskState.READY_FOR_REVIEW) == "review"
    assert yougile_column_for(TaskState.WAITING_ANSWER) == "waiting"
    assert yougile_column_for(TaskState.ACCEPTED) == "done"
    assert yougile_column_for(TaskState.PAUSED_OFFLINE) is None
