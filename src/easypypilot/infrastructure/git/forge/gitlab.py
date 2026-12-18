"""GitLab Merge Request adapter (works with self-hosted instances)."""

from __future__ import annotations

import logging
from urllib.parse import quote

import httpx

from easypypilot.infrastructure.git.forge.base import (
    ChangeRequest,
    compare_url,
    parse_remote,
)

_log = logging.getLogger(__name__)


class GitLabForge:
    def __init__(
        self,
        token: str | None,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        self._token = token
        self._client = client or httpx.Client(timeout=30.0)

    def create_change_request(self, request: ChangeRequest) -> str:
        remote = parse_remote(request.remote_url)
        fallback = compare_url(remote, request.base, request.head, "gitlab")
        if not self._token or not remote.host:
            return fallback

        project_id = quote(remote.path, safe="")
        url = f"https://{remote.host}/api/v4/projects/{project_id}/merge_requests"
        try:
            response = self._client.post(
                url,
                headers={"PRIVATE-TOKEN": self._token},
                json={
                    "source_branch": request.head,
                    "target_branch": request.base,
                    "title": request.title,
                    "description": request.body,
                },
            )
        except httpx.HTTPError as exc:
            _log.warning("GitLab MR не создан: %s", exc)
            return fallback

        if response.status_code >= 400:
            _log.warning("GitLab MR не создан: HTTP %s", response.status_code)
            return fallback
        data = response.json()
        return str(data.get("web_url") or fallback)
