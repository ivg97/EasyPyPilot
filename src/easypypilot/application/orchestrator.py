"""Main loop: intake from the tracker and dispatch outbox messages.

Tasks run in a thread pool: the pipeline is synchronous and spawns agent
subprocesses, so threads give real parallelism without rewriting the
pipeline to asyncio.
"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import structlog

from easypypilot.application.alerts import AlertService
from easypypilot.application.answers import AnswerIntake
from easypypilot.application.outbox import OutboxChannel, OutboxDispatcher
from easypypilot.application.pipeline import Pipeline, PipelineResult
from easypypilot.application.ports import TaskSource
from easypypilot.config.service import SettingsService
from easypypilot.domain.states import ACTIVE_STATES, InvalidTransitionError
from easypypilot.infrastructure.observability.metrics import QUEUE_DEPTH, WORKER_SLOTS_BUSY
from easypypilot.infrastructure.retention import cleanup_artifacts, cleanup_workspaces, rotate_logs
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository

_log = structlog.get_logger(__name__)


@dataclass
class _Running:
    external_id: str
    future: Future[PipelineResult]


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
        home: Path,
        answer_intake: AnswerIntake | None = None,
        alerts: AlertService | None = None,
        pool: ThreadPoolExecutor | None = None,
        max_workers: int | None = None,
    ) -> None:
        self._pipeline = pipeline
        self._source = source
        self._tasks = tasks
        self._channel = channel
        self._dispatcher = dispatcher
        self._settings = settings
        self._answer_intake = answer_intake
        self._alerts = alerts

        self._max_slots = max(
            1,
            max_workers
            if max_workers is not None
            else int(settings.get("server.max_parallel_tasks")),
        )
        self._pool = pool or ThreadPoolExecutor(
            max_workers=self._max_slots, thread_name_prefix="easypypilot"
        )
        self._running: dict[Future[PipelineResult], _Running] = {}
        self._running_ids: set[str] = set()
        self._retention_calls = 0
        self._settings_home = home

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

    def run_once(self, *, wait: bool = False) -> int:
        """One intake cycle: poll answers, dispatch, reap, submit free slots."""
        if self._answer_intake is not None:
            self._answer_intake.poll()
        self._dispatcher.dispatch()
        self._reap()
        if self._alerts is not None:
            self._alerts.check_budget()
            self._alerts.check_outbox()
        self._retention_calls += 1
        if self._retention_calls % 60 == 0:
            self._run_retention()

        limit = max(
            1, min(int(self._settings.get("server.max_parallel_tasks")), self._max_slots)
        )
        incoming_tasks = self._source.fetch_ready()
        submitted = 0
        for incoming in incoming_tasks:
            self._reap()
            if len(self._running) >= limit:
                break
            if incoming.external_id in self._running_ids:
                continue
            if self._is_active_in_db(incoming.external_id):
                continue
            future = self._pool.submit(self._pipeline.handle, incoming)
            self._running[future] = _Running(incoming.external_id, future)
            self._running_ids.add(incoming.external_id)
            submitted += 1

        WORKER_SLOTS_BUSY.set(len(self._running))
        QUEUE_DEPTH.set(max(len(incoming_tasks) - submitted, 0))

        if wait:
            for future in list(self._running):
                future.result()
            self._reap()

        # Deliver side effects produced by tasks that finished in this cycle.
        self._dispatcher.dispatch()
        return submitted

    def shutdown(self, *, wait: bool = True) -> None:
        self._pool.shutdown(wait=wait)
        if wait:
            self._reap()

    def _reap(self) -> None:
        """Collect finished futures and free their slots."""
        finished = [future for future in self._running if future.done()]
        for future in finished:
            info = self._running.pop(future)
            self._running_ids.discard(info.external_id)
            try:
                result = future.result()
            except Exception:  # noqa: BLE001 - one broken task must not stop the loop
                _log.exception("task.crashed", external_id=info.external_id)
            else:
                _log.info(
                    "task.finished",
                    external_id=info.external_id,
                    ok=getattr(result, "ok", None),
                    message=getattr(result, "message", ""),
                )
                if self._alerts is not None:
                    self._alerts.record_failure(info.external_id, result.ok)
        WORKER_SLOTS_BUSY.set(len(self._running))

    def _is_active_in_db(self, external_id: str) -> bool:
        task = self._tasks.get_by_yougile(external_id)
        return task is not None and task.status in ACTIVE_STATES

    def _run_retention(self) -> None:
        """Rotate logs and clean old workspaces/artifacts."""
        max_age_ws = int(self._settings.get("retention.workspaces_max_age_days") or 7)
        max_age_art = int(self._settings.get("retention.artifacts_max_age_days") or 30)
        log_max_mb = int(self._settings.get("retention.log_max_size_mb") or 50)
        log_keep = int(self._settings.get("retention.log_keep") or 10)

        active_ids = {t.key for t in self._tasks.list_unfinished()}
        active_ids |= self._running_ids

        removed_ws = cleanup_workspaces(
            self._settings_home / "workspaces", max_age_ws, active_ids
        )
        removed_art = cleanup_artifacts(
            self._settings_home / "artifacts", max_age_art, active_ids
        )
        rotate_logs(self._settings_home / "logs", max_size_mb=log_max_mb, keep=log_keep)
        _log.info(
            "retention.run",
            removed_workspaces=removed_ws,
            removed_artifacts=removed_art,
        )
