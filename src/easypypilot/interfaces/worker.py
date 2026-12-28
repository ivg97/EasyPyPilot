"""Worker: wires real adapters from bootstrap settings and runs the loop."""

from __future__ import annotations

from pathlib import Path

import structlog

from easypypilot.application.agent_executor import AgentExecutor
from easypypilot.application.alerts import AlertService
from easypypilot.application.answers import AnswerIntake, CompositeAnswerIntake
from easypypilot.application.budget import BudgetService
from easypypilot.application.orchestrator import Orchestrator
from easypypilot.application.outbox import OutboxChannel, OutboxDispatcher
from easypypilot.application.pipeline import Pipeline, PipelineDeps
from easypypilot.application.ports import CodingAgent
from easypypilot.application.review import ExecutorReviewer
from easypypilot.config.bootstrap import Bootstrap
from easypypilot.config.service import SettingsService
from easypypilot.infrastructure.agents.codex import CodexAgent
from easypypilot.infrastructure.agents.opencode import OpenCodeAgent
from easypypilot.infrastructure.agents.qwen import QwenAgent
from easypypilot.infrastructure.git.forge.github import GitHubForge
from easypypilot.infrastructure.git.forge.gitlab import GitLabForge
from easypypilot.infrastructure.git.forge.service import ForgeService
from easypypilot.infrastructure.git.workspaces import WorkspaceManager
from easypypilot.infrastructure.llm.registry import ModelRegistry
from easypypilot.infrastructure.llm.router import ModelRouter
from easypypilot.infrastructure.notifications.telegram import TelegramNotifier
from easypypilot.infrastructure.notifications.telegram.inbox import (
    TelegramAnswerPoller,
    TelegramInbox,
)
from easypypilot.infrastructure.observability.logging import configure_logging
from easypypilot.infrastructure.sandbox.docker import DockerConfig, DockerRunner
from easypypilot.infrastructure.storage.artifacts import ArtifactStore
from easypypilot.infrastructure.storage.db import Database
from easypypilot.infrastructure.storage.memory import MemoryStore
from easypypilot.infrastructure.storage.repositories.agents import AgentRepository
from easypypilot.infrastructure.storage.repositories.outbox import OutboxRepository
from easypypilot.infrastructure.storage.repositories.projects import ProjectRepository
from easypypilot.infrastructure.storage.repositories.questions import QuestionRepository
from easypypilot.infrastructure.storage.repositories.runs import (
    AgentRunRepository,
    StepRunRepository,
)
from easypypilot.infrastructure.storage.repositories.settings import SettingsRepository
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository
from easypypilot.infrastructure.storage.repositories.usage import UsageRepository
from easypypilot.infrastructure.trackers.yougile.answers import YouGileAnswerPoller
from easypypilot.infrastructure.trackers.yougile.client import YouGileClient
from easypypilot.infrastructure.trackers.yougile.source import YouGileSource

_log = structlog.get_logger(__name__)

_COLUMN_NAMES = ("todo", "in_progress", "waiting", "review", "rework", "done", "error")


def _secret(value: object) -> str | None:
    return value.get_secret_value() if value is not None else None  # type: ignore[attr-defined]


