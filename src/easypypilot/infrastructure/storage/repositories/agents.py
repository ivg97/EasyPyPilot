"""Agent registry repository."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from easypypilot.domain.agent import AgentInfo
from easypypilot.infrastructure.storage.models import AgentRow


class AgentRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get(self, name: str) -> AgentInfo | None:
        with self._session_factory() as session:
            row = session.get(AgentRow, name)
            return None if row is None else _to_domain(row)

    def list(self) -> list[AgentInfo]:
        with self._session_factory() as session:
            rows = session.scalars(sa.select(AgentRow).order_by(AgentRow.name))
            return [_to_domain(row) for row in rows]

    def upsert(self, agent: AgentInfo) -> None:
        with self._session_factory() as session:
            row = session.get(AgentRow, agent.name)
            if row is None:
                row = AgentRow(name=agent.name)
                session.add(row)
            row.kind = agent.kind
            row.executable = agent.executable
            row.enabled = agent.enabled
            row.default_model = agent.default_model
            row.cost_mode = agent.cost_mode
            row.limits_json = {**agent.limits, "models": list(agent.models)}
            session.commit()


def _to_domain(row: AgentRow) -> AgentInfo:
    limits = dict(row.limits_json or {})
    models = [str(item) for item in limits.pop("models", [])]
    return AgentInfo(
        name=row.name,
        kind=row.kind,
        executable=row.executable,
        enabled=row.enabled,
        default_model=row.default_model,
        cost_mode=row.cost_mode,
        models=models,
        limits=limits,
    )
