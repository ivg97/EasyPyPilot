from __future__ import annotations

import pytest

from easypypilot.domain.states import InvalidTransitionError, TaskState
from easypypilot.domain.task import Task


def make_task() -> Task:
    return Task(id="01ABC", key="EPP-1", title="Добавить кеш")


def test_transition_updates_version() -> None:
    task = make_task()
    task.transition_to(TaskState.TRIAGED)
    assert task.status is TaskState.TRIAGED
    assert task.version == 2


def test_invalid_transition_raises() -> None:
    task = make_task()
    with pytest.raises(InvalidTransitionError):
        task.transition_to(TaskState.ACCEPTED)


def test_attempts_counters() -> None:
    task = make_task()
    task.register_attempt()
    task.register_fix()
    assert task.attempts == 1
    assert task.fix_attempts == 1
