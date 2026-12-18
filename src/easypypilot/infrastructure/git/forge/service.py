"""Forge selection by project."""

from __future__ import annotations

from easypypilot.infrastructure.git.forge.base import (
    ChangeRequest,
    compare_url,
    parse_remote,
)
from easypypilot.infrastructure.git.forge.github import GitHubForge
from easypypilot.infrastructure.git.forge.gitlab import GitLabForge


class ForgeService:
    def __init__(
        self,
        *,
        github: GitHubForge | None = None,
        gitlab: GitLabForge | None = None,
    ) -> None:
        self._github = github
        self._gitlab = gitlab

    def create_change_request(self, request: ChangeRequest) -> str:
        if request.forge == "github" and self._github is not None:
            return self._github.create_change_request(request)
        if request.forge == "gitlab" and self._gitlab is not None:
            return self._gitlab.create_change_request(request)
        if request.remote_url:
            remote = parse_remote(request.remote_url)
            return compare_url(remote, request.base, request.head, request.forge)
        return f"{request.head} -> {request.base}"
