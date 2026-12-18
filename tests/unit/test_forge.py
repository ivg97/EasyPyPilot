from __future__ import annotations

import json

import httpx

from easypypilot.infrastructure.git.forge.base import (
    ChangeRequest,
    compare_url,
    parse_remote,
)
from easypypilot.infrastructure.git.forge.github import GitHubForge
from easypypilot.infrastructure.git.forge.gitlab import GitLabForge


def test_parse_https_remote() -> None:
    remote = parse_remote("https://github.com/owner/repo.git")
    assert remote.host == "github.com"
    assert remote.path == "owner/repo"
    assert remote.web_url == "https://github.com/owner/repo"


def test_parse_scp_like_remote() -> None:
    remote = parse_remote("git@gitlab.company.ru:group/sub/repo.git")
    assert remote.host == "gitlab.company.ru"
    assert remote.path == "group/sub/repo"


def test_parse_ssh_scheme_with_port() -> None:
    remote = parse_remote("ssh://git@gitlab.company.ru:2222/group/repo.git")
    assert remote.host == "gitlab.company.ru"
    assert remote.path == "group/repo"


def test_compare_urls() -> None:
    remote = parse_remote("git@gitlab.com:group/repo.git")
    assert compare_url(remote, "develop", "feature/x", "gitlab") == (
        "https://gitlab.com/group/repo/-/compare/develop...feature/x"
    )
    assert compare_url(remote, "main", "feature/x", "github") == (
        "https://gitlab.com/group/repo/compare/main...feature/x"
    )


def _request(forge: str, remote: str) -> ChangeRequest:
    return ChangeRequest(
        project_name="demo",
        forge=forge,
        remote_url=remote,
        base="develop",
        head="feature/EPP-1-demo",
        title="EPP-1: demo",
        body="body",
    )


def test_github_creates_pr_with_token() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["json"] = json.loads(request.content)
        return httpx.Response(201, json={"html_url": "https://github.com/o/r/pull/5"})

    forge = GitHubForge("gh-token", client=httpx.Client(transport=httpx.MockTransport(handler)))
    url = forge.create_change_request(_request("github", "git@github.com:o/r.git"))

    assert url == "https://github.com/o/r/pull/5"
    assert seen["url"] == "https://api.github.com/repos/o/r/pulls"
    assert seen["auth"] == "Bearer gh-token"
    assert seen["json"]["head"] == "feature/EPP-1-demo"
    assert seen["json"]["base"] == "develop"


def test_github_without_token_returns_compare_url() -> None:
    forge = GitHubForge(None, client=httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(500)
    )))
    url = forge.create_change_request(_request("github", "git@github.com:o/r.git"))
    assert url == "https://github.com/o/r/compare/develop...feature/EPP-1-demo"


def test_gitlab_creates_mr_with_token() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["token"] = request.headers["private-token"]
        seen["json"] = json.loads(request.content)
        return httpx.Response(201, json={"web_url": "https://gitlab.com/g/r/-/merge_requests/7"})

    forge = GitLabForge("gl-token", client=httpx.Client(transport=httpx.MockTransport(handler)))
    url = forge.create_change_request(_request("gitlab", "git@gitlab.com:g/r.git"))

    assert url == "https://gitlab.com/g/r/-/merge_requests/7"
    assert seen["url"] == "https://gitlab.com/api/v4/projects/g%2Fr/merge_requests"
    assert seen["token"] == "gl-token"
    assert seen["json"]["source_branch"] == "feature/EPP-1-demo"


def test_gitlab_api_error_returns_compare_url() -> None:
    forge = GitLabForge("gl-token", client=httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(500, text="boom")
    )))
    url = forge.create_change_request(_request("gitlab", "git@gitlab.com:g/r.git"))
    assert url == "https://gitlab.com/g/r/-/compare/develop...feature/EPP-1-demo"
