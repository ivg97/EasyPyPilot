"""Settings repository with history journal."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from easypypilot.infrastructure.storage.models import SettingRow, SettingsHistoryRow


class SettingsRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    @staticmethod
    def _scope_id(scope_id: str | None) -> str:
        return scope_id or ""

    def get(self, key: str, *, scope: str, scope_id: str | None) -> SettingRow | None:
        with self._session_factory() as session:
            return session.scalar(
                sa.select(SettingRow).where(
                    SettingRow.key == key,
                    SettingRow.scope == scope,
                    SettingRow.scope_id == self._scope_id(scope_id),
                )
            )

    def upsert(
        self,
        key: str,
        value: Any,
        *,
        scope: str,
        scope_id: str | None,
        updated_by: str,
    ) -> Any | None:
        """Insert or update a setting; returns the previous value (if any)."""
        sid = self._scope_id(scope_id)
        with self._session_factory() as session:
            row = session.scalar(
                sa.select(SettingRow).where(
                    SettingRow.key == key,
                    SettingRow.scope == scope,
                    SettingRow.scope_id == sid,
                )
            )
            previous = None if row is None else row.value_json
            if row is None:
                row = SettingRow(
                    key=key, scope=scope, scope_id=sid, value_json=value, updated_by=updated_by
                )
                session.add(row)
                session.flush()
            else:
                row.value_json = value
                row.updated_by = updated_by
                row.updated_at = datetime.now(UTC)
            session.add(
                SettingsHistoryRow(
                    settings_id=row.id,
                    key=key,
                    old_value_json=previous,
                    new_value_json=value,
                    updated_by=updated_by,
                )
            )
            session.commit()
            return previous

    def delete(self, key: str, *, scope: str, scope_id: str | None) -> bool:
        with self._session_factory() as session:
            row = session.scalar(
                sa.select(SettingRow).where(
                    SettingRow.key == key,
                    SettingRow.scope == scope,
                    SettingRow.scope_id == self._scope_id(scope_id),
                )
            )
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True

    def list_settings(self, *, scope: str, scope_id: str | None) -> list[SettingRow]:
        with self._session_factory() as session:
            return list(
                session.scalars(
                    sa.select(SettingRow)
                    .where(
                        SettingRow.scope == scope,
                        SettingRow.scope_id == self._scope_id(scope_id),
                    )
                    .order_by(SettingRow.key)
                )
            )

    def history(self, key: str, *, limit: int = 20) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rows = session.scalars(
                sa.select(SettingsHistoryRow)
                .where(SettingsHistoryRow.key == key)
                .order_by(SettingsHistoryRow.id.desc())
                .limit(limit)
            )
            return [
                {
                    "old": row.old_value_json,
                    "new": row.new_value_json,
                    "by": row.updated_by,
                    "at": row.changed_at,
                }
                for row in rows
            ]
