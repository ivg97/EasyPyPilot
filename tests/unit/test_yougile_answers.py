from __future__ import annotations

from datetime import UTC, datetime

from easypypilot.domain.question import Question
from easypypilot.domain.states import TaskState
from easypypilot.domain.task import Task
from easypypilot.infrastructure.storage.repositories.questions import QuestionRepository
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository
from easypypilot.infrastructure.trackers.yougile.answers import (
    Comment,
    YouGileAnswerPoller,
    find_answer,
    parse_comment,
)


def test_parse_comment_detects_bot_and_timestamp() -> None:
    bot = parse_comment(
        {"text": "🤖 EasyPyPilot · run:1", "createdAt": "2026-01-01T10:00:00Z"}
    )
    assert bot is not None
    assert bot.is_bot
    assert bot.created_at == datetime(2026, 1, 1, 10, 0, tzinfo=UTC)

    human = parse_comment({"text": "ответ", "timestamp": 1767261600})
    assert human is not None
    assert not human.is_bot
    assert human.created_at is not None

    by_id = parse_comment({"text": "ответ", "id": 1797628599124})
    assert by_id is not None
    assert by_id.created_at is not None
    assert by_id.created_at.year == 2026

    assert parse_comment({"text": "   "}) is None


def test_find_answer_prefers_human_comment_after_question() -> None:
    asked = datetime(2026, 1, 1, 10, 30, tzinfo=UTC)
    comments = [
        Comment("бот", datetime(2026, 1, 1, 10, 0, tzinfo=UTC), True),
        Comment("старый человек", datetime(2026, 1, 1, 10, 0, tzinfo=UTC), False),
        Comment("ответ", datetime(2026, 1, 1, 11, 0, tzinfo=UTC), False),
    ]
    assert find_answer(comments, asked) == "ответ"


def test_find_answer_without_timestamps_uses_last_human() -> None:
    asked = datetime(2026, 1, 1, 10, 30, tzinfo=UTC)
    comments = [
        Comment("первый", None, False),
        Comment("второй", None, False),
    ]
    assert find_answer(comments, asked) == "второй"


def test_poller_resumes_task(database) -> None:
    tasks = TaskRepository(database.session_factory)
    task = Task(id="t1", key="EPP-7", title="x", yougile_id="42")
    task.transition_to(TaskState.WAITING_ANSWER)
    tasks.save(task)

    questions = QuestionRepository(database.session_factory)
    questions.create(
        Question(
            id="q1",
            task_id="t1",
            text="Какой TTL?",
            asked_at=datetime(2026, 1, 1, 10, 30, tzinfo=UTC),
        )
    )

    class FakeClient:
        def list_comments(self, task_id: str) -> list[dict]:
            assert task_id == "42"
            return [
                {"text": "🤖 EasyPyPilot · run:1", "createdAt": "2026-01-01T10:31:00Z"},
                {"text": "600 секунд", "createdAt": "2026-01-01T11:00:00Z"},
            ]

    resumed: list[tuple[str, str]] = []

    def resume(key: str, text: str) -> object:
        resumed.append((key, text))
        open_question = questions.get_open_by_task("t1")
        assert open_question is not None
        questions.answer(open_question.id, text)
        return object()

    poller = YouGileAnswerPoller(FakeClient(), questions, tasks, resume)

    assert poller.poll() == 1
    assert resumed == [("EPP-7", "600 секунд")]
    assert questions.get_open_by_task("t1") is None
