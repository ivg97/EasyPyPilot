"""Known runtime settings, their defaults and validation rules.

Values live in the ``settings`` table; defaults here are only the fallback
and the schema. Keys use dot notation, e.g. ``budget.monthly_limit_usd``.
"""

from __future__ import annotations

from typing import Any

JsonValue = Any

DEFAULTS: dict[str, JsonValue] = {
    # execution
    "server.max_parallel_tasks": 2,
    "server.workdir": None,
    # autonomy
    "autonomy.mode": "balanced",
    "autonomy.max_fix_attempts": 3,
    "autonomy.max_task_minutes": 120,
    # budget (paid APIs only)
    "budget.mode": "global",
    "budget.monthly_limit_usd": 100.0,
    "budget.per_task_default_usd": 3.0,
    "budget.per_provider": {},
    # permissions
    "permissions.create_branch": True,
    "permissions.push_branch": True,
    "permissions.create_merge_request": True,
    "permissions.merge": False,
    "permissions.deploy": False,
    "permissions.access_production": False,
    "permissions.apply_patch": False,
    # UI
    "ui.language": "ru",
    "ui.timezone": "Europe/Moscow",
    # integrations
    "yougile.base_url": "https://ru.yougile.com/api-v2",
    "yougile.board_id": None,
    "yougile.columns.todo": None,
    "yougile.columns.in_progress": None,
    "yougile.columns.waiting": None,
    "yougile.columns.review": None,
    "yougile.columns.rework": None,
    "yougile.columns.done": None,
    "yougile.columns.error": None,
    "yougile.polling_interval_seconds": 30,
    "telegram.chat_id": None,
    # agents
    "agent.timeout_seconds": 3600,
    "agent.codex.executable": "codex",
    "agent.codex.model": None,
    "agent.codex.extra_args": [],
    "agent.opencode.executable": "opencode",
    "agent.qwen.executable": "qwen",
    "agent.reviewer.model": None,
    # observability
    "observability.log_level": "info",
    "observability.metrics_enabled": True,
    "observability.metrics_port": 9101,
    # alerts
    "alert.budget_warn_percent": 80,
    "alert.budget_critical_percent": 100,
    "alert.failure_series_limit": 3,
    "alert.outbox_stuck_minutes": 15,
    # routing
    "routing.policy": {
        "implement": ["codex", "opencode", "qwen"],
        "fix": ["codex", "opencode"],
        "review": ["opencode", "codex"],
        "classify": ["opencode", "qwen", "codex"],
    },
    "routing.fallback": ["codex", "opencode", "qwen"],
    # sandbox for project check commands
    "sandbox.enabled": False,
    "sandbox.image": "python:3.12-slim",
    "sandbox.network": "bridge",
    "sandbox.memory": "4g",
    "sandbox.cpus": "2",
    # max concurrent runs per agent (threading semaphore)
    "agent.max_concurrent": {},
    # retention
    "retention.workspaces_max_age_days": 7,
    "retention.artifacts_max_age_days": 30,
    "retention.log_max_size_mb": 50,
    "retention.log_keep": 10,
}

ENUMS: dict[str, frozenset[str]] = {
    "autonomy.mode": frozenset({"cautious", "balanced", "autonomous"}),
    "budget.mode": frozenset({"global", "per_provider", "hybrid"}),
    "ui.language": frozenset({"ru", "en"}),
    "observability.log_level": frozenset({"debug", "info", "warning", "error"}),
}


class SettingsError(ValueError):
    """Invalid setting key or value."""


def validate_setting(key: str, value: JsonValue) -> None:
    """Validate a setting against the schema in :data:`DEFAULTS`."""
    if key not in DEFAULTS:
        # Alert state keys (alert.*.sent_at etc.) are free-form state.
        if not key.startswith("alert."):
            raise SettingsError(f"Неизвестная настройка: {key}")
        return

    allowed = ENUMS.get(key)
    if allowed is not None and value not in allowed:
        raise SettingsError(
            f"{key}: допустимые значения {sorted(allowed)}, получено {value!r}"
        )

    default = DEFAULTS[key]
    if default is None:
        return  # free-form value (e.g. server.workdir)

    ok: bool
    if isinstance(default, bool):
        ok = isinstance(value, bool)
    elif isinstance(default, int):
        ok = isinstance(value, int) and not isinstance(value, bool)
    elif isinstance(default, float):
        ok = isinstance(value, int | float) and not isinstance(value, bool)
    elif isinstance(default, str):
        ok = isinstance(value, str)
    elif isinstance(default, dict):
        ok = isinstance(value, dict)
    else:  # pragma: no cover - schema grows together with this function
        ok = True

    if not ok:
        raise SettingsError(
            f"{key}: неверный тип значения {type(value).__name__} ({value!r})"
        )
