"""Task repository: domain Task <-> tasks table."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from easypypilot.domain.states import ACTIVE_STATES, TaskState
from easypypilot.domain.task import Task
from easypypilot.infrastructure.storage.models import TaskRow


class TaskRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get(self, task_id: str) -> Task | None:
        with self._session_factory() as session:
            row = session.get(TaskRow, task_id)
            return None if row is None else _to_domain(row)

    def get_by_yougile(self, yougile_id: str) -> Task | None:
        with self._session_factory() as session:
            row = session.scalar(sa.select(TaskRow).where(TaskRow.yougile_id == yougile_id))
            return None if row is None else _to_domain(row)

    def get_by_key(self, key: str) -> Task | None:
        with self._session_factory() as session:
            row = session.scalar(sa.select(TaskRow).where(TaskRow.key == key))
            return None if row is None else _to_domain(row)

    def save(self, task: Task) -> None:
        with self._session_factory() as session:
            row = session.get(TaskRow, task.id)
            if row is None:
                row = TaskRow(id=task.id)
                session.add(row)
            row.key = task.key
            row.yougile_id = task.yougile_id
            row.board_id = task.board_id
            row.column_id = task.column_id
            row.title = task.title
            row.description_md = task.description_md
            row.status = task.status.value
            row.profile = task.profile
            row.task_type = task.task_type
            row.priority = task.priority
            row.projects_json = list(task.projects)
            row.attempts = task.attempts
            row.fix_attempts = task.fix_attempts
            row.round = task.round
            row.version = task.version
            row.updated_at = task.updated_at
            session.commit()

    def list_unfinished(self) -> list[Task]:
        states = [state.value for state in ACTIVE_STATES]
        with self._session_factory() as session:
            rows = session.scalars(
                sa.select(TaskRow).where(TaskRow.status.in_(states)).order_by(TaskRow.created_at)
            )
            return [_to_domain(row) for row in rows]

    def counts_by_state(self) -> dict[str, int]:
        with self._session_factory() as session:
            rows = session.execute(
                sa.select(TaskRow.status, sa.func.count()).group_by(TaskRow.status)
            )
            return {str(status): int(count) for status, count in rows}

    def recent(self, limit: int = 10) -> list[Task]:
        with self._session_factory() as session:
            rows = session.scalars(
                sa.select(TaskRow).order_by(TaskRow.updated_at.desc()).limit(limit)
            )
            return [_to_domain(row) for row in rows]


def _to_domain(row: TaskRow) -> Task:
    return Task(
        id=row.id,
        key=row.key,
        title=row.title,
        status=TaskState(row.status),
        yougile_id=row.yougile_id,
        board_id=row.board_id,
        column_id=row.column_id,
        description_md=row.description_md,
        profile=row.profile,
        task_type=row.task_type,
        priority=row.priority,
        projects=list(row.projects_json or []),
        attempts=row.attempts,
        fix_attempts=row.fix_attempts,
        round=row.round,
        version=row.version,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
