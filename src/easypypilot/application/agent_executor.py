"""Execute an agent request with a fallback chain and usage accounting."""

from __future__ import annotations

import re
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import uuid4

from easypypilot.application.ports import (
    AgentRequest,
    AgentResult,
    AgentRunMeter,
    CodingAgent,
    StepRunMeter,
    UsageMeter,
)
from easypypilot.infrastructure.llm.router import ModelRouter

LIMIT_PATTERN = re.compile(
    r"rate limit|quota|usage limit|limit reached|too many requests|"
    r"insufficient|exhausted|\b429\b",
    re.IGNORECASE,
)


def is_limit_error(result: AgentResult) -> bool:
    """True when the failure looks like a provider limit, not a task error."""
    return not result.ok and bool(LIMIT_PATTERN.search(result.summary))


@dataclass
class ExecutionOutcome:
    result: AgentResult
    agent: str
    model: str | None
    tried: list[str]


class AgentExecutor:
    def __init__(
        self,
        router: ModelRouter,
        agents: Mapping[str, CodingAgent],
        usage: UsageMeter | None = None,
        step_runs: StepRunMeter | None = None,
        agent_runs: AgentRunMeter | None = None,
        max_concurrent: Mapping[str, int] | None = None,
    ) -> None:
        self._router = router
        self._agents = dict(agents)
        self._usage = usage
        self._step_runs = step_runs
        self._agent_runs = agent_runs
        self._semaphores: dict[str, threading.Semaphore] = {
            name: threading.Semaphore(limit)
            for name, limit in (max_concurrent or {}).items()
            if name in self._agents
        }

    def execute(
        self,
        request: AgentRequest,
        *,
        capability: str = "implement",
        task_id: str | None = None,
        session_id: str | None = None,
        exclude: frozenset[str] | set[str] = frozenset(),
    ) -> ExecutionOutcome:
        decision = self._router.route(capability, exclude=exclude)
        tried: list[str] = []
        last: AgentResult | None = None
        last_agent = "none"
        last_model: str | None = None

        for name in decision.chain:
            agent = self._agents.get(name)
            if agent is None:
                continue
            tried.append(name)
            model = decision.models.get(name) or request.model
            adjusted = AgentRequest(
                prompt=request.prompt,
                workspace=request.workspace,
                timeout_seconds=request.timeout_seconds,
                model=model,
                env=request.env,
            )
            step_run_id: str | None = None
            if self._step_runs is not None and task_id is not None:
                step_run_id = self._step_runs.start(
                    task_id=task_id,
                    run_id=uuid4().hex[:8],
                    step=capability,
                    agent=name,
                    model=model,
                )
            semaphore = self._semaphores.get(name)
            resume = getattr(agent, "resume", None)
            if session_id and callable(resume):
                with semaphore or threading.Semaphore(1):
                    result = resume(adjusted, session_id)
            else:
                with semaphore or threading.Semaphore(1):
                    result = agent.run(adjusted)

            if self._usage is not None:
                self._usage.record(
                    task_id=task_id,
                    provider=name,
                    model=model or "default",
                    tokens_in=result.tokens_in,
                    tokens_out=result.tokens_out,
                    cost_usd=result.cost_usd,
                )
            if step_run_id is not None and self._step_runs is not None:
                self._step_runs.finish(
                    step_run_id,
                    status="ok" if result.ok else "failed",
                    tokens_in=result.tokens_in,
                    tokens_out=result.tokens_out,
                    cost_usd=result.cost_usd,
                    error=None if result.ok else result.summary[:2000],
                )
            if self._agent_runs is not None and task_id is not None:
                self._agent_runs.record(
                    task_id=task_id,
                    step_run_id=step_run_id,
                    agent=name,
                    model=model or "default",
                    session_id=result.session_id,
                    exit_code=result.exit_code,
                )

            last, last_agent, last_model = result, name, model
            if result.ok or not is_limit_error(result):
                return ExecutionOutcome(result, name, model, tried)

        if last is None:
            last = AgentResult(ok=False, exit_code=-3, summary="Нет доступных агентов")
        return ExecutionOutcome(last, last_agent, last_model, tried)
