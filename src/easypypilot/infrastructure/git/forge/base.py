"""Shared forge primitives: remote parsing, change requests, compare URLs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit


class ForgeError(RuntimeError):
    """A forge operation failed."""


@dataclass(frozen=True)
class RemoteInfo:
    host: str
    path: str
    web_url: str


@dataclass(frozen=True)
class ChangeRequest:
    project_name: str
    forge: str  # github | gitlab | local
    remote_url: str
    base: str
    head: str
    title: str
    body: str = ""


class Forge(Protocol):
    def create_change_request(self, request: ChangeRequest) -> str: ...


def parse_remote(url: str) -> RemoteInfo:
    """Parse scp-like (``git@host:group/repo.git``) and URL remotes."""
    cleaned = url.strip()
    host = ""
    path = ""

    if cleaned.startswith("git@"):
        host_part, _, path_part = cleaned[4:].partition(":")
        host = host_part
        path = path_part
    elif "://" in cleaned:
        parsed = urlsplit(cleaned)
        host = parsed.hostname or ""
        path = parsed.path
    elif ":" in cleaned:
        host_part, _, path_part = cleaned.partition(":")
        host = host_part
        path = path_part
    else:  # local path
        return RemoteInfo(host="", path=cleaned, web_url=cleaned)

    path = path.strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    return RemoteInfo(host=host, path=path, web_url=f"https://{host}/{path}")


def compare_url(remote: RemoteInfo, base: str, head: str, forge: str) -> str:
    if forge == "gitlab":
        return f"{remote.web_url}/-/compare/{base}...{head}"
    if forge == "github":
        return f"{remote.web_url}/compare/{base}...{head}"
    return remote.web_url
