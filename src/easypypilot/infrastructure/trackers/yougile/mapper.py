"""Mapping between YouGile payloads, the task template and our domain.

The exact YouGile JSON field names are verified when a real token is
connected; the mapper is deliberately defensive about them.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from easypypilot.application.ports import IncomingTask

_SECTION_ALIASES = {
    "контекст": "context",
    "context": "context",
    "требования": "requirements",
    "requirements": "requirements",
    "критерии приёмки": "acceptance",
    "критерии приемки": "acceptance",
    "acceptance criteria": "acceptance",
    "acceptance": "acceptance",
    "проект": "projects",
    "проекты": "projects",
    "project": "projects",
    "projects": "projects",
    "дополнительно": "options",
    "additional": "options",
    "options": "options",
}


@dataclass(frozen=True)
class ParsedTask:
    context: str = ""
    requirements: str = ""
    acceptance: list[str] = field(default_factory=list)
    projects: list[str] = field(default_factory=list)
    options: dict[str, str] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.problems


def split_sections(markdown: str) -> dict[str, str]:
    """Split markdown by ``## Heading`` into normalized sections."""
    sections: dict[str, str] = {}
    current: str | None = None
    lines: list[str] = []

    def flush() -> None:
        if current is not None:
            sections[current] = "\n".join(lines).strip()

    for raw_line in markdown.splitlines():
        if raw_line.startswith("## "):
            flush()
            heading = raw_line[3:].strip().lower()
            current = _SECTION_ALIASES.get(heading, heading)
            lines = []
        elif current is not None:
            lines.append(raw_line)
    flush()
    return sections


def _parse_acceptance(section: str) -> list[str]:
    items: list[str] = []
    for line in section.splitlines():
        match = re.match(r"^\s*[-*]\s*(\[[ xX]\]\s*)?(.+)$", line)
        if match:
            items.append(match.group(2).strip())
    return items


def _parse_options(section: str) -> dict[str, str]:
    options: dict[str, str] = {}
    for line in section.splitlines():
        match = re.match(r"^\s*[-*]\s*([^:]+):\s*(.+)$", line)
        if match:
            options[match.group(1).strip().lower()] = match.group(2).strip()
    return options


def parse_task_template(markdown: str) -> ParsedTask:
    """Parse the YouGile task template (docs/spec.md §9.1)."""
    sections = split_sections(markdown)

    requirements = sections.get("requirements", "").strip()
    acceptance = _parse_acceptance(sections.get("acceptance", ""))
    projects = [
        item.strip()
        for item in re.split(r"[,\n]", sections.get("projects", ""))
        if item.strip()
    ]

    problems: list[str] = []
    if not requirements:
        problems.append("Не заполнен раздел «Требования».")
    if not acceptance:
        problems.append("Не заполнен раздел «Критерии приёмки».")

    return ParsedTask(
        context=sections.get("context", "").strip(),
        requirements=requirements,
        acceptance=acceptance,
        projects=projects,
        options=_parse_options(sections.get("options", "")),
        problems=problems,
    )


def yougile_task_to_incoming(payload: Mapping[str, Any]) -> IncomingTask:
    """Normalize a YouGile task payload into :class:`IncomingTask`."""
    task_id = payload.get("id") or payload.get("taskId") or payload.get("task_id")
    if task_id is None:
        raise ValueError("В ответе YouGile нет id задачи")
    title = str(payload.get("title") or payload.get("name") or "")
    description = str(
        payload.get("description")
        or payload.get("descriptionMd")
        or payload.get("description_md")
        or ""
    )
    return IncomingTask(
        external_id=str(task_id),
        title=title,
        description_md=description,
        display_id=str(
            payload.get("idTaskProject") or payload.get("idTaskCommon") or ""
        )
        or None,
    )


def render_task_artifact(incoming: IncomingTask, parsed: ParsedTask) -> str:
    """Markdown snapshot stored in ``artifacts/<task>/task.md``."""
    lines = [
        f"# {incoming.title}",
        "",
        f"YouGile id: {incoming.external_id}",
        "",
        "## Контекст",
        parsed.context or "—",
        "",
        "## Требования",
        parsed.requirements or "—",
        "",
        "## Критерии приёмки",
        *[f"- [ ] {item}" for item in parsed.acceptance],
        "",
        "## Проекты",
        ", ".join(parsed.projects) or "auto",
        "",
        "## Дополнительно",
        *[f"- {key}: {value}" for key, value in parsed.options.items()],
        "",
        "## Исходное описание",
        incoming.description_md,
    ]
    return "\n".join(lines)
