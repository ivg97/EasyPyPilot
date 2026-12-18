"""Questions asked by an agent and answered by a human."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum


class QuestionStatus(StrEnum):
    OPEN = "open"
    ANSWERED = "answered"


@dataclass
class Question:
    id: str
    task_id: str
    text: str
    status: QuestionStatus = QuestionStatus.OPEN
    answer: str | None = None
    channel: str = "yougile"
    asked_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    answered_at: datetime | None = None

    def answer_with(self, answer: str) -> None:
        if self.status is QuestionStatus.ANSWERED:
            raise ValueError("Вопрос уже отвечен")
        self.answer = answer
        self.status = QuestionStatus.ANSWERED
        self.answered_at = datetime.now(UTC)
