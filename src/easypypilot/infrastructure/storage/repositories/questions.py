"""Question repository."""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from easypypilot.domain.question import Question, QuestionStatus
from easypypilot.infrastructure.storage.models import QuestionRow


class QuestionRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def create(self, question: Question) -> None:
        with self._session_factory() as session:
            session.add(
                QuestionRow(
                    id=question.id,
                    task_id=question.task_id,
                    text=question.text,
                    status=question.status.value,
                    channel=question.channel,
                    asked_at=question.asked_at,
                )
            )
            session.commit()

    def get_open_by_task(self, task_id: str) -> Question | None:
        with self._session_factory() as session:
            row = session.scalar(
                sa.select(QuestionRow)
                .where(
                    QuestionRow.task_id == task_id,
                    QuestionRow.status == QuestionStatus.OPEN.value,
                )
                .order_by(QuestionRow.id.desc())
            )
            return None if row is None else _to_domain(row)

    def answer(self, question_id: str, answer: str) -> bool:
        with self._session_factory() as session:
            row = session.get(QuestionRow, question_id)
            if row is None or row.status != QuestionStatus.OPEN.value:
                return False
            row.answer = answer
            row.status = QuestionStatus.ANSWERED.value
            row.answered_at = datetime.now(UTC)
            session.commit()
            return True

    def list_open(self) -> list[Question]:
        with self._session_factory() as session:
            rows = session.scalars(
                sa.select(QuestionRow)
                .where(QuestionRow.status == QuestionStatus.OPEN.value)
                .order_by(QuestionRow.asked_at)
            )
            return [_to_domain(row) for row in rows]


def _to_domain(row: QuestionRow) -> Question:
    return Question(
        id=row.id,
        task_id=row.task_id,
        text=row.text,
        status=QuestionStatus(row.status),
        answer=row.answer,
        channel=row.channel,
        asked_at=row.asked_at,
        answered_at=row.answered_at,
    )
