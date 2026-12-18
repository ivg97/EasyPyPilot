from __future__ import annotations

from easypypilot.application.orchestrator import Orchestrator
from easypypilot.application.outbox import OutboxChannel, OutboxDispatcher
from easypypilot.application.ports import IncomingTask
from easypypilot.config.service import SettingsService
from easypypilot.domain.states import TaskState
from easypypilot.domain.task import Task
from easypypilot.infrastructure.storage.repositories.outbox import OutboxRepository
from easypypilot.infrastructure.storage.repositories.settings import SettingsRepository
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository


class StubSource:
    def __init__(self, tasks: list[IncomingTask]) -> None:
        self._tasks = tasks

    def fetch_ready(self) -> list[IncomingTask]:
        return list(self._tasks)

    def comment(self, external_id: str, text: str) -> None:
        raise AssertionError("direct comment is not expected")

    def move(self, external_id: str, column: str) -> None:
        raise AssertionError("direct move is not expected")


class StubPipeline:
    def __init__(self) -> None:
        self.handled: list[str] = []

    def handle(self, incoming: IncomingTask):
        self.handled.append(incoming.external_id)
        return None


def make_orchestrator(database, source: StubSource, pipeline: StubPipeline, intake=None):
    outbox = OutboxRepository(database.session_factory)
    channel = OutboxChannel(outbox)
    delivered: list[tuple[str, dict]] = []
    dispatcher = OutboxDispatcher(
        outbox,
        {
            "yougile.comment": lambda payload: delivered.append(("comment", payload)),
            "yougile.move": lambda payload: delivered.append(("move", payload)),
        },
    )
    orchestrator = Orchestrator(
        pipeline=pipeline,  # type: ignore[arg-type]
        source=source,
        tasks=TaskRepository(database.session_factory),
        channel=channel,
        dispatcher=dispatcher,
        settings=SettingsService(SettingsRepository(database.session_factory)),
        answer_intake=intake,
    )
    return orchestrator, delivered


def test_startup_requeues_unfinished_tasks(database) -> None:
    tasks = TaskRepository(database.session_factory)
    task = Task(id="t1", key="EPP-1", title="x", yougile_id="42")
    task.transition_to(TaskState.TRIAGED)
    task.transition_to(TaskState.IMPLEMENTING)
    tasks.save(task)

    orchestrator, delivered = make_orchestrator(database, StubSource([]), StubPipeline())
    assert orchestrator.startup() == 1

    reloaded = tasks.get("t1")
    assert reloaded is not None
    assert reloaded.status is TaskState.QUEUED
    expected_comment = (
        "comment",
        {"task_id": "42", "text": "Сервис перезапущен, задача возвращена в очередь."},
    )
    assert expected_comment in delivered
    assert ("move", {"task_id": "42", "column": "todo"}) in delivered


def test_run_once_respects_parallel_limit(database) -> None:
    source = StubSource(
        [
            IncomingTask("a", "A", ""),
            IncomingTask("b", "B", ""),
            IncomingTask("c", "C", ""),
        ]
    )
    pipeline = StubPipeline()
    orchestrator, _ = make_orchestrator(database, source, pipeline)

    assert orchestrator.run_once() == 2
    assert pipeline.handled == ["a", "b"]


def test_run_once_polls_answers_first(database) -> None:
    class StubIntake:
        def __init__(self) -> None:
            self.calls = 0

        def poll(self) -> int:
            self.calls += 1
            return 0

    intake = StubIntake()
    orchestrator, _ = make_orchestrator(database, StubSource([]), StubPipeline(), intake)

    orchestrator.run_once()

    assert intake.calls == 1
