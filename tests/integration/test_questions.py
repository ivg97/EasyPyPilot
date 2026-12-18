from __future__ import annotations

from datetime import UTC, datetime

from easypypilot.domain.question import Question
from easypypilot.infrastructure.storage.repositories.questions import QuestionRepository


def test_create_answer_and_list(database) -> None:
    from easypypilot.domain.task import Task
    from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository

    TaskRepository(database.session_factory).save(Task(id="t1", key="EPP-1", title="T"))
    repo = QuestionRepository(database.session_factory)
    question = Question(
        id="q1",
        task_id="t1",
        text="Какой TTL?",
        asked_at=datetime(2026, 1, 1, 10, 30, tzinfo=UTC),
    )
    repo.create(question)

    open_question = repo.get_open_by_task("t1")
    assert open_question is not None
    assert open_question.text == "Какой TTL?"
    assert [item.id for item in repo.list_open()] == ["q1"]

    assert repo.answer("q1", "600 секунд") is True
    assert repo.get_open_by_task("t1") is None
    assert repo.list_open() == []
    assert repo.answer("q1", "повторно") is False
