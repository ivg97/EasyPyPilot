"""Local web dashboard (localized RU/EN)."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape

from easypypilot.application.budget import BudgetService, BudgetSnapshot
from easypypilot.config.service import SettingsService
from easypypilot.domain.task import Task
from easypypilot.infrastructure.i18n.translator import Translator
from easypypilot.infrastructure.storage.memory import MemoryStore
from easypypilot.infrastructure.storage.repositories.runs import ModelTaskStat, StatsRepository
from easypypilot.infrastructure.storage.repositories.tasks import TaskRepository
from easypypilot.infrastructure.storage.repositories.usage import UsageRepository


@dataclass(frozen=True)
class DashboardData:
    task_counts: dict[str, int]
    budget: BudgetSnapshot
    recent: list[Task]
    stats: list[ModelTaskStat]
    pending_memory: int
    language: str


class DashboardService:
    """Collects a read-only snapshot for the dashboard."""

    def __init__(
        self,
        *,
        tasks: TaskRepository,
        settings: SettingsService,
        stats: StatsRepository,
        usage: UsageRepository,
        memory: MemoryStore,
    ) -> None:
        self._tasks = tasks
        self._settings = settings
        self._stats = stats
        self._usage = usage
        self._memory = memory

    def snapshot(self) -> DashboardData:
        pending = sum(
            len(self._memory.list_pending(project)) for project in self._memory.list_projects()
        )
        return DashboardData(
            task_counts=self._tasks.counts_by_state(),
            budget=BudgetService(self._settings, self._usage).snapshot(),
            recent=self._tasks.recent(10),
            stats=self._stats.model_task_stats(),
            pending_memory=pending,
            language=str(self._settings.get("ui.language") or "ru"),
        )


def _table(headers: list[str], rows: list[list[str]]) -> str:
    head = "".join(f"<th>{escape(header)}</th>" for header in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>" for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def render_dashboard(data: DashboardData, translator: Translator) -> str:
    tasks_rows = [[state, str(count)] for state, count in sorted(data.task_counts.items())]
    tasks_html = (
        _table(
            [translator.t("dashboard.state"), translator.t("dashboard.count")],
            tasks_rows,
        )
        if tasks_rows
        else f"<p>{translator.t('dashboard.no_data')}</p>"
    )

    stats_rows = [
        [
            item.task_type,
            item.agent,
            item.model,
            str(item.runs),
            str(item.successes),
            f"{item.cost_usd:.2f}",
        ]
        for item in data.stats
    ]
    stats_html = (
        _table(
            [
                translator.t("dashboard.task_type"),
                translator.t("dashboard.agent"),
                translator.t("dashboard.model"),
                translator.t("dashboard.runs"),
                translator.t("dashboard.success"),
                translator.t("dashboard.cost"),
            ],
            stats_rows,
        )
        if stats_rows
        else f"<p>{translator.t('dashboard.no_data')}</p>"
    )

    recent_rows = [
        [
            task.key,
            task.status.value,
            task.title,
            task.updated_at.strftime("%Y-%m-%d %H:%M"),
        ]
        for task in data.recent
    ]
    recent_html = (
        _table(
            [
                translator.t("dashboard.key"),
                translator.t("dashboard.status"),
                translator.t("dashboard.task"),
                translator.t("dashboard.updated"),
            ],
            recent_rows,
        )
        if recent_rows
        else f"<p>{translator.t('dashboard.no_data')}</p>"
    )

    if data.budget.limit_total is None:
        budget_line = translator.t(
            "dashboard.budget_line_no_limit", spent=f"{data.budget.spent_total:.2f}"
        )
    else:
        budget_line = translator.t(
            "dashboard.budget_line",
            spent=f"{data.budget.spent_total:.2f}",
            limit=f"{data.budget.limit_total:.2f}",
        )

    title = translator.t("dashboard.title")
    return f"""<!doctype html>
<html lang="{escape(translator.language)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>
  :root {{ color-scheme: light dark; }}
  body {{ font-family: system-ui, sans-serif; margin: 0; padding: 24px; line-height: 1.45; }}
  header {{ display: flex; justify-content: space-between; align-items: baseline; gap: 16px; }}
  h1 {{ font-size: 22px; margin: 0 0 16px; }}
  h2 {{ font-size: 17px; margin: 24px 0 8px; }}
  table {{ border-collapse: collapse; width: 100%; max-width: 960px; }}
  th, td {{ border: 1px solid #8884; padding: 4px 8px; text-align: left; font-size: 14px; }}
  th {{ background: #8881; }}
  .muted {{ opacity: .7; }}
  nav a {{ margin-left: 8px; }}
</style>
</head>
<body>
<header>
  <h1>{escape(title)}</h1>
  <nav><span class="muted">{escape(translator.t("dashboard.language"))}:</span>
    <a href="?lang=ru">RU</a><a href="?lang=en">EN</a>
  </nav>
</header>
<main>
  <section>
    <h2>{escape(translator.t("dashboard.tasks"))}</h2>
    {tasks_html}
  </section>
  <section>
    <h2>{escape(translator.t("dashboard.budget"))}</h2>
    <p>{escape(budget_line)}</p>
    <p>{escape(translator.t("dashboard.memory_pending", count=data.pending_memory))}</p>
  </section>
  <section>
    <h2>{escape(translator.t("dashboard.stats"))}</h2>
    {stats_html}
  </section>
  <section>
    <h2>{escape(translator.t("dashboard.recent"))}</h2>
    {recent_html}
  </section>
</main>
</body>
</html>"""
