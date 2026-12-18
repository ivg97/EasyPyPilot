"""Main loop: intake from the tracker and dispatch outbox messages."""

from __future__ import annotations

from easypypilot.application.answers import AnswerIntake
from easypypilot.application.outbox import OutboxChannel, OutboxDispatcher
from easypypilot.application.pipeline import Pipeline
from easypypilot.application.ports import TaskSource
from easypypilot.config.service import SettingsService
from easypypilot.domain.states import InvalidTransitionError
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository


class Orchestrator:
    def __init__(
        self,
        *,
        pipeline: Pipeline,
        source: TaskSource,
        tasks: TaskRepository,
        channel: OutboxChannel,
        dispatcher: OutboxDispatcher,
        settings: SettingsService,
        answer_intake: AnswerIntake | None = None,
    ) -> None:
        self._pipeline = pipeline
        self._source = source
        self._tasks = tasks
        self._channel = channel
        self._dispatcher = dispatcher
        self._settings = settings
        self._answer_intake = answer_intake

    def startup(self) -> int:
        """Requeue tasks that were in flight when the service stopped."""
        requeued = 0
        for task in self._tasks.list_unfinished():
            try:
                task.requeue()
            except InvalidTransitionError:
                continue
            self._tasks.save(task)
            if task.yougile_id:
                self._channel.comment(
                    task.yougile_id,
                    "Сервис перезапущен, задача возвращена в очередь.",
                )
                self._channel.move(task.yougile_id, "todo")
            requeued += 1
        self._dispatcher.dispatch()
        return requeued

    def run_once(self) -> int:
        if self._answer_intake is not None:
            self._answer_intake.poll()
        limit = int(self._settings.get("server.max_parallel_tasks"))
        processed = 0
        for incoming in self._source.fetch_ready()[:limit]:
            self._pipeline.handle(incoming)
            processed += 1
        self._dispatcher.dispatch()
        return processed
