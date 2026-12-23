from __future__ import annotations

import logging

from easypypilot.infrastructure.observability.logging import SecretFilter, redact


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


def test_secret_filter_redacts_tokens_in_log_lines() -> None:
    record = logging.LogRecord(
        "httpx",
        logging.INFO,
        __file__,
        1,
        "GET https://api.telegram.org/bot123456:AAE-secret/getUpdates",
        None,
        None,
    )

    assert SecretFilter().filter(record) is True
    message = record.getMessage()
    assert "AAE-secret" not in message
    assert "bot123456:***" in message
