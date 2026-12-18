"""GitHub Pull Request adapter."""

from __future__ import annotations

import logging

import httpx

from easypypilot.infrastructure.git.forge.base import (
    ChangeRequest,
    compare_url,
    parse_remote,
)

_log = logging.getLogger(__name__)


class GitHubForge:
    def __init__(
        self,
        token: str | None,
        *,
        api_url: str = "https://api.github.com",
        client: httpx.Client | None = None,
    ) -> None:
        self._token = token
        self._api_url = api_url.rstrip("/")
        self._client = client or httpx.Client(timeout=30.0)

    def create_change_request(self, request: ChangeRequest) -> str:
        remote = parse_remote(request.remote_url)
        fallback = compare_url(remote, request.base, request.head, "github")
        if not self._token or not remote.host:
            return fallback

        try:
            response = self._client.post(
                f"{self._api_url}/repos/{remote.path}/pulls",
                headers={
                    "Authorization": f"Bearer {self._token}",
                    "Accept": "application/vnd.github+json",
                },
                json={
                    "title": request.title,
                    "head": request.head,
                    "base": request.base,
                    "body": request.body,
                },
            )
        except httpx.HTTPError as exc:
            _log.warning("GitHub PR не создан: %s", exc)
            return fallback

        if response.status_code >= 400:
            _log.warning("GitHub PR не создан: HTTP %s", response.status_code)
            return fallback
        data = response.json()
        return str(data.get("html_url") or fallback)
