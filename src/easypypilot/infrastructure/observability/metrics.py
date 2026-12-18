"""Prometheus metrics for EasyPyPilot.

A dedicated registry keeps tests deterministic and avoids duplicate
collectors when modules are re-imported.
"""

from __future__ import annotations

from collections.abc import Mapping

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

REGISTRY = CollectorRegistry(auto_describe=True)

TASKS_TOTAL = Gauge(
    "easypypilot_tasks_total", "Задачи в системе по состояниям", ["state"], registry=REGISTRY
)
AGENT_RUNS_TOTAL = Counter(
    "easypypilot_agent_runs_total",
    "Запуски агентов",
    ["agent", "model", "outcome"],
    registry=REGISTRY,
)
AGENT_RUN_SECONDS = Histogram(
    "easypypilot_agent_run_seconds",
    "Длительность запуска агента",
    ["agent", "model"],
    registry=REGISTRY,
    buckets=(30, 60, 120, 300, 600, 1200, 2400, 4800),
)
QUESTIONS_TOTAL = Counter(
    "easypypilot_questions_total", "Вопросы агентов", ["status"], registry=REGISTRY
)
OUTBOX_PENDING = Gauge(
    "easypypilot_outbox_pending", "Неотправленные сообщения в outbox", registry=REGISTRY
)
QUEUE_DEPTH = Gauge(
    "easypypilot_queue_depth", "Задачи, ожидающие свободного исполнителя", registry=REGISTRY
)
WORKER_SLOTS_BUSY = Gauge(
    "easypypilot_worker_slots_busy", "Занятые слоты исполнителей", registry=REGISTRY
)
BUDGET_SPENT_USD = Gauge(
    "easypypilot_budget_spent_usd",
    "Расход за месяц на платные API",
    ["provider"],
    registry=REGISTRY,
)
BUDGET_REMAINING_USD = Gauge(
    "easypypilot_budget_remaining_usd", "Остаток бюджета", registry=REGISTRY
)
FIX_ATTEMPTS = Histogram(
    "easypypilot_fix_attempts",
    "Попытки исправлений на задачу",
    buckets=(0, 1, 2, 3, 4, 5),
    registry=REGISTRY,
)
REVIEW_FINDINGS_TOTAL = Counter(
    "easypypilot_review_findings_total",
    "Замечания ревью",
    ["severity"],
    registry=REGISTRY,
)


def observe_fix_attempts(attempts: int) -> None:
    FIX_ATTEMPTS.observe(attempts)


def observe_review_findings(severities: list[str]) -> None:
    for severity in severities:
        REVIEW_FINDINGS_TOTAL.labels(severity=severity).inc()


def observe_task_states(counts: Mapping[str, int]) -> None:
    """Update the task gauge from a state -> count mapping."""
    for state, count in counts.items():
        TASKS_TOTAL.labels(state=state).set(count)


def render_metrics() -> bytes:
    return generate_latest(REGISTRY)
