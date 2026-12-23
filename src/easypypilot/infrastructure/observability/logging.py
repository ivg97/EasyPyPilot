"""Structured logging (structlog) with secret redaction."""

from __future__ import annotations

import logging
import re
import sys
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any

import structlog

REDACT_KEYS = frozenset(
    {"token", "authorization", "password", "cookie", "secret", "api_key", "access_token"}
)
REDACTED = "***"

# Secrets that may appear inside free-form log lines (e.g. httpx URLs).
_SECRET_PATTERNS = (
    re.compile(r"(bot\d+:)[A-Za-z0-9_-]+"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9._-]+"),
    re.compile(r"(PRIVATE-TOKEN[\"':=\s]+)[A-Za-z0-9._-]+", re.IGNORECASE),
)


class SecretFilter(logging.Filter):
    """Redacts tokens embedded in log messages (URLs, headers)."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for pattern in _SECRET_PATTERNS:
            message = pattern.sub(r"\1***", message)
        record.msg = message
        record.args = ()
        return True


def redact(value: Any) -> Any:
    """Recursively replace secret-looking values."""
    if isinstance(value, dict):
        return {
            key: REDACTED if str(key).lower() in REDACT_KEYS else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact(item) for item in value)
    return value


def _redaction_processor(
    _logger: Any, _method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    return redact(event_dict)


def configure_logging(
    level: str = "info",
    *,
    json_output: bool = True,
    log_file: Path | None = None,
) -> None:
    """Configure stdlib logging + structlog once at startup."""
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    secret_filter = SecretFilter()
    for handler in handlers:
        handler.addFilter(secret_filter)

    logging.basicConfig(
        format="%(message)s",
        level=getattr(logging, level.upper(), logging.INFO),
        handlers=handlers,
        force=True,
    )

    renderer: Any = (
        structlog.processors.JSONRenderer()
        if json_output
        else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _redaction_processor,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )


def get_logger(name: str = "easypypilot") -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger
