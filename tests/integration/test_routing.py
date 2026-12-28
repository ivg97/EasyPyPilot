from __future__ import annotations

from pathlib import Path

import pytest

from easypypilot.application.agent_executor import AgentExecutor, is_limit_error
from easypypilot.application.budget import BudgetService
from easypypilot.application.ports import AgentRequest, AgentResult
from easypypilot.config.service import SettingsService
from easypypilot.domain.agent import AgentInfo
from easypypilot.infrastructure.llm.registry import ModelRegistry, discover_opencode_models
from easypypilot.infrastructure.llm.router import ModelRouter
from easypypilot.infrastructure.storage.repositories.agents import AgentRepository
from easypypilot.infrastructure.storage.repositories.runs import (
    AgentRunRepository,
    StatsRepository,
    StepRunRepository,
)
from easypypilot.infrastructure.storage.repositories.settings import SettingsRepository
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository
from easypypilot.infrastructure.storage.repositories.usage import UsageRepository


def make_settings(database) -> SettingsService:
    return SettingsService(SettingsRepository(database.session_factory))


def test_discover_opencode_models() -> None:
    output = "opencode/big-pickle\nopenai/gpt-5\n# comment\n"
    assert discover_opencode_models(runner=lambda command: output) == [
        "openai/gpt-5",
        "opencode/big-pickle",
    ]


def test_registry_roundtrip(database) -> None:
    registry = ModelRegistry(AgentRepository(database.session_factory))
    info = registry.register_discovered(
        name="opencode", kind="opencode", executable="opencode", models=["opencode/x"]
    )
    assert info.models == ["opencode/x"]
    loaded = registry.get("opencode")
    assert loaded is not None
    assert loaded.models == ["opencode/x"]
    assert [agent.name for agent in registry.available()] == ["opencode"]


def test_router_uses_policy_and_filters_disabled(database) -> None:
    settings = make_settings(database)
    repo = AgentRepository(database.session_factory)
    repo.upsert(AgentInfo(name="codex", kind="codex", executable="codex"))
    repo.upsert(
        AgentInfo(name="opencode", kind="opencode", executable="opencode", enabled=False)
    )
    router = ModelRouter(settings, ModelRegistry(repo))

    assert router.route("implement").chain == ("codex",)


def test_router_custom_policy_and_exclude(database) -> None:
    settings = make_settings(database)
    settings.set("routing.policy", {"implement": ["opencode", "codex"]})
    repo = AgentRepository(database.session_factory)
    repo.upsert(AgentInfo(name="codex", kind="codex", executable="codex"))
    repo.upsert(AgentInfo(name="opencode", kind="opencode", executable="opencode"))
    router = ModelRouter(settings, ModelRegistry(repo))

    assert router.route("implement").chain == ("opencode", "codex")
    assert router.route("implement", exclude={"opencode"}).chain == ("codex",)


class StubAgent:
    name = "stub"

    def __init__(self, result: AgentResult) -> None:
        self._result = result
        self.calls = 0

    def run(self, request: AgentRequest) -> AgentResult:
        self.calls += 1
        return self._result


def _router(database, policy: dict[str, list[str]]) -> ModelRouter:
    settings = make_settings(database)
    settings.set("routing.policy", policy)
    repo = AgentRepository(database.session_factory)
    for name in ("codex", "opencode"):
        repo.upsert(AgentInfo(name=name, kind=name, executable=name))
    return ModelRouter(settings, ModelRegistry(repo))


def test_is_limit_error() -> None:
    assert is_limit_error(AgentResult(ok=False, exit_code=1, summary="429 Too Many Requests"))
    assert is_limit_error(AgentResult(ok=False, exit_code=1, summary="usage limit reached"))
    assert not is_limit_error(AgentResult(ok=False, exit_code=1, summary="tests failed"))
    assert not is_limit_error(AgentResult(ok=True, exit_code=0))


def test_executor_falls_back_on_limit(database) -> None:
    router = _router(database, {"implement": ["codex", "opencode"]})
    usage = UsageRepository(database.session_factory)
    codex = StubAgent(AgentResult(ok=False, exit_code=1, summary="quota exceeded"))
    opencode = StubAgent(AgentResult(ok=True, exit_code=0, tokens_in=5, tokens_out=2))
    executor = AgentExecutor(router, {"codex": codex, "opencode": opencode}, usage)

    outcome = executor.execute(AgentRequest(prompt="x", workspace=Path("/tmp")))

    assert outcome.agent == "opencode"
    assert outcome.tried == ["codex", "opencode"]
    assert outcome.result.ok
    assert codex.calls == 1
    assert opencode.calls == 1
    assert set(usage.month_totals()) == {"codex", "opencode"}


