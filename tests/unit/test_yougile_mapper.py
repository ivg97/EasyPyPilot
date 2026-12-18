from __future__ import annotations

from easypypilot.infrastructure.trackers.yougile.mapper import (
    parse_task_template,
    render_task_artifact,
    split_sections,
    yougile_task_to_incoming,
)

FULL_TASK = """\
## Контекст
Списание с виртуального счёта. Тикет #4512.

## Требования
- Уведомлять при пороге.
- Порог из конфига.

## Критерии приёмки
- [ ] Событие создаётся
- [ ] Бот отправляет сообщение

## Проект
tariff-service, auth-bot

## Дополнительно
- тип: feature
- ветка от: develop
- бюджет: 5
"""


def test_split_sections_normalizes_headings() -> None:
    sections = split_sections(FULL_TASK)
    assert set(sections) == {"context", "requirements", "acceptance", "projects", "options"}
    assert "Тикет #4512" in sections["context"]


def test_parse_full_template() -> None:
    parsed = parse_task_template(FULL_TASK)
    assert parsed.valid
    assert parsed.acceptance == ["Событие создаётся", "Бот отправляет сообщение"]
    assert parsed.projects == ["tariff-service", "auth-bot"]
    assert parsed.options["тип"] == "feature"
    assert parsed.options["ветка от"] == "develop"
    assert parsed.options["бюджет"] == "5"


def test_parse_minimal_template_is_valid() -> None:
    parsed = parse_task_template(
        "## Требования\n- Сделать\n\n## Критерии приёмки\n- [ ] Работает\n"
    )
    assert parsed.valid
    assert parsed.projects == []


def test_missing_sections_are_reported() -> None:
    parsed = parse_task_template("## Контекст\nЧто-то\n")
    assert not parsed.valid
    assert len(parsed.problems) == 2


def test_yougile_payload_mapping() -> None:
    incoming = yougile_task_to_incoming(
        {
            "id": 42,
            "title": "Задача",
            "description": "текст",
            "idTaskProject": "DEL-1",
        }
    )
    assert incoming.external_id == "42"
    assert incoming.display_id == "DEL-1"
    assert incoming.title == "Задача"
    assert incoming.description_md == "текст"


def test_yougile_payload_alternative_fields() -> None:
    incoming = yougile_task_to_incoming(
        {"taskId": "abc", "name": "Имя", "descriptionMd": "описание"}
    )
    assert incoming.external_id == "abc"
    assert incoming.title == "Имя"
    assert incoming.description_md == "описание"


def test_render_artifact_contains_key_sections() -> None:
    incoming = yougile_task_to_incoming({"id": 1, "title": "T", "description": FULL_TASK})
    artifact = render_task_artifact(incoming, parse_task_template(FULL_TASK))
    assert "# T" in artifact
    assert "YouGile id: 1" in artifact
    assert "- [ ] Событие создаётся" in artifact
    assert "tariff-service, auth-bot" in artifact
