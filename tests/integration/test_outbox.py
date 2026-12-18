from __future__ import annotations

from easypypilot.application.outbox import OutboxChannel, OutboxDispatcher
from easypypilot.infrastructure.storage.repositories.outbox import OutboxRepository


def test_channel_enqueues_and_dispatcher_delivers(database) -> None:
    repo = OutboxRepository(database.session_factory)
    channel = OutboxChannel(repo)
    channel.comment("42", "привет")
    channel.move("42", "review")
    channel.notify("готово")

    received: list[tuple[str, dict]] = []
    dispatcher = OutboxDispatcher(
        repo,
        {
            "yougile.comment": lambda payload: received.append(("comment", payload)),
            "yougile.move": lambda payload: received.append(("move", payload)),
            "telegram.send": lambda payload: received.append(("telegram", payload)),
        },
    )

    assert dispatcher.dispatch() == 3
    assert repo.pending() == []
    assert ("comment", {"task_id": "42", "text": "привет"}) in received
    assert ("move", {"task_id": "42", "column": "review"}) in received
    assert ("telegram", {"text": "готово"}) in received


def test_failed_handler_is_scheduled_for_retry(database) -> None:
    repo = OutboxRepository(database.session_factory)
    row_id = repo.add("telegram.send", {"text": "x"})

    def handler(payload: dict) -> None:
        raise RuntimeError("network down")

    dispatcher = OutboxDispatcher(repo, {"telegram.send": handler})
    assert dispatcher.dispatch() == 0

    row = repo.get(row_id)
    assert row is not None
    assert row.attempts == 1
    assert row.status == "pending"
    assert row.last_error == "network down"
    assert row.next_retry_at is not None
    # not due yet
    assert repo.pending() == []


def test_unknown_kind_is_marked_failed(database) -> None:
    repo = OutboxRepository(database.session_factory)
    row_id = repo.add("unknown.kind", {})
    dispatcher = OutboxDispatcher(repo, {})
    assert dispatcher.dispatch() == 0
    row = repo.get(row_id)
    assert row is not None
    assert row.status == "failed"
