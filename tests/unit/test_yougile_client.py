from __future__ import annotations

import httpx
import pytest

from easypypilot.infrastructure.trackers.yougile.client import YouGileClient, YouGileError


def make_client(handler, **kwargs) -> YouGileClient:
    transport = httpx.MockTransport(handler)
    return YouGileClient(
        "https://yougile.test/api-v2",
        "secret-token",
        client=httpx.Client(transport=transport),
        retry_backoff=0,
        **kwargs,
    )


def test_list_tasks_sends_auth_and_filters() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(200, json={"content": [{"id": "1", "title": "A"}]})

    client = make_client(handler)
    tasks = client.list_tasks("column-9")

    assert tasks == [{"id": "1", "title": "A"}]
    assert seen["auth"] == "Bearer secret-token"
    assert "columnId=column-9" in str(seen["url"])
    assert "boardId" not in str(seen["url"])


def test_list_tasks_accepts_plain_list() -> None:
    client = make_client(lambda request: httpx.Response(200, json=[{"id": "1"}]))
    assert client.list_tasks("c") == [{"id": "1"}]


def test_retries_on_server_error() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(500, text="boom")
        return httpx.Response(200, json={"id": "1"})

    client = make_client(handler)
    assert client.get_task("1") == {"id": "1"}
    assert len(calls) == 2


def test_client_error_raises() -> None:
    client = make_client(lambda request: httpx.Response(401, text="denied"))
    with pytest.raises(YouGileError, match="401"):
        client.list_tasks("c")


def test_comment_and_move_payloads() -> None:
    payloads: list[dict] = []
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        import json

        payloads.append(json.loads(request.content or b"{}"))
        return httpx.Response(200, json={})

    client = make_client(handler)
    client.add_comment("42", "привет")
    client.move_task("42", "column-2")

    assert paths == ["/api-v2/chats/42/messages", "/api-v2/tasks/42"]
    assert payloads == [{"text": "привет"}, {"columnId": "column-2"}]
