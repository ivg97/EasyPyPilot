"""Project memory: versioned markdown knowledge with human approval.

Proposals written by agents land in ``memory/<project>/pending`` and are
applied to ``architecture.md`` / ``conventions.md`` / ``decisions.md`` /
``known_issues.md`` only after a human approves them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

MEMORY_KINDS = ("architecture", "conventions", "decisions", "known_issues")

_SOURCE_RE = re.compile(r"^<!-- source: (?P<source>.*?) \| (?P<ts>.*?) -->\n?", re.DOTALL)


def _safe(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip(".-") or "project"


def _check_kind(kind: str) -> None:
    if kind not in MEMORY_KINDS:
        raise ValueError(f"Неизвестный раздел памяти: {kind}")


@dataclass(frozen=True)
class MemoryProposal:
    id: str
    project: str
    kind: str
    source: str
    content: str
    path: Path


class MemoryStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    def project_dir(self, project: str) -> Path:
        path = self._root / _safe(project)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def path(self, project: str, kind: str) -> Path:
        _check_kind(kind)
        return self.project_dir(project) / f"{kind}.md"

    def read(self, project: str, kind: str) -> str:
        path = self.path(project, kind)
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def context(self, project: str, max_chars: int = 6000) -> str:
        """Compact memory block for agent prompts."""
        parts: list[str] = []
        for kind in MEMORY_KINDS:
            content = self.read(project, kind).strip()
            if content:
                parts.append(f"### {kind}\n{content}")
        return "\n\n".join(parts)[:max_chars]

    def propose(
        self, project: str, kind: str, content: str, *, source: str = ""
    ) -> MemoryProposal:
        _check_kind(kind)
        if not content.strip():
            raise ValueError("Пустое предложение памяти")
        proposal_id = uuid4().hex[:8]
        pending = self.project_dir(project) / "pending"
        pending.mkdir(parents=True, exist_ok=True)
        path = pending / f"{kind}.{proposal_id}.md"
        path.write_text(
            f"<!-- source: {source} | {datetime.now(UTC).isoformat()} -->\n"
            f"{content.strip()}\n",
            encoding="utf-8",
        )
        return MemoryProposal(proposal_id, project, kind, source, content.strip(), path)

    def list_pending(self, project: str) -> list[MemoryProposal]:
        pending = self.project_dir(project) / "pending"
        if not pending.is_dir():
            return []
        proposals: list[MemoryProposal] = []
        for path in sorted(pending.glob("*.md")):
            parts = path.name.split(".")
            if len(parts) != 3 or parts[0] not in MEMORY_KINDS:
                continue
            raw = path.read_text(encoding="utf-8")
            match = _SOURCE_RE.match(raw)
            source = match.group("source") if match else ""
            content = _SOURCE_RE.sub("", raw, count=1).strip()
            proposals.append(
                MemoryProposal(parts[1], project, parts[0], source, content, path)
            )
        return proposals

    def approve(self, project: str, proposal_id: str) -> Path:
        proposal = self._find(project, proposal_id)
        if proposal is None:
            raise KeyError(proposal_id)
        target = self.path(project, proposal.kind)
        stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M")
        with target.open("a", encoding="utf-8") as handle:
            handle.write(
                f"\n\n## {stamp} · {proposal.source or 'manual'}\n\n{proposal.content}\n"
            )
        proposal.path.unlink()
        return target

    def reject(self, project: str, proposal_id: str) -> bool:
        proposal = self._find(project, proposal_id)
        if proposal is None:
            return False
        proposal.path.unlink()
        return True

    def _find(self, project: str, proposal_id: str) -> MemoryProposal | None:
        return next(
            (
                item
                for item in self.list_pending(project)
                if item.id == proposal_id
            ),
            None,
        )

    def list_projects(self) -> list[str]:
        if not self._root.exists():
            return []
        return sorted(path.name for path in self._root.iterdir() if path.is_dir())
