"""Codex CLI adapter (headless ``codex exec --json``)."""

from __future__ import annotations

import subprocess

from easypypilot.application.ports import AgentRequest, AgentResult
from easypypilot.infrastructure.agents.base import base_env, parse_jsonl_events


class CodexAgent:
    name = "codex"

    def __init__(
        self,
        executable: str = "codex",
        *,
        extra_args: tuple[str, ...] = (),
        default_timeout: int = 3600,
    ) -> None:
        self._executable = executable
        self._extra_args = extra_args
        self._default_timeout = default_timeout

    def build_command(self, request: AgentRequest) -> list[str]:
        command = [
            self._executable,
            "exec",
            "--json",
            "--cd",
            str(request.workspace),
        ]
        if request.model:
            command.extend(["--model", request.model])
        command.extend(self._extra_args)
        command.append(request.prompt)
        return command

    def run(self, request: AgentRequest) -> AgentResult:
        return self._execute(self.build_command(request), request)

    def build_resume_command(self, request: AgentRequest, session_id: str) -> list[str]:
        command = [
            self._executable,
            "exec",
            "--json",
            "--cd",
            str(request.workspace),
            "resume",
            session_id,
            request.prompt,
        ]
        return command

    def resume(self, request: AgentRequest, session_id: str) -> AgentResult:
        return self._execute(self.build_resume_command(request, session_id), request)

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

        parsed = parse_jsonl_events(completed.stdout)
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
