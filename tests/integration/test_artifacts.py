from __future__ import annotations

from pathlib import Path

from easypypilot.infrastructure.storage.artifacts import ArtifactStore


def test_write_append_read(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    store.write("EPP-1", "task.md", "hello")
    store.append("EPP-1", "progress.md", "step 1\n")
    store.append("EPP-1", "progress.md", "step 2\n")

    assert store.read("EPP-1", "task.md") == "hello"
    assert store.read("EPP-1", "progress.md") == "step 1\nstep 2\n"
    assert store.read("EPP-1", "missing.md") == ""
    assert store.run_log("EPP-1", "run1").parent.is_dir()


def test_task_key_is_sanitized(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path / "artifacts")
    assert store.task_dir("../../evil key").name == "evil-key"
    assert store.task_dir("../../evil key").parent == tmp_path / "artifacts"
