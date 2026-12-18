"""Answer intake: pollers that resume tasks waiting for a human answer."""

from __future__ import annotations

from typing import Protocol


class AnswerIntake(Protocol):
    def poll(self) -> int: ...


class CompositeAnswerIntake:
    """Runs several answer pollers in order."""

    def __init__(self, *pollers: AnswerIntake) -> None:
        self._pollers = pollers

    def poll(self) -> int:
        return sum(poller.poll() for poller in self._pollers)
