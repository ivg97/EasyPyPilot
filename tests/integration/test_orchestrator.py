from __future__ import annotations

import threading
from pathlib import Path

from easypypilot.application.orchestrator import Orchestrator
from easypypilot.application.outbox import OutboxChannel, OutboxDispatcher
from easypypilot.application.pipeline import PipelineResult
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
        return PipelineResult(task_key=incoming.external_id, ok=True, message="done")


def make_orchestrator(
    database,
    source: StubSource,
    pipeline: StubPipeline,
    intake=None,
    home: Path | None = None,
):
    outbox = OutboxRepository(database.session_factory)
    channel = OutboxChannel(outbox)
    delivered: list[tuple[str, dict]] = []
    dispatcher = OutboxDispatcher(
        outbox,
        {
            "yougile.comment": lambda payload: delivered.append(("comment", payload)),
            "yougile.move": lambda payload: delivered.append(("move", payload)),
            "telegram.send": lambda payload: delivered.append(("telegram", payload)),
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
        alerts=None,
        home=home or Path.home() / "easypypilot-test",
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


def test_run_once_processes_fast_tasks(database) -> None:
    source = StubSource(
        [
            IncomingTask("a", "A", ""),
            IncomingTask("b", "B", ""),
            IncomingTask("c", "C", ""),
        ]
    )
    pipeline = StubPipeline()
    orchestrator, _ = make_orchestrator(database, source, pipeline)

    # Fast tasks free their slot inside the cycle, so all three get processed.
    assert orchestrator.run_once(wait=True) == 3
    assert sorted(pipeline.handled) == ["a", "b", "c"]
    orchestrator.shutdown()


def test_tasks_run_in_parallel(database) -> None:
    class BlockingPipeline:
        def __init__(self) -> None:
            self.barrier = threading.Barrier(2)
            self.release = threading.Event()
            self.handled: list[str] = []

        def handle(self, incoming: IncomingTask) -> PipelineResult:
            self.barrier.wait(timeout=5)
            self.release.wait(timeout=5)
            self.handled.append(incoming.external_id)
            return PipelineResult(task_key=incoming.external_id, ok=True, message="done")

    source = StubSource(
        [
            IncomingTask("a", "A", ""),
            IncomingTask("b", "B", ""),
            IncomingTask("c", "C", ""),
        ]
    )
    pipeline = BlockingPipeline()
    orchestrator, _ = make_orchestrator(database, source, pipeline)  # type: ignore[arg-type]

    assert orchestrator.run_once() == 2
    pipeline.release.set()
    orchestrator.shutdown(wait=True)

    # The third task was never submitted: the two slots were busy.
    assert sorted(pipeline.handled) == ["a", "b"]


def test_outbox_from_finished_task_is_dispatched(database) -> None:
    outbox = OutboxRepository(database.session_factory)

    class EnqueuePipeline:
        def handle(self, incoming: IncomingTask) -> PipelineResult:
            outbox.add("telegram.send", {"text": incoming.external_id})
            return PipelineResult(task_key=incoming.external_id, ok=True, message="done")

    orchestrator, delivered = make_orchestrator(
        database,
        StubSource([IncomingTask("a", "A", "")]),
        EnqueuePipeline(),  # type: ignore[arg-type]
    )

    orchestrator.run_once(wait=True)

    assert ("telegram", {"text": "a"}) in delivered


def test_running_task_is_not_submitted_twice(database) -> None:
    class SlowPipeline:
        def __init__(self) -> None:
            self.started = threading.Event()
            self.release = threading.Event()
            self.calls = 0

        def handle(self, incoming: IncomingTask) -> PipelineResult:
            self.calls += 1
            self.started.set()
            self.release.wait(timeout=5)
            return PipelineResult(task_key=incoming.external_id, ok=True, message="done")

    source = StubSource([IncomingTask("a", "A", "")])
    pipeline = SlowPipeline()
    orchestrator, _ = make_orchestrator(database, source, pipeline)  # type: ignore[arg-type]

    orchestrator.run_once()
    assert pipeline.started.wait(timeout=5)
    orchestrator.run_once()
    pipeline.release.set()
    orchestrator.shutdown(wait=True)

    assert pipeline.calls == 1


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
