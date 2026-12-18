"""Command line interface: doctor, config, db."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

import sqlalchemy as sa
import yaml
from alembic import command
from alembic.config import Config as AlembicConfig

from easypypilot.config.bootstrap import Bootstrap
from easypypilot.config.service import SettingsService
from easypypilot.config.settings import SettingsError
from easypypilot.infrastructure.i18n.translator import Translator
from easypypilot.infrastructure.observability.health import CheckResult, HealthChecker
from easypypilot.infrastructure.observability.logging import configure_logging
from easypypilot.infrastructure.storage.db import Database
from easypypilot.infrastructure.storage.repositories.settings import SettingsRepository

SCOPES = ("global", "project", "task")


def _package_root() -> Path:
    # .../src/easypypilot/interfaces/cli.py -> repo root
    return Path(__file__).resolve().parents[3]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="easypypilot", description="EasyPyPilot CLI")
    parser.add_argument("--config", type=Path, default=None, help="путь к bootstrap.yaml")
    parser.add_argument("--home", type=Path, default=None, help="runtime-каталог")
    parser.add_argument("--lang", default=None, help="язык интерфейса: ru или en")
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="проверить окружение")
    doctor.add_argument("--json", action="store_true", help="машиночитаемый вывод")

    config = sub.add_parser("config", help="настройки в БД")
    config_sub = config.add_subparsers(dest="config_command", required=True)
    get = config_sub.add_parser("get")
    get.add_argument("key")
    get.add_argument("--project", default=None)
    get.add_argument("--task", default=None)
    set_ = config_sub.add_parser("set")
    set_.add_argument("key")
    set_.add_argument("value")
    set_.add_argument("--scope", choices=SCOPES, default="global")
    set_.add_argument("--scope-id", default=None)
    set_.add_argument("--by", default="cli")
    unset = config_sub.add_parser("unset")
    unset.add_argument("key")
    unset.add_argument("--scope", choices=SCOPES, default="global")
    unset.add_argument("--scope-id", default=None)
    list_ = config_sub.add_parser("list")
    list_.add_argument("--scope", choices=SCOPES, default="global")
    list_.add_argument("--scope-id", default=None)
    history = config_sub.add_parser("history")
    history.add_argument("key")

    db = sub.add_parser("db", help="управление базой данных")
    db_sub = db.add_subparsers(dest="db_command", required=True)
    db_sub.add_parser("init")
    db_sub.add_parser("status")

    project = sub.add_parser("project", help="реестр проектов")
    project_sub = project.add_subparsers(dest="project_command", required=True)
    project_add = project_sub.add_parser("add")
    project_add.add_argument("name")
    project_add.add_argument("path", type=Path)
    project_add.add_argument("--forge", choices=("github", "gitlab", "local"), default="local")
    project_add.add_argument("--remote", default=None)
    project_add.add_argument("--strategy", choices=("gitflow", "trunk"), default="gitflow")
    project_add.add_argument("--default-branch", default="main")
    project_add.add_argument("--develop-branch", default=None)
    project_add.add_argument("--check", action="append", default=[], metavar="NAME=COMMAND")
    project_sub.add_parser("list")

    memory = sub.add_parser("memory", help="память проектов")
    memory_sub = memory.add_subparsers(dest="memory_command", required=True)
    memory_show = memory_sub.add_parser("show")
    memory_show.add_argument("project")
    memory_show.add_argument(
        "--kind",
        choices=("architecture", "conventions", "decisions", "known_issues"),
        default=None,
    )
    memory_pending = memory_sub.add_parser("pending")
    memory_pending.add_argument("project")
    memory_approve = memory_sub.add_parser("approve")
    memory_approve.add_argument("project")
    memory_approve.add_argument("proposal_id")
    memory_reject = memory_sub.add_parser("reject")
    memory_reject.add_argument("project")
    memory_reject.add_argument("proposal_id")

    agents = sub.add_parser("agents", help="реестр агентов и моделей")
    agents_sub = agents.add_subparsers(dest="agents_command", required=True)
    agents_sub.add_parser("list")
    agents_discover = agents_sub.add_parser("discover")
    agents_discover.add_argument("--agent", default="opencode")
    agents_discover.add_argument("--executable", default=None)
    agents_discover.add_argument("--default-model", default=None)
    agents_enable = agents_sub.add_parser("enable")
    agents_enable.add_argument("name")
    agents_disable = agents_sub.add_parser("disable")
    agents_disable.add_argument("name")

    stats = sub.add_parser("stats", help="статистика модель × тип задачи")
    stats.add_argument("--json", action="store_true")

    serve = sub.add_parser("serve", help="локальная панель, метрики и health")
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=int, default=None)

    worker = sub.add_parser("worker", help="запустить фоновый обработчик")
    worker.add_argument("--once", action="store_true", help="один цикл и выход")

    return parser


def _settings_service(database: Database) -> SettingsService:
    return SettingsService(SettingsRepository(database.session_factory))


def _migrations_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "infrastructure" / "storage" / "migrations"


def _run_migrations(bootstrap: Bootstrap) -> None:
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(_migrations_dir()))
    cfg.set_main_option("sqlalchemy.url", bootstrap.database_url)
    command.upgrade(cfg, "head")


def _doctor(bootstrap: Bootstrap, translator: Translator, as_json: bool) -> int:
    database = Database(bootstrap.database_url)
    binaries = {"git": True, "codex": True, "opencode": True, "qwen": False}
    checker = HealthChecker(database, bootstrap.home, binaries=binaries)
    try:
        results = checker.run()
    finally:
        database.dispose()

    if as_json:
        print(json.dumps([asdict(item) for item in results], ensure_ascii=False, indent=2))
    else:
        print(translator.t("cli.doctor.title"))
        for item in results:
            mark = translator.t("cli.doctor.check_ok" if item.ok else "cli.doctor.check_fail")
            print(f"[{mark}] {_check_label(translator, item)}: {item.detail}")

    passed = sum(1 for item in results if item.ok)
    failed = len(results) - passed
    if not as_json:
        print(translator.n("cli.doctor.checks_passed", "cli.doctor.checks_passed.plural", passed))
        print(translator.t("cli.doctor.checks_failed", n=failed))
    required_ok = all(item.ok for item in results if item.required)
    return 0 if required_ok else 1


def _check_label(translator: Translator, result: CheckResult) -> str:
    if result.name.startswith("binary:"):
        return translator.t("check.binary", name=result.name.split(":", 1)[1])
    return translator.t(f"check.{result.name}")


def _render_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    if value is None or isinstance(value, bool | int | float):
        return json.dumps(value, ensure_ascii=False)
    return yaml.safe_dump(value, allow_unicode=True, sort_keys=False).strip()


def _config_command(
    args: argparse.Namespace, service: SettingsService, translator: Translator
) -> int:
    match args.config_command:
        case "get":
            value = service.get(args.key, project=args.project, task=args.task)
            print(_render_value(value))
        case "set":
            value = yaml.safe_load(args.value)
            previous = service.set(
                args.key, value, scope=args.scope, scope_id=args.scope_id, updated_by=args.by
            )
            old = "-" if previous is None else str(previous)
            print(
                translator.t(
                    "cli.config.saved", key=args.key, value=_render_value(value), old=old
                )
            )
        case "unset":
            removed = service.unset(args.key, scope=args.scope, scope_id=args.scope_id)
            if removed:
                print(translator.t("cli.config.removed", key=args.key))
            else:
                print(translator.t("cli.config.not_found", key=args.key))
        case "list":
            values = service.list_settings(scope=args.scope, scope_id=args.scope_id)
            if values:
                print(yaml.safe_dump(values, allow_unicode=True, sort_keys=True).strip())
            else:
                print(translator.t("cli.config.empty"))
        case "history":
            entries = service.history(args.key)
            if not entries:
                print(translator.t("cli.config.history_empty", key=args.key))
            else:
                for entry in entries:
                    print(
                        f"{entry['at']}: {entry['old']!r} -> {entry['new']!r} ({entry['by']})"
                    )
    return 0


def _db_command(args: argparse.Namespace, bootstrap: Bootstrap, translator: Translator) -> int:
    bootstrap.ensure_dirs()
    if args.db_command == "init":
        _run_migrations(bootstrap)
        print(translator.t("cli.db.initialized", path=bootstrap.database_path))
        return 0

    database = Database(bootstrap.database_url)
    try:
        exists = bootstrap.database_path.exists()
        tables = sa.inspect(database.engine).get_table_names() if exists else []
        settings_count = 0
        if "settings" in tables:
            with database.session() as session:
                settings_count = session.scalar(sa.text("SELECT COUNT(*) FROM settings")) or 0
    finally:
        database.dispose()
    print(translator.t("cli.db.path", path=bootstrap.database_path))
    print(translator.t("cli.db.exists", exists=str(exists).lower()))
    print(translator.t("cli.db.tables", count=len(tables)))
    print(translator.t("cli.db.settings", count=settings_count))
    return 0


def _project_command(
    args: argparse.Namespace, database: Database, translator: Translator
) -> int:
    from easypypilot.infrastructure.storage.repositories.projects import (
        Project,
        ProjectRepository,
    )

    repository = ProjectRepository(database.session_factory)
    if args.project_command == "add":
        checks: dict[str, str] = {}
        for item in args.check:
            name, separator, command = item.partition("=")
            if not separator or not name or not command:
                raise ValueError("--check ожидает формат NAME=COMMAND")
            checks[name] = command
        repository.upsert(
            Project(
                name=args.name,
                path=args.path,
                forge=args.forge,
                remote_url=args.remote,
                default_branch=args.default_branch,
                develop_branch=args.develop_branch,
                strategy=args.strategy,
                checks=checks,
            )
        )
        print(translator.t("cli.project.saved", name=args.name))
        return 0

    projects = repository.list()
    if not projects:
        print(translator.t("cli.project.empty"))
        return 0
    for project in projects:
        print(
            translator.t(
                "cli.project.line",
                name=project.name,
                path=project.path,
                forge=project.forge,
                strategy=project.strategy,
            )
        )
    return 0


def _memory_command(
    args: argparse.Namespace, bootstrap: Bootstrap, translator: Translator
) -> int:
    from easypypilot.infrastructure.storage.memory import MEMORY_KINDS, MemoryStore

    store = MemoryStore(bootstrap.home / "memory")
    match args.memory_command:
        case "show":
            kinds = [args.kind] if args.kind else list(MEMORY_KINDS)
            printed = False
            for kind in kinds:
                content = store.read(args.project, kind)
                if content.strip():
                    print(f"## {kind}\n{content.strip()}\n")
                    printed = True
            if not printed:
                print(translator.t("cli.memory.empty"))
        case "pending":
            proposals = store.list_pending(args.project)
            if not proposals:
                print(translator.t("cli.memory.pending_empty"))
                return 0
            for proposal in proposals:
                print(
                    translator.t(
                        "cli.memory.proposal_line",
                        kind=proposal.kind,
                        id=proposal.id,
                        source=proposal.source or "manual",
                        preview=proposal.content.replace("\n", " ")[:100],
                    )
                )
        case "approve":
            try:
                path = store.approve(args.project, args.proposal_id)
            except KeyError:
                print(translator.t("cli.memory.not_found", id=args.proposal_id))
                return 1
            print(translator.t("cli.memory.approved", id=args.proposal_id, path=path))
        case "reject":
            if not store.reject(args.project, args.proposal_id):
                print(translator.t("cli.memory.not_found", id=args.proposal_id))
                return 1
            print(translator.t("cli.memory.rejected", id=args.proposal_id))
    return 0


def _stats_command(
    args: argparse.Namespace, bootstrap: Bootstrap, translator: Translator
) -> int:
    from dataclasses import asdict

    from easypypilot.infrastructure.storage.repositories.runs import StatsRepository

    if not bootstrap.database_path.exists():
        print(translator.t("cli.stats.empty"))
        return 0
    database = Database(bootstrap.database_url)
    try:
        stats = StatsRepository(database.session_factory).model_task_stats()
    finally:
        database.dispose()

    if args.json:
        print(
            json.dumps(
                [{**asdict(item), "success_rate": item.success_rate} for item in stats],
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if not stats:
        print(translator.t("cli.stats.empty"))
        return 0
    print(translator.t("cli.stats.header"))
    for item in stats:
        print(
            f"{item.task_type} | {item.agent} | {item.model} | {item.runs} | "
            f"{item.successes} | {item.tokens_in}/{item.tokens_out} | {item.cost_usd:.2f}"
        )
    return 0


def _agents_command(
    args: argparse.Namespace, database: Database, translator: Translator
) -> int:
    import shutil
    from dataclasses import replace

    from easypypilot.domain.agent import AgentInfo
    from easypypilot.infrastructure.llm.registry import ModelDiscoveryError, ModelRegistry
    from easypypilot.infrastructure.storage.repositories.agents import AgentRepository

    registry = ModelRegistry(AgentRepository(database.session_factory))
    match args.agents_command:
        case "list":
            agents = registry.all()
            if not agents:
                print(translator.t("cli.agents.empty"))
                return 0
            for agent in agents:
                print(
                    translator.t(
                        "cli.agents.line",
                        name=agent.name,
                        kind=agent.kind,
                        cost=agent.cost_mode,
                        enabled=translator.t(
                            "common.yes" if agent.enabled else "common.no"
                        ),
                        models=len(agent.models),
                        default=agent.default_model or "-",
                    )
                )
        case "discover":
            existing = registry.get(args.agent)
            executable = (
                args.executable
                or (existing.executable if existing else None)
                or shutil.which(args.agent)
                or args.agent
            )
            if existing is None:
                registry.register(
                    AgentInfo(
                        name=args.agent,
                        kind=args.agent,
                        executable=executable,
                        cost_mode="free",
                    )
                )
            elif args.executable:
                registry.register(replace(existing, executable=executable))
            try:
                updated = registry.discover(args.agent)
            except ModelDiscoveryError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
            if args.default_model:
                updated = replace(updated, default_model=args.default_model)
                registry.register(updated)
            print(
                translator.t(
                    "cli.agents.discovered", name=updated.name, count=len(updated.models)
                )
            )
        case "enable" | "disable":
            target = registry.get(args.name)
            if target is None:
                print(translator.t("cli.agents.not_found", name=args.name))
                return 1
            enabled = args.agents_command == "enable"
            registry.register(replace(target, enabled=enabled))
            print(
                translator.t(
                    "cli.agents.updated",
                    name=target.name,
                    enabled=translator.t("common.yes" if enabled else "common.no"),
                )
            )
    return 0


def _serve_command(args: argparse.Namespace, bootstrap: Bootstrap) -> int:
    import uvicorn

    from easypypilot.interfaces.http.server import build_app

    uvicorn.run(
        build_app(bootstrap),
        host=args.host or bootstrap.http_host,
        port=args.port or bootstrap.http_port,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    bootstrap = Bootstrap.load(args.config)
    if args.home is not None:
        bootstrap = bootstrap.model_copy(update={"home": args.home, "db_path": None})
    translator = Translator(args.lang or bootstrap.lang, locales_dir=bootstrap.locales_dir)
    configure_logging(bootstrap.log_level, json_output=False)

    if args.command == "doctor":
        return _doctor(bootstrap, translator, args.json)

    if args.command == "db":
        return _db_command(args, bootstrap, translator)

    if args.command == "memory":
        return _memory_command(args, bootstrap, translator)

    if args.command == "stats":
        return _stats_command(args, bootstrap, translator)

    if args.command == "serve":
        return _serve_command(args, bootstrap)

    if args.command == "worker":
        from easypypilot.interfaces.worker import run_worker

        run_worker(bootstrap, once=args.once)
        return 0

    database = Database(bootstrap.database_url)
    try:
        if args.command == "project":
            return _project_command(args, database, translator)
        if args.command == "agents":
            return _agents_command(args, database, translator)
        service = _settings_service(database)
        return _config_command(args, service, translator)
    except (SettingsError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        database.dispose()
