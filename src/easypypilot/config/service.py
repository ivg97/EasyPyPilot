"""Runtime settings service on top of the database with scope resolution."""

from __future__ import annotations

from typing import Any

from easypypilot.config.settings import DEFAULTS, JsonValue, validate_setting
from easypypilot.infrastructure.storage.repositories.settings import SettingsRepository

GLOBAL = "global"
PROJECT = "project"
TASK = "task"
VALID_SCOPES = frozenset({GLOBAL, PROJECT, TASK})


class SettingsService:
    """Reads and writes settings with task > project > global precedence."""

    def __init__(self, repo: SettingsRepository, defaults: dict[str, JsonValue] | None = None):
        self._repo = repo
        self._defaults = dict(defaults or DEFAULTS)

    def get(
        self,
        key: str,
        *,
        project: str | None = None,
        task: str | None = None,
    ) -> JsonValue:
        """Resolve a setting: task scope, then project, then global, then default."""
        for scope, scope_id in ((TASK, task), (PROJECT, project)):
            if scope_id is not None:
                stored = self._repo.get(key, scope=scope, scope_id=scope_id)
                if stored is not None:
                    return stored.value_json
        stored = self._repo.get(key, scope=GLOBAL, scope_id=None)
        if stored is not None:
            return stored.value_json
        return self._defaults.get(key)

    def set(
        self,
        key: str,
        value: JsonValue,
        *,
        scope: str = GLOBAL,
        scope_id: str | None = None,
        updated_by: str = "cli",
    ) -> JsonValue:
        """Validate and persist a setting; returns the previous value."""
        self._check_scope(scope, scope_id)
        validate_setting(key, value)
        previous = self._repo.upsert(
            key, value, scope=scope, scope_id=scope_id, updated_by=updated_by
        )
        return previous

    def unset(self, key: str, *, scope: str = GLOBAL, scope_id: str | None = None) -> bool:
        self._check_scope(scope, scope_id)
        return self._repo.delete(key, scope=scope, scope_id=scope_id)

    def list_settings(
        self, *, scope: str = GLOBAL, scope_id: str | None = None
    ) -> dict[str, JsonValue]:
        self._check_scope(scope, scope_id)
        return {
            item.key: item.value_json
            for item in self._repo.list_settings(scope=scope, scope_id=scope_id)
        }

    def effective(
        self, *, project: str | None = None, task: str | None = None
    ) -> dict[str, JsonValue]:
        """All known settings with precedence applied."""
        return {key: self.get(key, project=project, task=task) for key in self._defaults}

    def history(self, key: str, *, limit: int = 20) -> list[dict[str, Any]]:
        return self._repo.history(key, limit=limit)

    @staticmethod
    def _check_scope(scope: str, scope_id: str | None) -> None:
        if scope not in VALID_SCOPES:
            raise ValueError(f"Неизвестный scope: {scope}")
        if scope != GLOBAL and not scope_id:
            raise ValueError(f"Для scope={scope} требуется scope_id")
