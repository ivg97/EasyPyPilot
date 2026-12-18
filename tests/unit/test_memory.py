from __future__ import annotations

from pathlib import Path

import pytest

from easypypilot.infrastructure.storage.memory import MemoryStore


def test_propose_approve_and_context(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory")
    assert store.context("demo") == ""

    proposal = store.propose(
        "demo", "architecture", "FastAPI + SQLite + worktrees", source="EPP-1"
    )

    pending = store.list_pending("demo")
    assert [item.id for item in pending] == [proposal.id]
    assert pending[0].source == "EPP-1"

    target = store.approve("demo", proposal.id)

    assert target == store.path("demo", "architecture")
    content = store.read("demo", "architecture")
    assert "FastAPI + SQLite + worktrees" in content
    assert "EPP-1" in content
    assert store.list_pending("demo") == []
    assert "architecture" in store.context("demo")


def test_reject_removes_proposal(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory")
    proposal = store.propose("demo", "known_issues", "flaky test")
    assert store.reject("demo", proposal.id) is True
    assert store.list_pending("demo") == []
    assert store.read("demo", "known_issues") == ""


def test_unknown_kind_rejected(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory")
    with pytest.raises(ValueError):
        store.propose("demo", "secrets", "x")


def test_empty_proposal_rejected(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory")
    with pytest.raises(ValueError):
        store.propose("demo", "decisions", "   ")


def test_project_name_is_sanitized(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory")
    path = store.path("../../evil name", "decisions")
    assert path.parent.parent == tmp_path / "memory"