def test_executor_does_not_fall_back_on_task_error(database) -> None:
    router = _router(database, {"implement": ["codex", "opencode"]})
    codex = StubAgent(AgentResult(ok=False, exit_code=1, summary="tests failed"))
    opencode = StubAgent(AgentResult(ok=True, exit_code=0))
    executor = AgentExecutor(router, {"codex": codex, "opencode": opencode})

    outcome = executor.execute(AgentRequest(prompt="x", workspace=Path("/tmp")))

    assert outcome.agent == "codex"
    assert outcome.tried == ["codex"]
    assert not outcome.result.ok
    assert opencode.calls == 0


def test_executor_semaphore_created_for_configured_agents(database) -> None:
    router = _router(database, {"implement": ["codex", "opencode"]})
    executor = AgentExecutor(
        router,
        {
            "codex": StubAgent(AgentResult(ok=True, exit_code=0)),
            "opencode": StubAgent(AgentResult(ok=True, exit_code=0)),
        },
        max_concurrent={"codex": 1, "opencode": 3},
    )

    assert executor._semaphores["codex"]._value == 1
    assert executor._semaphores["opencode"]._value == 3
    assert "qwen" not in executor._semaphores


def test_executor_semaphore_empty_by_default(database) -> None:
    router = _router(database, {"implement": ["codex"]})
    executor = AgentExecutor(
        router,
        {"codex": StubAgent(AgentResult(ok=True, exit_code=0))},
    )
    assert executor._semaphores == {}


def test_executor_records_step_and_agent_runs(database) -> None:
    from easypypilot.domain.task import Task

    TaskRepository(database.session_factory).save(Task(id="t1", key="EPP-1", title="T"))
    router = _router(database, {"implement": ["codex"]})
    executor = AgentExecutor(
        router,
        {"codex": StubAgent(AgentResult(ok=True, exit_code=0, tokens_in=7, tokens_out=2))},
        step_runs=StepRunRepository(database.session_factory),
        agent_runs=AgentRunRepository(database.session_factory),
    )

    outcome = executor.execute(AgentRequest(prompt="x", workspace=Path("/tmp")), task_id="t1")

    assert outcome.agent == "codex"
    stats = StatsRepository(database.session_factory).model_task_stats()
    assert len(stats) == 1
    assert stats[0].agent == "codex"
    assert stats[0].runs == 1
    assert stats[0].tokens_in == 7


def test_executor_with_no_agent_after_exclude(database) -> None:
    router = _router(database, {"implement": ["codex"]})
    executor = AgentExecutor(router, {"codex": StubAgent(AgentResult(ok=True, exit_code=0))})

    outcome = executor.execute(
        AgentRequest(prompt="x", workspace=Path("/tmp")), exclude={"codex"}
    )

    assert not outcome.result.ok
    assert outcome.tried == []
    assert "Нет доступных агентов" in outcome.result.summary


def test_budget_global(database) -> None:
    settings = make_settings(database)
    usage = UsageRepository(database.session_factory)
    budget = BudgetService(settings, usage)

    assert budget.can_start_task()
    usage.record(
        task_id=None, provider="openrouter", model="m", tokens_in=0, tokens_out=0, cost_usd=99.0
    )
    assert budget.can_start_task()
    usage.record(
        task_id=None, provider="openrouter", model="m", tokens_in=0, tokens_out=0, cost_usd=2.0
    )

    snapshot = budget.snapshot()
    assert snapshot.spent_total == pytest.approx(101.0)
    assert snapshot.exhausted
    assert not budget.can_start_task()
    assert snapshot.remaining_total == 0.0


def test_budget_per_provider(database) -> None:
    settings = make_settings(database)
    settings.set("budget.mode", "per_provider")
    settings.set("budget.per_provider", {"openrouter": 10.0, "codex": 5.0})
    usage = UsageRepository(database.session_factory)
    usage.record(
        task_id=None,
        provider="openrouter",
        model="m",
        tokens_in=0,
        tokens_out=0,
        cost_usd=12.0,
    )
    budget = BudgetService(settings, usage)

    snapshot = budget.snapshot()
    assert not snapshot.allows("openrouter")
    assert snapshot.allows("codex")
    assert not snapshot.exhausted
    assert snapshot.remaining_for("openrouter") == 0.0
