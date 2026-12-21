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


HTML_TASK = (
    "<p>## Контекст<br>Сервис X отправляет уведомления</p>"
    "<figure class=\"image\"><img src=\"https://example.com/x.png\"></figure>"
    "<p>## Требования<br>- Сделать <strong>Y</strong></p>"
    "<p>## Критерии приёмки<br>- [ ] Y работает</p>"
    "<p>## Проект<br>demo</p>"
)


def test_html_description_is_converted_to_markdown() -> None:
    incoming = yougile_task_to_incoming(
        {"id": 2, "title": "HTML", "description": HTML_TASK}
    )

    assert "## Контекст" in incoming.description_md
    assert "**Y**" in incoming.description_md
    assert "[изображение]" in incoming.description_md
    assert "<p>" not in incoming.description_md
    assert "<strong>" not in incoming.description_md

    parsed = parse_task_template(incoming.description_md)
    assert parsed.valid
    assert parsed.projects == ["demo"]
    assert parsed.acceptance == ["Y работает"]


def test_plain_markdown_is_kept_as_is() -> None:
    incoming = yougile_task_to_incoming(
        {"id": 3, "title": "MD", "description": FULL_TASK}
    )
    assert incoming.description_md == FULL_TASK


def test_free_form_options_are_understood() -> None:
    parsed = parse_task_template(
        "## Требования\n- Сделать\n\n## Критерии приёмки\n- [ ] Работает\n\n"
        "## Дополнительно\n"
        "- использовать ветку fix/tg_notify/to4ka (править в ней)\n"
        "- коммиты не делать\n"
        "- не пушить\n"
    )
    assert parsed.options["ветка"] == "fix/tg_notify/to4ka"
    assert parsed.options["коммиты"] == "не делать"
    assert parsed.options["пуш"] == "не делать"
