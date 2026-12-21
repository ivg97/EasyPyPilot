"""Mapping between YouGile payloads, the task template and our domain.

The exact YouGile JSON field names are verified when a real token is
connected; the mapper is deliberately defensive about them.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from html.parser import HTMLParser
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


_HTML_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")


class _MarkdownConverter(HTMLParser):
    """Small HTML -> markdown converter for YouGile descriptions."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._href: str | None = None
        self._in_pre = False

    def _newline(self, count: int) -> None:
        text = "".join(self._parts)
        existing = len(text) - len(text.rstrip("\n"))
        if existing < count:
            self._parts.append("\n" * (count - existing))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag in {"p", "div", "section"}:
            self._newline(2)
        elif tag == "br":
            self._parts.append("\n")
        elif tag == "li":
            self._newline(1)
            self._parts.append("- ")
        elif tag in {"strong", "b"}:
            self._parts.append("**")
        elif tag in {"em", "i"}:
            self._parts.append("_")
        elif tag == "code":
            self._parts.append("`")
        elif tag == "pre":
            self._newline(1)
            self._parts.append("```\n")
            self._in_pre = True
        elif tag == "img":
            self._parts.append("[изображение]")
        elif tag in {"h1", "h2", "h3", "h4"}:
            self._newline(2)
            self._parts.append("#" * int(tag[1]) + " ")
        elif tag in {"ul", "ol"}:
            self._newline(1)
        elif tag == "blockquote":
            self._newline(2)
            self._parts.append("> ")
        elif tag == "a" and attributes.get("href"):
            self._href = attributes["href"]
            self._parts.append("[")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"p", "div", "section", "h1", "h2", "h3", "h4", "blockquote"}:
            self._newline(2)
        elif tag == "li":
            self._newline(1)
        elif tag in {"strong", "b"}:
            self._parts.append("**")
        elif tag in {"em", "i"}:
            self._parts.append("_")
        elif tag == "code":
            self._parts.append("`")
        elif tag == "pre":
            self._parts.append("\n```\n")
            self._in_pre = False
        elif tag in {"ul", "ol"}:
            self._newline(2)
        elif tag == "a" and self._href:
            self._parts.append(f"]({self._href})")
            self._href = None

    def handle_data(self, data: str) -> None:
        self._parts.append(data if self._in_pre else data.replace("\n", " "))

    def markdown(self) -> str:
        text = "".join(self._parts)
        return re.sub(r"\n{3,}", "\n\n", text).strip()


def html_to_markdown(html: str) -> str:
    parser = _MarkdownConverter()
    parser.feed(html)
    parser.close()
    return parser.markdown()


def normalize_description(text: str) -> str:
    """YouGile returns HTML descriptions; convert them to markdown."""
    return html_to_markdown(text) if _HTML_TAG_RE.search(text) else text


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

    # Free-form cards often say "использовать ветку X", "коммиты не делать".
    branch = re.search(r"ветк[ау]\s+([^\s(]+)", section, re.IGNORECASE)
    if branch and "ветка" not in options and "ветка от" not in options:
        options["ветка"] = branch.group(1)
    lowered = section.lower()
    if re.search(r"коммиты\s+не\s+делать|не\s+коммитить", lowered):
        options["коммиты"] = "не делать"
    if re.search(r"не\s+пушить", lowered):
        options["пуш"] = "не делать"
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
        description_md=normalize_description(description),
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
