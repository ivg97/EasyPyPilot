"""Outbox channel and dispatcher.

The pipeline only writes intents (comment, move, notify) to the outbox;
a dispatcher performs them later. If the network or VPN is down, nothing
is lost and the task keeps its state.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from easypypilot.infrastructure.storage.repositories.outbox import OutboxRepository

Handler = Callable[[dict[str, Any]], None]


class OutboxChannel:
    def __init__(self, outbox: OutboxRepository) -> None:
        self._outbox = outbox

    def comment(self, external_id: str, text: str) -> None:
        self._outbox.add("yougile.comment", {"task_id": external_id, "text": text})

    def move(self, external_id: str, column: str) -> None:
        self._outbox.add("yougile.move", {"task_id": external_id, "column": column})

    def notify(self, text: str) -> None:
        self._outbox.add("telegram.send", {"text": text})


class OutboxDispatcher:
    def __init__(
        self,
        outbox: OutboxRepository,
        handlers: Mapping[str, Handler],
        *,
        max_attempts: int = 5,
    ) -> None:
        self._outbox = outbox
        self._handlers = dict(handlers)
        self._max_attempts = max_attempts

    def dispatch(self, limit: int = 50) -> int:
        """Process pending messages; returns how many were delivered."""
        delivered = 0
        for row in self._outbox.pending(limit=limit):
            handler = self._handlers.get(row.kind)
            if handler is None:
                self._outbox.mark_retry(
                    row.id, f"нет обработчика для {row.kind}", max_attempts=1
                )
                continue
            try:
                handler(dict(row.payload_json or {}))
            except Exception as exc:  # noqa: BLE001 - any handler error is retryable
                self._outbox.mark_retry(row.id, str(exc), max_attempts=self._max_attempts)
            else:
                self._outbox.mark_sent(row.id)
                delivered += 1
        return delivered
