"""Usage accounting for paid API spend."""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from easypypilot.infrastructure.storage.models import UsageRow


def _utcnow_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class UsageRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def record(
        self,
        *,
        task_id: str | None,
        provider: str,
        model: str,
        tokens_in: int,
        tokens_out: int,
        cost_usd: float,
    ) -> None:
        with self._session_factory() as session:
            session.add(
                UsageRow(
                    task_id=task_id,
                    provider=provider,
                    model=model,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    cost_usd=cost_usd,
                    ts=_utcnow_naive(),
                )
            )
            session.commit()

    def month_totals(self, now: datetime | None = None) -> dict[str, float]:
        reference = now or datetime.now(UTC)
        start = reference.replace(
            day=1, hour=0, minute=0, second=0, microsecond=0, tzinfo=None
        )
        with self._session_factory() as session:
            rows = session.execute(
                sa.select(UsageRow.provider, sa.func.sum(UsageRow.cost_usd))
                .where(UsageRow.ts >= start)
                .group_by(UsageRow.provider)
            )
            return {str(provider): float(total or 0.0) for provider, total in rows}
