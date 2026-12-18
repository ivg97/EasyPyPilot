"""YouGile-backed :class:`TaskSource`."""

from __future__ import annotations

from collections.abc import Mapping

from easypypilot.application.ports import IncomingTask
from easypypilot.infrastructure.trackers.yougile.client import YouGileClient, YouGileError
from easypypilot.infrastructure.trackers.yougile.mapper import yougile_task_to_incoming


class YouGileSource:
    """Reads ready cards and applies moves/comments by logical column name."""

    def __init__(
        self,
        client: YouGileClient,
        columns: Mapping[str, str],
    ) -> None:
        self._client = client
        self._columns = dict(columns)

    def fetch_ready(self) -> list[IncomingTask]:
        column_id = self._column("todo")
        payloads = self._client.list_tasks(column_id)
        return [yougile_task_to_incoming(payload) for payload in payloads]

    def comment(self, external_id: str, text: str) -> None:
        self._client.add_comment(external_id, text)

    def move(self, external_id: str, column: str) -> None:
        self._client.move_task(external_id, self._column(column))

    def _column(self, name: str) -> str:
        column_id = self._columns.get(name)
        if not column_id:
            raise YouGileError(f"Не настроена колонка YouGile: yougile.columns.{name}")
        return column_id
