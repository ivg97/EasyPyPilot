from __future__ import annotations

import pytest

from easypypilot.infrastructure.trackers.yougile.client import YouGileError
from easypypilot.infrastructure.trackers.yougile.source import YouGileSource


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def list_tasks(self, column_id: str) -> list[dict]:
        self.calls.append(("list", column_id))
        return [{"id": 1, "title": "A", "description": "d"}]

    def add_comment(self, task_id: str, text: str) -> None:
        self.calls.append(("comment", task_id, text))

    def move_task(self, task_id: str, column_id: str) -> None:
        self.calls.append(("move", task_id, column_id))


COLUMNS = {"todo": "c-todo", "in_progress": "c-work", "review": "c-review"}


def test_fetch_ready_uses_todo_column() -> None:
    client = FakeClient()
    source = YouGileSource(client, COLUMNS)  # type: ignore[arg-type]

    tasks = source.fetch_ready()

    assert tasks[0].external_id == "1"
    assert client.calls == [("list", "c-todo")]


def test_comment_and_move() -> None:
    client = FakeClient()
    source = YouGileSource(client, COLUMNS)  # type: ignore[arg-type]

    source.comment("1", "привет")
    source.move("1", "review")

    assert client.calls == [
        ("comment", "1", "привет"),
        ("move", "1", "c-review"),
    ]


def test_missing_column_raises() -> None:
    source = YouGileSource(FakeClient(), {})  # type: ignore[arg-type]
    with pytest.raises(YouGileError, match="yougile.columns.todo"):
        source.fetch_ready()
