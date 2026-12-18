from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from easypypilot.infrastructure.notifications.telegram import TelegramError, TelegramNotifier
from easypypilot.infrastructure.notifications.telegram.inbox import (
    TelegramAnswer,
    TelegramInbox,
    parse_answer_command,
)


def test_disabled_notifier_does_nothing() -> None:
    calls: list[httpx.Request] = []
    client = httpx.Client(transport=httpx.MockTransport(lambda request: calls.append(request)))
    notifier = TelegramNotifier(None, "123", client=client)

    notifier.send("привет")

    assert calls == []
    assert not notifier.enabled


def test_send_posts_message() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["json"] = json.loads(request.content)
        return httpx.Response(200, json={"ok": True})

    notifier = TelegramNotifier(
        "bot-token", "42", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    notifier.send("готово")

    assert seen["url"] == "https://api.telegram.org/botbot-token/sendMessage"
    assert seen["json"] == {"chat_id": "42", "text": "готово"}


def test_send_raises_on_error() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(401)))
    notifier = TelegramNotifier("bot-token", "42", client=client)
    with pytest.raises(TelegramError, match="401"):
        notifier.send("x")


def test_parse_answer_command() -> None:
    assert parse_answer_command("/answer EPP-7 сделай TTL 600") == TelegramAnswer(
        "EPP-7", "сделай TTL 600"
    )
    assert parse_answer_command("/answer@my_bot EPP-7 текст") == TelegramAnswer(
        "EPP-7", "текст"
    )
    assert parse_answer_command("без команды") is None
    assert parse_answer_command("/answer EPP-7") is None


def test_inbox_filters_chat_and_persists_offset(tmp_path: Path) -> None:
    seen_offsets: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_offsets.append(request.url.params["offset"])
        return httpx.Response(
            200,
            json={
                "result": [
                    {
                        "update_id": 10,
                        "message": {"chat": {"id": 42}, "text": "/answer EPP-1 первый"},
                    },
                    {
                        "update_id": 11,
                        "message": {"chat": {"id": 99}, "text": "/answer EPP-2 чужой"},
                    },
                    {
                        "update_id": 12,
                        "message": {"chat": {"id": 42}, "text": "просто текст"},
                    },
                ]
            },
        )

    offset_file = tmp_path / "telegram_offset"
    inbox = TelegramInbox(
        "token",
        "42",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        offset_file=offset_file,
    )

    assert inbox.poll() == [TelegramAnswer("EPP-1", "первый")]
    assert offset_file.read_text(encoding="utf-8") == "13"
    assert inbox.poll() == []
    assert seen_offsets == ["0", "13"]
