"""Artifact store: per-task files that survive restarts."""

from __future__ import annotations

import re
from pathlib import Path


def _safe(key: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", key)
    cleaned = cleaned.replace("..", "-").strip(".-")
    return cleaned or "task"


class ArtifactStore:
    def __init__(self, root: Path) -> None:
        self._root = root

    def task_dir(self, task_key: str) -> Path:
        path = self._root / _safe(task_key)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def write(self, task_key: str, name: str, content: str) -> Path:
        path = self.task_dir(task_key) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def append(self, task_key: str, name: str, content: str) -> Path:
        path = self.task_dir(task_key) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(content)
        return path

    def run_log(self, task_key: str, run_id: str) -> Path:
        path = self.task_dir(task_key) / "runs" / _safe(run_id) / "agent.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def read(self, task_key: str, name: str) -> str:
        path = self.task_dir(task_key) / name
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def file_path(self, task_key: str, name: str) -> Path:
        return self.task_dir(task_key) / name
