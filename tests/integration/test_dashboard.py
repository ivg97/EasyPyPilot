from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from easypypilot.config.service import SettingsService
from easypypilot.domain.task import Task
from easypypilot.infrastructure.observability.health import HealthChecker
from easypypilot.infrastructure.storage.db import Database
from easypypilot.infrastructure.storage.memory import MemoryStore
from easypypilot.infrastructure.storage.repositories.runs import (
    AgentRunRepository,
    StatsRepository,
    StepRunRepository,
)
from easypypilot.infrastructure.storage.repositories.settings import SettingsRepository
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository
from easypypilot.infrastructure.storage.repositories.usage import UsageRepository
from easypypilot.interfaces.http.app import create_app
from easypypilot.interfaces.http.dashboard import DashboardService


def build(tmp_path: Path) -> tuple[Database, DashboardService]:
    database = Database.from_path(tmp_path / "test.db")
    database.create_all()
    factory = database.session_factory

    tasks = TaskRepository(factory)
    tasks.save(Task(id="t1", key="EPP-1", title="Добавить кеш", task_type="feature"))

    steps = StepRunRepository(factory)
    step = steps.start(
        task_id="t1", run_id="r1", step="implement", agent="codex", model="gpt-x"
    )
    steps.finish(step, status="ok", tokens_in=10, tokens_out=5)
    AgentRunRepository(factory).record(
        task_id="t1",
        step_run_id=step,
        agent="codex",
        model="gpt-x",
        session_id=None,
        exit_code=0,
    )
    UsageRepository(factory).record(
        task_id="t1",
        provider="openrouter",
        model="m",
        tokens_in=1,
        tokens_out=1,
        cost_usd=1.5,
    )
    memory = MemoryStore(tmp_path / "memory")
    memory.propose("demo", "decisions", "x")

    service = DashboardService(
        tasks=tasks,
        settings=SettingsService(SettingsRepository(factory)),
        stats=StatsRepository(factory),
        usage=UsageRepository(factory),
        memory=memory,
    )
    return database, service


def test_snapshot(tmp_path: Path) -> None:
    database, service = build(tmp_path)
    try:
        data = service.snapshot()
        assert data.task_counts == {"new": 1}
        assert data.budget.spent_total == 1.5
        assert data.stats[0].agent == "codex"
        assert data.pending_memory == 1
        assert data.recent[0].key == "EPP-1"
        assert data.language == "ru"
    finally:
        database.dispose()


def test_dashboard_is_localized(tmp_path: Path) -> None:
    database, service = build(tmp_path)
    try:
        client = TestClient(
            create_app(HealthChecker(database, tmp_path, binaries={}), dashboard=service)
        )

        ru = client.get("/")
        assert ru.status_code == 200
        assert "панель управления" in ru.text
        assert "Задачи по состояниям" in ru.text

        en = client.get("/?lang=en")
        assert en.status_code == 200
        assert "EasyPyPilot · dashboard" in en.text
        assert "Tasks by state" in en.text
    finally:
        database.dispose()
