"""OpenCode CLI adapter (headless ``opencode run --format json``)."""

from __future__ import annotations

import json
import subprocess

from easypypilot.application.ports import AgentRequest, AgentResult
from easypypilot.infrastructure.agents.base import ParsedEvents, base_env


def parse_opencode_events(text: str) -> ParsedEvents:
    """Parse OpenCode JSON events defensively."""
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

        session = event.get("sessionID") or event.get("session_id")
        if session:
            events.session_id = str(session)

        part = event.get("part")
        if isinstance(part, dict):
            if part.get("type") == "text" and part.get("text"):
                events.messages.append(str(part["text"]))
            _add_tokens(events, part.get("tokens"))
        if event.get("type") == "text" and event.get("text"):
            events.messages.append(str(event["text"]))
        _add_tokens(events, event.get("tokens") or event.get("usage"))
    return events


def _add_tokens(events: ParsedEvents, tokens: object) -> None:
    if not isinstance(tokens, dict):
        return
    try:
        events.tokens_in += int(tokens.get("input") or tokens.get("input_tokens") or 0)
        events.tokens_out += int(tokens.get("output") or tokens.get("output_tokens") or 0)
    except (TypeError, ValueError):
        return


class OpenCodeAgent:
    name = "opencode"

    def __init__(
        self,
        executable: str = "opencode",
        *,
        extra_args: tuple[str, ...] = (),
        default_timeout: int = 3600,
    ) -> None:
        self._executable = executable
        self._extra_args = extra_args
        self._default_timeout = default_timeout

    def build_command(self, request: AgentRequest, session_id: str | None = None) -> list[str]:
        command = [
            self._executable,
            "run",
            "--format",
            "json",
            "--dir",
            str(request.workspace),
        ]
        if request.model:
            command.extend(["--model", request.model])
        if session_id:
            command.extend(["--session", session_id])
        command.extend(self._extra_args)
        command.append(request.prompt)
        return command

    def run(self, request: AgentRequest) -> AgentResult:
        return self._execute(self.build_command(request), request)

    def resume(self, request: AgentRequest, session_id: str) -> AgentResult:
        return self._execute(self.build_command(request, session_id), request)

    def _execute(self, command: list[str], request: AgentRequest) -> AgentResult:
        timeout = request.timeout_seconds or self._default_timeout
        try:
            completed = subprocess.run(
                command,
                cwd=request.workspace,
                env=base_env(request.env),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return AgentResult(ok=False, exit_code=-1, summary="Таймаут агента")
        except FileNotFoundError as exc:
            return AgentResult(ok=False, exit_code=-2, summary=f"Агент не найден: {exc}")

        parsed = parse_opencode_events(completed.stdout)
        summary = "\n".join(parsed.messages[-5:]).strip()
        if not summary:
            summary = (completed.stderr or completed.stdout).strip()[-2000:]
        return AgentResult(
            ok=completed.returncode == 0,
            exit_code=completed.returncode,
            summary=summary,
            session_id=parsed.session_id,
            tokens_in=parsed.tokens_in,
            tokens_out=parsed.tokens_out,
        )
