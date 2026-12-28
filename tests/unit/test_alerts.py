"""Tests for the alert service."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

from easypypilot.application.alerts import AlertService
from easypypilot.application.budget import BudgetService
from easypypilot.config.service import SettingsService
from easypypilot.infrastructure.storage.db import Database
from easypypilot.infrastructure.storage.repositories.outbox import OutboxRepository
from easypypilot.infrastructure.storage.repositories.settings import SettingsRepository
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository
from easypypilot.infrastructure.storage.repositories.usage import UsageRepository


def make_services(tmp_path):
    database = Database.from_path(tmp_path / "alerts.db")
    database.create_all()
    factory = database.session_factory
    settings = SettingsService(SettingsRepository(factory))
    usage = UsageRepository(factory)
    budget = BudgetService(settings, usage)
    tasks = TaskRepository(factory)
    outbox = OutboxRepository(factory)
    notifier = Mock()
    alerts = AlertService(
        settings=settings,
        budget=budget,
        tasks=tasks,
        outbox=outbox,
        notifier=notifier,
    )
    return alerts, settings, budget, usage, tasks, outbox, notifier, database


def test_budget_warning_at_80_percent(tmp_path):
    alerts, settings, budget, usage, *_ = make_services(tmp_path)
    usage.record(
        task_id=None, provider="openrouter", model="m", tokens_in=0, tokens_out=0, cost_usd=80.0
    )
    settings.set("alert.budget_warn_percent", 80)
    settings.set("alert.budget_critical_percent", 100)
    settings.set("alert.budget.monthly_limit_usd", 100.0)

    alerts.check_budget()
    alerts._notifier.send.assert_called_once()
    text = alerts._notifier.send.call_args[0][0]
    assert "80%" in text
    assert "80.00" in text


def test_budget_critical_at_100_percent(tmp_path):
    alerts, settings, budget, usage, *_ = make_services(tmp_path)
    usage.record(
        task_id=None, provider="openrouter", model="m", tokens_in=0, tokens_out=0, cost_usd=100.0
    )
    settings.set("alert.budget_warn_percent", 80)
    settings.set("alert.budget_critical_percent", 100)
    settings.set("alert.budget.monthly_limit_usd", 100.0)

    alerts.check_budget()
    alerts._notifier.send.assert_called_once()
    text = alerts._notifier.send.call_args[0][0]
    assert "100%" in text
    assert "🚨" in text


def test_budget_does_not_spam(tmp_path):
    alerts, settings, budget, usage, *_ = make_services(tmp_path)
    usage.record(
        task_id=None, provider="openrouter", model="m", tokens_in=0, tokens_out=0, cost_usd=90.0
    )
    settings.set("alert.budget_warn_percent", 80)
    settings.set("alert.budget_critical_percent", 100)
    settings.set("alert.budget.monthly_limit_usd", 100.0)

    # First call sends alert
    alerts.check_budget()
    assert alerts._notifier.send.call_count == 1
    # Immediate second call does not send (same day/window)
    alerts.check_budget()
    assert alerts._notifier.send.call_count == 1


def test_failure_series_alerts(tmp_path):
    alerts, settings, *_ = make_services(tmp_path)
    settings.set("alert.failure_series_limit", 3)

    for i in range(2):
        alerts.record_failure(f"task-{i}", ok=False)
    assert alerts._notifier.send.call_count == 0

    alerts.record_failure("task-3", ok=False)
    assert alerts._notifier.send.call_count == 1
    text = alerts._notifier.send.call_args[0][0]
    assert "3 подряд" in text
    assert "task-3" in text


def test_failure_counter_resets_on_success(tmp_path):
    alerts, settings, *_ = make_services(tmp_path)
    settings.set("alert.failure_series_limit", 3)

    alerts.record_failure("task-1", ok=False)
    alerts.record_failure("task-2", ok=False)
    alerts.record_failure("task-3", ok=True)
    assert alerts._notifier.send.call_count == 0


def test_outbox_stuck_alert(tmp_path):
    alerts, settings, *_ = make_services(tmp_path)
    settings.set("alert.outbox_stuck_minutes", 15)

    old = datetime.now(UTC) - timedelta(minutes=30)
    row_id = alerts._outbox.add("yougile.comment", {"task_id": "1", "text": "x"})
    import sqlalchemy as sa

    from easypypilot.infrastructure.storage.models import OutboxRow

    with alerts._outbox._session_factory() as session:
        session.execute(
            sa.update(OutboxRow).where(OutboxRow.id == row_id).values(created_at=old)
        )
        session.commit()

    alerts.check_outbox()
    alerts._notifier.send.assert_called_once()
    text = alerts._notifier.send.call_args[0][0]
    assert "застрял" in text
    assert "yougile.comment" in text


def test_outbox_not_stuck_when_recent(tmp_path):
    alerts, *_ = make_services(tmp_path)
    settings = alerts._settings
    settings.set("alert.outbox_stuck_minutes", 15)

    alerts._outbox.add("yougile.comment", {"task_id": "1", "text": "x"})
    alerts.check_outbox()
    alerts._notifier.send.assert_not_called()
