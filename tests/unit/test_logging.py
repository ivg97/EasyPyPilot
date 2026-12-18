from __future__ import annotations

from easypypilot.infrastructure.observability.logging import redact


def test_redacts_secrets_recursively() -> None:
    payload = {
        "token": "abc",
        "task_id": "EPP-1",
        "nested": {"authorization": "Bearer xyz", "keep": 1},
        "items": [{"password": "secret"}, {"api_key": "k"}],
    }

    result = redact(payload)

    assert result == {
        "token": "***",
        "task_id": "EPP-1",
        "nested": {"authorization": "***", "keep": 1},
        "items": [{"password": "***"}, {"api_key": "***"}],
    }
