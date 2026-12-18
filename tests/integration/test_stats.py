from __future__ import annotations

from easypypilot.domain.task import Task
from easypypilot.infrastructure.storage.repositories.runs import (
    AgentRunRepository,
    StatsRepository,
    StepRunRepository,
)
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository


def test_model_task_stats(database) -> None:
    TaskRepository(database.session_factory).save(
        Task(id="t1", key="EPP-1", title="T", task_type="feature")
    )
    steps = StepRunRepository(database.session_factory)
    first = steps.start(
        task_id="t1", run_id="r1", step="implement", agent="codex", model="gpt-x"
    )
    steps.finish(first, status="ok", tokens_in=10, tokens_out=5)
    second = steps.start(
        task_id="t1", run_id="r2", step="implement", agent="opencode", model="free"
    )
    steps.finish(
        second, status="failed", tokens_in=3, tokens_out=1, cost_usd=0.2, error="boom"
    )

    runs = AgentRunRepository(database.session_factory)
    runs.record(
        task_id="t1",
        step_run_id=first,
        agent="codex",
        model="gpt-x",
        session_id=None,
        exit_code=0,
    )

    stats = StatsRepository(database.session_factory).model_task_stats()
    by_agent = {item.agent: item for item in stats}
    assert by_agent["codex"].runs == 1
    assert by_agent["codex"].successes == 1
    assert by_agent["codex"].success_rate == 1.0
    assert by_agent["codex"].task_type == "feature"
    assert by_agent["opencode"].runs == 1
    assert by_agent["opencode"].successes == 0
    assert by_agent["opencode"].cost_usd == 0.2
    assert by_agent["opencode"].tokens_in == 3
