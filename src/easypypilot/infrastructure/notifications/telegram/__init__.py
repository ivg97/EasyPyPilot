"""Telegram notification adapter (Bot API via httpx)."""

from __future__ import annotations

import httpx


class TelegramError(RuntimeError):
    """Telegram sendMessage failed."""


class TelegramNotifier:
    def __init__(
        self,
        token: str | None,
        chat_id: str | None,
        *,
        api_url: str = "https://api.telegram.org",
        client: httpx.Client | None = None,
    ) -> None:
        self._token = token
        self._chat_id = chat_id
        self._api_url = api_url.rstrip("/")
        self._client = client or httpx.Client(timeout=30.0)

    @property
    def enabled(self) -> bool:
        return bool(self._token and self._chat_id)

    def send(self, text: str) -> None:
        if not self.enabled:
            return
        response = self._client.post(
            f"{self._api_url}/bot{self._token}/sendMessage",
            json={"chat_id": self._chat_id, "text": text[:4000]},
        )
        if response.status_code >= 400:
            raise TelegramError(
                f"Telegram HTTP {response.status_code}: {response.text[:300]}"
            )
