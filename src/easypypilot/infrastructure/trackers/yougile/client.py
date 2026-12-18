"""Thin YouGile REST API v2 client with retries.

Endpoint paths are centralized here; they are the only thing to adjust
when the real API is verified against a live token.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class YouGileError(RuntimeError):
    """YouGile request failed."""


class YouGileClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float = 30.0,
        client: httpx.Client | None = None,
        max_attempts: int = 3,
        retry_backoff: float = 0.5,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._client = client or httpx.Client(timeout=timeout)
        self._max_attempts = max_attempts
        self._retry_backoff = retry_backoff

    def close(self) -> None:
        self._client.close()

    # --- API -------------------------------------------------------------
    def list_tasks(self, column_id: str) -> list[dict[str, Any]]:
        data = self._request("GET", "/tasks", params={"columnId": column_id})
        return self._as_dict_list(data)

    def list_comments(self, task_id: str) -> list[dict[str, Any]]:
        data = self._request("GET", f"/chats/{task_id}/messages")
        return self._as_dict_list(data)

    @staticmethod
    def _as_dict_list(data: Any) -> list[dict[str, Any]]:
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        if isinstance(data, dict):
            for key in ("content", "items", "tasks", "comments"):
                items = data.get(key)
                if isinstance(items, list):
                    return [item for item in items if isinstance(item, dict)]
        return []

    def get_task(self, task_id: str) -> dict[str, Any]:
        data = self._request("GET", f"/tasks/{task_id}")
        if not isinstance(data, dict):
            raise YouGileError(f"Неожиданный ответ для задачи {task_id}")
        return data

    def add_comment(self, task_id: str, text: str) -> None:
        self._request("POST", f"/chats/{task_id}/messages", json={"text": text})

    def move_task(self, task_id: str, column_id: str) -> None:
        self._request("PUT", f"/tasks/{task_id}", json={"columnId": column_id})

    # --- transport -------------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self._base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        }
        last_error: str = ""
        for attempt in range(1, self._max_attempts + 1):
            response = self._client.request(
                method, url, params=params, json=json, headers=headers
            )
            if response.status_code in RETRYABLE_STATUS and attempt < self._max_attempts:
                last_error = f"HTTP {response.status_code}"
                if self._retry_backoff:
                    time.sleep(self._retry_backoff * 2 ** (attempt - 1))
                continue
            if response.status_code >= 400:
                raise YouGileError(
                    f"{method} {path}: HTTP {response.status_code} {response.text[:500]}"
                )
            if not response.content:
                return None
            try:
                return response.json()
            except ValueError as exc:
                raise YouGileError(f"{method} {path}: некорректный JSON") from exc
        raise YouGileError(f"{method} {path}: повторы исчерпаны ({last_error})")
