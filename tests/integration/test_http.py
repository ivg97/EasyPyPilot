from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from easypypilot.infrastructure.observability.health import HealthChecker
from easypypilot.infrastructure.storage.db import Database
from easypypilot.interfaces.http.app import create_app


def test_healthz_and_metrics(tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "test.db")
    database.create_all()
    try:
        client = TestClient(create_app(HealthChecker(database, tmp_path, binaries={"git": True})))

        health = client.get("/healthz")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "easypypilot_tasks_total" in metrics.text
    finally:
        database.dispose()


def test_healthz_fails_when_database_is_broken(tmp_path: Path) -> None:
    # Directory instead of a file makes SQLite fail to open the DB.
    broken = Database(f"sqlite:///{tmp_path / 'dir-as-db'}")
    (tmp_path / "dir-as-db").mkdir()
    try:
        client = TestClient(create_app(HealthChecker(broken, tmp_path, binaries={})))
        response = client.get("/healthz")
        assert response.status_code == 503
        assert response.json()["status"] == "fail"
    finally:
        broken.dispose()
