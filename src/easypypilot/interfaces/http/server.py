"""Build the local HTTP app (dashboard, health, metrics) from bootstrap."""

from __future__ import annotations

from fastapi import FastAPI

from easypypilot.config.bootstrap import Bootstrap
from easypypilot.config.service import SettingsService
from easypypilot.infrastructure.observability.health import HealthChecker
from easypypilot.infrastructure.storage.db import Database
from easypypilot.infrastructure.storage.memory import MemoryStore
from easypypilot.infrastructure.storage.repositories.runs import StatsRepository
from easypypilot.infrastructure.storage.repositories.settings import SettingsRepository
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository
from easypypilot.infrastructure.storage.repositories.usage import UsageRepository
from easypypilot.interfaces.http.app import create_app
from easypypilot.interfaces.http.dashboard import DashboardService


def build_app(bootstrap: Bootstrap) -> FastAPI:
    database = Database(bootstrap.database_url)
    factory = database.session_factory
    checker = HealthChecker(
        database,
        bootstrap.home,
        binaries={"git": True, "codex": True, "opencode": True, "qwen": False},
    )
    dashboard = DashboardService(
        tasks=TaskRepository(factory),
        settings=SettingsService(SettingsRepository(factory)),
        stats=StatsRepository(factory),
        usage=UsageRepository(factory),
        memory=MemoryStore(bootstrap.home / "memory"),
    )
    return create_app(checker, dashboard=dashboard)
