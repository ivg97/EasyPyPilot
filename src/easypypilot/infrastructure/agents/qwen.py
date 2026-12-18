"""Qwen Code CLI adapter (headless ``qwen -o stream-json``)."""

from __future__ import annotations

import json
import subprocess

from easypypilot.application.ports import AgentRequest, AgentResult
from easypypilot.infrastructure.agents.base import ParsedEvents, base_env


def parse_qwen_events(text: str) -> ParsedEvents:
    """Parse Qwen Code stream-json events defensively."""
    events = ParsedEvents()
    saw_assistant_text = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue

        session = event.get("session_id") or event.get("sessionId")
        if session:
            events.session_id = str(session)

        usage = event.get("usage")
        if isinstance(usage, dict):
            try:
                events.tokens_in += int(usage.get("input_tokens") or 0)
                events.tokens_out += int(usage.get("output_tokens") or 0)
            except (TypeError, ValueError):
                pass

        message = event.get("message")
        if isinstance(message, dict):
            content = message.get("content")
            if isinstance(content, list):
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                        events.messages.append(str(part["text"]))
                        saw_assistant_text = True
            elif isinstance(content, str) and content:
                events.messages.append(content)
                saw_assistant_text = True

        if event.get("type") == "result" and not saw_assistant_text:
            result = event.get("result")
            if result:
                events.messages.append(str(result))
    return events


class QwenAgent:
    name = "qwen"

    def __init__(
        self,
        executable: str = "qwen",
        *,
        extra_args: tuple[str, ...] = (),
        default_timeout: int = 3600,
    ) -> None:
        self._executable = executable
        self._extra_args = extra_args
        self._default_timeout = default_timeout

    def build_command(self, request: AgentRequest, session_id: str | None = None) -> list[str]:
        command = [self._executable, "-o", "stream-json"]
        if request.model:
            command.extend(["-m", request.model])
        if session_id:
            command.extend(["-r", session_id])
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

        parsed = parse_qwen_events(completed.stdout)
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
