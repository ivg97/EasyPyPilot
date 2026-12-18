"""Shared agent helpers: environment allowlist and event parsing."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field

_ENV_ALLOWLIST = (
    "PATH",
    "HOME",
    "USER",
    "LOGNAME",
    "LANG",
    "LC_ALL",
    "TERM",
    "TMPDIR",
    "SHELL",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_CACHE_HOME",
)


def base_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """Minimal environment for agent subprocesses (no secrets leak by default)."""
    env = {key: os.environ[key] for key in _ENV_ALLOWLIST if key in os.environ}
    if extra:
        env.update(extra)
    return env


@dataclass
class ParsedEvents:
    messages: list[str] = field(default_factory=list)
    session_id: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0


def _as_int(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int | float | str):
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0
    return 0


def _add_usage(events: ParsedEvents, usage: object) -> None:
    if not isinstance(usage, dict):
        return
    events.tokens_in += _as_int(usage.get("input_tokens") or usage.get("prompt_tokens"))
    events.tokens_out += _as_int(
        usage.get("output_tokens") or usage.get("completion_tokens")
    )


def parse_jsonl_events(text: str) -> ParsedEvents:
    """Parse Codex-style JSONL defensively; unknown shapes are ignored."""
    events = ParsedEvents()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            events.messages.append(line)
            continue
        if not isinstance(event, dict):
            continue

        event_type = str(event.get("type") or "")
        if event_type in {"thread.started", "session.started", "session_meta"}:
            session = event.get("thread_id") or event.get("session_id")
            if session:
                events.session_id = str(session)

        _add_usage(events, event.get("usage"))

        if event_type == "item.completed":
            item = event.get("item")
            if isinstance(item, dict):
                if item.get("type") in {"agent_message", "assistant_message"}:
                    message = item.get("text") or item.get("content")
                    if message:
                        events.messages.append(str(message))
                _add_usage(events, item.get("usage"))

        message = event.get("msg")
        if isinstance(message, dict) and message.get("type") == "agent_message":
            content = message.get("message") or message.get("content")
            if content:
                events.messages.append(str(content))

        if event_type == "agent_message":
            content = event.get("message") or event.get("text")
            if content:
                events.messages.append(str(content))
    return events