def build_orchestrator(bootstrap: Bootstrap) -> Orchestrator:
    database = Database(bootstrap.database_url)
    factory = database.session_factory
    settings = SettingsService(SettingsRepository(factory))
    tasks = TaskRepository(factory)
    questions = QuestionRepository(factory)

    yougile_token = _secret(bootstrap.yougile_token)
    if not yougile_token:
        raise RuntimeError("EASYPYPILOT_YOUGILE_TOKEN не задан")
    board_id = settings.get("yougile.board_id")
    if not board_id:
        raise RuntimeError("Настройка yougile.board_id не задана")

    columns = {
        name: str(settings.get(f"yougile.columns.{name}"))
        for name in _COLUMN_NAMES
        if settings.get(f"yougile.columns.{name}")
    }
    yougile = YouGileClient(str(settings.get("yougile.base_url")), yougile_token)
    source = YouGileSource(yougile, columns)

    telegram = TelegramNotifier(
        _secret(bootstrap.telegram_bot_token),
        settings.get("telegram.chat_id"),
    )
    outbox = OutboxRepository(factory)
    dispatcher = OutboxDispatcher(
        outbox,
        {
            "yougile.comment": lambda payload: source.comment(
                payload["task_id"], payload["text"]
            ),
            "yougile.move": lambda payload: source.move(payload["task_id"], payload["column"]),
            "telegram.send": lambda payload: telegram.send(payload["text"]),
        },
    )

    forge = ForgeService(
        github=GitHubForge(_secret(bootstrap.github_token)),
        gitlab=GitLabForge(_secret(bootstrap.gitlab_token)),
    )
    prompts_dir = Path(__file__).resolve().parents[3] / "prompts"
    codex = CodexAgent(
        executable=str(settings.get("agent.codex.executable") or "codex"),
        extra_args=tuple(
            str(item) for item in (settings.get("agent.codex.extra_args") or ())
        ),
    )
    agents: dict[str, CodingAgent] = {
        "codex": codex,
        "opencode": OpenCodeAgent(
            executable=str(settings.get("agent.opencode.executable") or "opencode")
        ),
        "qwen": QwenAgent(executable=str(settings.get("agent.qwen.executable") or "qwen")),
    }
    usage = UsageRepository(factory)
    router = ModelRouter(settings, ModelRegistry(AgentRepository(factory)))
    max_concurrent = settings.get("agent.max_concurrent") or {}
    executor = AgentExecutor(
        router,
        agents,
        usage,
        step_runs=StepRunRepository(factory),
        agent_runs=AgentRunRepository(factory),
        max_concurrent=max_concurrent,
    )
    sandbox = (
        DockerRunner(
            DockerConfig(
                image=str(settings.get("sandbox.image")),
                network=str(settings.get("sandbox.network")),
                memory=str(settings.get("sandbox.memory")),
                cpus=str(settings.get("sandbox.cpus")),
            )
        )
        if settings.get("sandbox.enabled")
        else None
    )
    pipeline = Pipeline(
        PipelineDeps(
            settings=settings,
            tasks=tasks,
            projects=ProjectRepository(factory),
            channel=OutboxChannel(outbox),
            agent=codex,
            workspaces=WorkspaceManager(bootstrap.home / "workspaces"),
            forge=forge,
            artifacts=ArtifactStore(bootstrap.home / "artifacts"),
            prompts_dir=prompts_dir,
            questions=questions,
            reviewer=ExecutorReviewer(
                executor,
                prompts_dir=prompts_dir,
                model=settings.get("agent.reviewer.model"),
            ),
            executor=executor,
            budget=BudgetService(settings, usage),
            memory=MemoryStore(bootstrap.home / "memory"),
            sandbox=sandbox,
            git_tokens={
                forge_name: token_value
                for forge_name, token_value in (
                    ("github", _secret(bootstrap.github_token)),
                    ("gitlab", _secret(bootstrap.gitlab_token)),
                )
                if token_value
            },
        )
    )

    pollers: list[AnswerIntake] = [
        YouGileAnswerPoller(yougile, questions, tasks, pipeline.resume)
    ]
    telegram_token = _secret(bootstrap.telegram_bot_token)
    telegram_chat = settings.get("telegram.chat_id")
    if telegram_token and telegram_chat:
        inbox = TelegramInbox(
            telegram_token,
            str(telegram_chat),
            offset_file=bootstrap.home / "data" / "telegram_offset",
        )
        pollers.append(TelegramAnswerPoller(inbox, pipeline.resume))

    alerts = AlertService(
        settings=settings,
        budget=BudgetService(settings, usage),
        tasks=tasks,
        outbox=outbox,
        notifier=telegram,
    )

    return Orchestrator(
        pipeline=pipeline,
        source=source,
        tasks=tasks,
        channel=OutboxChannel(outbox),
        dispatcher=dispatcher,
        settings=settings,
        home=bootstrap.home,
        answer_intake=CompositeAnswerIntake(*pollers),
        alerts=alerts,
    )


def run_forever(orchestrator: Orchestrator, interval_seconds: int = 30) -> None:
    import signal
    import threading

    stop = threading.Event()

    def request_stop(_signum: int, _frame: object) -> None:
        stop.set()

    previous = {
        sig: signal.signal(sig, request_stop)
        for sig in (signal.SIGTERM, signal.SIGINT)
    }
    orchestrator.startup()
    try:
        while not stop.is_set():
            try:
                orchestrator.run_once()
            except Exception:  # noqa: BLE001 - keep the worker alive
                _log.exception("worker.cycle.failed")
            stop.wait(interval_seconds)
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        orchestrator.shutdown(wait=True)


def run_worker(bootstrap: Bootstrap, *, once: bool = False) -> None:
    configure_logging(
        bootstrap.log_level,
        json_output=True,
        log_file=bootstrap.home / "logs" / "easypypilot.jsonl",
    )
    bootstrap.ensure_dirs()
    orchestrator = build_orchestrator(bootstrap)
    _log.info("worker.started", home=str(bootstrap.home))
    if once:
        orchestrator.startup()
        processed = orchestrator.run_once(wait=True)
        _log.info("worker.once.finished", processed=processed)
        return
    run_forever(orchestrator)
