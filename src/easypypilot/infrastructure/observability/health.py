"""Health checks used by ``easypypilot doctor`` and ``/healthz``."""

from __future__ import annotations

import os
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import psutil
import sqlalchemy as sa

from easypypilot.infrastructure.storage.db import Database


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    detail: str
    required: bool = True


class HealthChecker:
    """Checks the minimum needed for the service to be useful."""

    def __init__(
        self,
        database: Database,
        home: Path,
        binaries: Mapping[str, bool] | None = None,
        min_free_gb: float = 1.0,
    ) -> None:
        self._database = database
        self._home = home
        self._binaries = dict(binaries or {"git": True})
        self._min_free_gb = min_free_gb

    def run(self) -> list[CheckResult]:
        return [
            self._check_database(),
            self._check_disk(),
            self._check_home(),
            *[self._check_binary(name, required) for name, required in self._binaries.items()],
        ]

    def _check_database(self) -> CheckResult:
        try:
            with self._database.session() as session:
                session.execute(sa.text("SELECT 1"))
        except Exception as exc:  # noqa: BLE001 - health checks report any failure
            return CheckResult("database", False, f"{self._database.url}: {exc}")
        return CheckResult("database", True, self._database.url)

    def _check_disk(self) -> CheckResult:
        anchor = self._home if self._home.exists() else Path.home()
        usage = psutil.disk_usage(anchor)
        free_gb = usage.free / 1024**3
        ok = free_gb >= self._min_free_gb
        return CheckResult(
            "disk", ok, f"{anchor}: свободно {free_gb:.1f} ГБ (минимум {self._min_free_gb})"
        )

    def _check_home(self) -> CheckResult:
        anchor = self._home
        while not anchor.exists() and anchor != anchor.parent:
            anchor = anchor.parent
        ok = os.access(anchor, os.W_OK)
        return CheckResult("runtime", ok, f"{self._home} (проверено: {anchor})")

    @staticmethod
    def _check_binary(name: str, required: bool) -> CheckResult:
        path = shutil.which(name)
        return CheckResult(
            f"binary:{name}", path is not None, path or "не найден", required=required
        )
