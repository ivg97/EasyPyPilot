from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from easypypilot.config.service import SettingsService
from easypypilot.config.settings import SettingsError
from easypypilot.infrastructure.storage.db import Database
from easypypilot.infrastructure.storage.repositories.settings import SettingsRepository


@pytest.fixture
def service(tmp_path: Path) -> Iterator[SettingsService]:
    database = Database.from_path(tmp_path / "test.db")
    database.create_all()
    yield SettingsService(SettingsRepository(database.session_factory))
    database.dispose()


def test_default_value(service: SettingsService) -> None:
    assert service.get("autonomy.mode") == "balanced"


def test_set_and_override(service: SettingsService) -> None:
    service.set("budget.monthly_limit_usd", 50.0)
    assert service.get("budget.monthly_limit_usd") == 50.0


def test_precedence_task_project_global(service: SettingsService) -> None:
    key = "budget.monthly_limit_usd"
    service.set(key, 50.0)
    service.set(key, 10.0, scope="project", scope_id="tariff-service")
    service.set(key, 5.0, scope="task", scope_id="EPP-1")

    assert service.get(key) == 50.0
    assert service.get(key, project="tariff-service") == 10.0
    assert service.get(key, project="tariff-service", task="EPP-1") == 5.0
    assert service.get(key, project="other") == 50.0


def test_unknown_key_rejected(service: SettingsService) -> None:
    with pytest.raises(SettingsError):
        service.set("no.such.setting", 1)


def test_wrong_type_rejected(service: SettingsService) -> None:
    with pytest.raises(SettingsError):
        service.set("server.max_parallel_tasks", "two")


def test_enum_rejected(service: SettingsService) -> None:
    with pytest.raises(SettingsError):
        service.set("autonomy.mode", "yolo")


def test_non_global_scope_requires_id(service: SettingsService) -> None:
    with pytest.raises(ValueError):
        service.set("autonomy.mode", "cautious", scope="project")


def test_history_is_recorded(service: SettingsService) -> None:
    service.set("autonomy.mode", "cautious")
    service.set("autonomy.mode", "autonomous")
    history = service.history("autonomy.mode")
    assert history[0]["new"] == "autonomous"
    assert history[0]["old"] == "cautious"


def test_unset(service: SettingsService) -> None:
    service.set("autonomy.mode", "cautious")
    assert service.unset("autonomy.mode") is True
    assert service.get("autonomy.mode") == "balanced"
