"""Telegram alerts: budget, failure series, stuck outbox.

State (last alert timestamps, failure counter) is stored in the settings
table so the service can restart without re-sending the same alert.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from easypypilot.application.budget import BudgetService
from easypypilot.application.ports import Notifier
from easypypilot.config.service import SettingsService
from easypypilot.infrastructure.storage.repositories.outbox import OutboxRepository
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository


class AlertService:
    def __init__(
        self,
        *,
        settings: SettingsService,
        budget: BudgetService,
        tasks: TaskRepository,
        outbox: OutboxRepository,
        notifier: Notifier,
    ) -> None:
        self._settings = settings
        self._budget = budget
        self._tasks = tasks
        self._outbox = outbox
        self._notifier = notifier

    def _get_int(self, key: str, default: int) -> int:
        try:
            return int(self._settings.get(key) or default)
        except (TypeError, ValueError):
            return default

    def _should_alert(self, key: str, now: datetime, *, hours: int) -> bool:
        last = self._settings.get(key)
        if not last:
            return True
        try:
            last_time = datetime.fromisoformat(str(last))
        except ValueError:
            return True
        return (now - last_time) >= timedelta(hours=hours)

    def _mark_alert(self, key: str, now: datetime) -> None:
        self._settings.set(key, now.isoformat())

    def check_budget(self) -> None:
        snapshot = self._budget.snapshot()
        limit = snapshot.limit_total
        if limit is None or limit <= 0:
            return
        now = datetime.now(UTC).replace(tzinfo=None)
        pct = snapshot.spent_total / limit * 100
        warn = self._get_int("alert.budget_warn_percent", 80)
        crit = self._get_int("alert.budget_critical_percent", 100)
        if pct >= crit and self._should_alert("alert.budget.critical.sent_at", now, hours=1):
            self._notifier.send(
                "🚨 Бюджет платных API исчерпан: "
                f"{snapshot.spent_total:.2f}/{limit:.2f} $ ({pct:.0f}%)"
            )
            self._mark_alert("alert.budget.critical.sent_at", now)
        elif pct >= warn and self._should_alert("alert.budget.warning.sent_at", now, hours=6):
            self._notifier.send(
                "⚠️ Бюджет платных API: "
                f"{snapshot.spent_total:.2f}/{limit:.2f} $ ({pct:.0f}%)"
            )
            self._mark_alert("alert.budget.warning.sent_at", now)

    def record_failure(self, task_key: str, ok: bool) -> None:
        key = "alert.failures.consecutive_count"
        try:
            count = int(self._settings.get(key) or 0)
        except (TypeError, ValueError):
            count = 0
        if ok:
            if count > 0:
                self._settings.set(key, 0)
            return
        count += 1
        self._settings.set(key, count)
        limit = self._get_int("alert.failure_series_limit", 3)
        if count >= limit:
            now = datetime.now(UTC)
            if self._should_alert("alert.failures.last_sent_at", now, hours=1):
                self._notifier.send(
                    f"🔴 Серия сбоев задач: {count} подряд. "
                    f"Последняя: {task_key}"
                )
                self._mark_alert("alert.failures.last_sent_at", now)

    def check_outbox(self) -> None:
        stuck_minutes = self._get_int("alert.outbox_stuck_minutes", 15)
        now = datetime.now(UTC).replace(tzinfo=None)
        for row in self._outbox.pending():
            created = row.created_at
            if created is None:
                continue
            # OutboxRow stores naive UTC timestamps.
            if created.tzinfo is not None:
                created = created.replace(tzinfo=None)
            if (now - created).total_seconds() > stuck_minutes * 60:
                key = f"alert.outbox.stuck.{row.id}"
                if self._should_alert(key, now, hours=1):
                    self._notifier.send(
                        f"📬 Outbox застрял: сообщение {row.kind} "
                        f"(попыток {row.attempts}, ошибка: {row.last_error or '—'})"
                    )
                    self._mark_alert(key, now)
