"""Detect answers to open questions from YouGile comments."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from easypypilot.infrastructure.storage.repositories.questions import QuestionRepository
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository

BOT_PREFIX = "🤖 EasyPyPilot"
Resume = Callable[[str, str], object | None]


@dataclass(frozen=True)
class Comment:
    text: str
    created_at: datetime | None
    is_bot: bool


def parse_timestamp(value: object) -> datetime | None:
    if isinstance(value, (int, float)):
        seconds = float(value)
        if seconds > 10**11:  # millisecond epoch (e.g. YouGile message ids)
            seconds /= 1000
        return datetime.fromtimestamp(seconds, UTC)
    if isinstance(value, str) and value.strip():
        raw = value.strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(raw)
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return None


def parse_comment(payload: dict[str, Any]) -> Comment | None:
    text = str(payload.get("text") or payload.get("body") or "").strip()
    if not text:
        return None
    created = parse_timestamp(
        payload.get("createdAt")
        or payload.get("created_at")
        or payload.get("timestamp")
        or payload.get("ts")
        or payload.get("id")
    )
    is_bot = bool(payload.get("fromBot")) or text.startswith(BOT_PREFIX)
    return Comment(text=text, created_at=created, is_bot=is_bot)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def find_answer(comments: list[Comment], asked_at: datetime) -> str | None:
    human = [comment for comment in comments if not comment.is_bot]
    if not human:
        return None
    asked = _utc(asked_at)
    timed = [comment for comment in human if comment.created_at is not None]
    if timed:
        after = [comment for comment in timed if _utc(comment.created_at) >= asked]  # type: ignore[arg-type]
        return after[0].text if after else None
    # No timestamps at all: assume the last human message is the answer.
    return human[-1].text


class YouGileAnswerPoller:
    """Polls open questions and resumes tasks when a human answered."""

    def __init__(
        self,
        client: Any,
        questions: QuestionRepository,
        tasks: TaskRepository,
        resume: Resume,
    ) -> None:
        self._client = client
        self._questions = questions
        self._tasks = tasks
        self._resume = resume

    def poll(self) -> int:
        answered = 0
        for question in self._questions.list_open():
            task = self._tasks.get(question.task_id)
            if task is None or not task.yougile_id:
                continue
            comments = [
                comment
                for comment in (
                    parse_comment(payload)
                    for payload in self._client.list_comments(task.yougile_id)
                )
                if comment is not None
            ]
            answer = find_answer(comments, question.asked_at)
            if answer and self._resume(task.key, answer) is not None:
                answered += 1
        return answered
