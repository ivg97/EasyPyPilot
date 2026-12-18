"""Outbox repository for reliable outbound side effects."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from easypypilot.infrastructure.storage.models import OutboxRow


def _utcnow_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class OutboxRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def add(self, kind: str, payload: dict[str, Any], task_id: str | None = None) -> int:
        with self._session_factory() as session:
            row = OutboxRow(task_id=task_id, kind=kind, payload_json=payload)
            session.add(row)
            session.commit()
            return row.id

    def get(self, row_id: int) -> OutboxRow | None:
        with self._session_factory() as session:
            return session.get(OutboxRow, row_id)

    def pending(self, limit: int = 50) -> list[OutboxRow]:
        now = _utcnow_naive()
        with self._session_factory() as session:
            rows = session.scalars(
                sa.select(OutboxRow)
                .where(
                    OutboxRow.status == "pending",
                    sa.or_(
                        OutboxRow.next_retry_at.is_(None),
                        OutboxRow.next_retry_at <= now,
                    ),
                )
                .order_by(OutboxRow.id)
                .limit(limit)
            )
            return list(rows)

    def mark_sent(self, row_id: int) -> None:
        with self._session_factory() as session:
            row = session.get(OutboxRow, row_id)
            if row is not None:
                row.status = "sent"
                session.commit()

    def mark_retry(
        self, row_id: int, error: str, *, max_attempts: int = 5
    ) -> None:
        with self._session_factory() as session:
            row = session.get(OutboxRow, row_id)
            if row is None:
                return
            row.attempts += 1
            row.last_error = error[:2000]
            if row.attempts >= max_attempts:
                row.status = "failed"
            else:
                delay = min(60 * 2 ** (row.attempts - 1), 3600)
                row.next_retry_at = _utcnow_naive() + timedelta(seconds=delay)
            session.commit()
