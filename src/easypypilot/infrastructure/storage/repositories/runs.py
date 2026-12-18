"""Step and agent run repositories + model statistics."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from easypypilot.infrastructure.storage.models import AgentRunRow, StepRunRow, TaskRow


def _utcnow_naive() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class StepRunRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def start(
        self,
        *,
        task_id: str,
        run_id: str,
        step: str,
        agent: str | None = None,
        model: str | None = None,
        attempt: int = 1,
    ) -> str:
        step_run_id = uuid4().hex
        with self._session_factory() as session:
            session.add(
                StepRunRow(
                    id=step_run_id,
                    task_id=task_id,
                    run_id=run_id,
                    step=step,
                    attempt=attempt,
                    status="running",
                    agent=agent,
                    model=model,
                    started_at=_utcnow_naive(),
                )
            )
            session.commit()
        return step_run_id

    def finish(
        self,
        step_run_id: str,
        *,
        status: str,
        tokens_in: int = 0,
        tokens_out: int = 0,
        cost_usd: float = 0.0,
        error: str | None = None,
    ) -> None:
        with self._session_factory() as session:
            row = session.get(StepRunRow, step_run_id)
            if row is None:
                return
            row.status = status
            row.tokens_in = tokens_in
            row.tokens_out = tokens_out
            row.cost_usd = cost_usd
            row.error = error
            row.finished_at = _utcnow_naive()
            session.commit()


class AgentRunRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def record(
        self,
        *,
        task_id: str,
        step_run_id: str | None,
        agent: str,
        model: str,
        session_id: str | None,
        exit_code: int,
    ) -> str:
        agent_run_id = uuid4().hex
        now = _utcnow_naive()
        with self._session_factory() as session:
            session.add(
                AgentRunRow(
                    id=agent_run_id,
                    task_id=task_id,
                    step_run_id=step_run_id,
                    agent=agent,
                    model=model,
                    session_id=session_id,
                    started_at=now,
                    finished_at=now,
                    exit_code=exit_code,
                )
            )
            session.commit()
        return agent_run_id


@dataclass(frozen=True)
class ModelTaskStat:
    agent: str
    model: str
    task_type: str
    runs: int
    successes: int
    tokens_in: int
    tokens_out: int
    cost_usd: float

    @property
    def success_rate(self) -> float:
        return self.successes / self.runs if self.runs else 0.0


class StatsRepository:
    """Aggregates ``model x task type`` from step_runs joined with tasks."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def model_task_stats(self) -> list[ModelTaskStat]:
        agent = sa.func.coalesce(StepRunRow.agent, "unknown")
        model = sa.func.coalesce(StepRunRow.model, "default")
        success = sa.func.sum(
            sa.case((StepRunRow.status == "ok", 1), else_=0)
        )
        with self._session_factory() as session:
            rows = session.execute(
                sa.select(
                    agent,
                    model,
                    TaskRow.task_type,
                    sa.func.count(StepRunRow.id),
                    success,
                    sa.func.coalesce(sa.func.sum(StepRunRow.tokens_in), 0),
                    sa.func.coalesce(sa.func.sum(StepRunRow.tokens_out), 0),
                    sa.func.coalesce(sa.func.sum(StepRunRow.cost_usd), 0.0),
                )
                .join(TaskRow, TaskRow.id == StepRunRow.task_id)
                .group_by(agent, model, TaskRow.task_type)
                .order_by(TaskRow.task_type, agent, model)
            )
            return [
                ModelTaskStat(
                    agent=str(row[0]),
                    model=str(row[1]),
                    task_type=str(row[2]),
                    runs=int(row[3]),
                    successes=int(row[4] or 0),
                    tokens_in=int(row[5] or 0),
                    tokens_out=int(row[6] or 0),
                    cost_usd=float(row[7] or 0.0),
                )
                for row in rows
            ]
