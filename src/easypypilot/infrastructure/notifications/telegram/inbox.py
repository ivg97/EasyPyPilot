"""Inbound Telegram commands (answers to agent questions)."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

_ANSWER_RE = re.compile(r"^/answer(?:@\w+)?\s+(\S+)\s+(.+)$", re.DOTALL)

Resume = Callable[[str, str], object | None]


@dataclass(frozen=True)
class TelegramAnswer:
    task_key: str
    text: str


def parse_answer_command(text: str) -> TelegramAnswer | None:
    """Parse ``/answer EPP-7 текст ответа`` (optionally with @botname)."""
    match = _ANSWER_RE.match(text.strip())
    if not match:
        return None
    answer = match.group(2).strip()
    if not answer:
        return None
    return TelegramAnswer(task_key=match.group(1), text=answer)


class TelegramInbox:
    """Long-polling-free getUpdates reader with a persisted offset."""

    def __init__(
        self,
        token: str | None,
        chat_id: str | None,
        *,
        api_url: str = "https://api.telegram.org",
        client: httpx.Client | None = None,
        offset_file: Path | None = None,
    ) -> None:
        self._token = token
        self._chat_id = chat_id
        self._api_url = api_url.rstrip("/")
        self._client = client or httpx.Client(timeout=30.0)
        self._offset_file = offset_file

    @property
    def enabled(self) -> bool:
        return bool(self._token and self._chat_id)

    def _read_offset(self) -> int:
        if self._offset_file is None or not self._offset_file.exists():
            return 0
        try:
            return int(self._offset_file.read_text(encoding="utf-8").strip() or 0)
        except ValueError:
            return 0

    def _write_offset(self, offset: int) -> None:
        if self._offset_file is None:
            return
        self._offset_file.parent.mkdir(parents=True, exist_ok=True)
        self._offset_file.write_text(str(offset), encoding="utf-8")

    def poll(self) -> list[TelegramAnswer]:
        if not self.enabled:
            return []
        offset = self._read_offset()
        response = self._client.get(
            f"{self._api_url}/bot{self._token}/getUpdates",
            params={"offset": offset, "timeout": 0},
        )
        if response.status_code >= 400:
            return []
        data = response.json()
        answers: list[TelegramAnswer] = []
        next_offset = offset
        for update in data.get("result", []):
            update_id = update.get("update_id")
            if update_id is not None:
                if int(update_id) < offset:
                    continue
                next_offset = max(next_offset, int(update_id) + 1)
            message = update.get("message") or {}
            chat = message.get("chat") or {}
            if str(chat.get("id")) != str(self._chat_id):
                continue
            parsed = parse_answer_command(str(message.get("text") or ""))
            if parsed is not None:
                answers.append(parsed)
        if next_offset != offset:
            self._write_offset(next_offset)
        return answers


class TelegramAnswerPoller:
    def __init__(self, inbox: TelegramInbox, resume: Resume) -> None:
        self._inbox = inbox
        self._resume = resume

    def poll(self) -> int:
        answered = 0
        for answer in self._inbox.poll():
            if self._resume(answer.task_key, answer.text) is not None:
                answered += 1
        return answered
