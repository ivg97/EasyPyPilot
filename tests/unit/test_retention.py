"""Tests for the retention module."""

from __future__ import annotations

import gzip
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from easypypilot.infrastructure.retention import (
    cleanup_artifacts,
    cleanup_workspaces,
    rotate_logs,
)


def test_rotate_logs_compresses_large_log(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    log_file = log_dir / "easypypilot.jsonl"
    # Write more than 50 MB to trigger rotation
    big_line = "x" * 1024 * 1024  # 1 MB line
    with log_file.open("w") as f:
        for _ in range(60):
            f.write(big_line + "\n")

    rotate_logs(log_dir, max_size_mb=50, keep=10)

    assert not log_file.exists() or log_file.stat().st_size == 0
    rotated = log_dir / "easypypilot.jsonl.1.gz"
    assert rotated.exists()
    with gzip.open(rotated, "rb") as f:
        content = f.read().decode()
    assert content.startswith("x" * 1024 * 1024)


def test_rotate_logs_no_op_when_small(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    log_file = log_dir / "easypypilot.jsonl"
    log_file.write_text("small log\n")

    rotate_logs(log_dir, max_size_mb=50, keep=10)

    assert log_file.exists()
    assert log_file.read_text() == "small log\n"
    assert not any(log_dir.glob("*.gz"))


def test_cleanup_workspaces_removes_old(tmp_path: Path) -> None:
    workspaces = tmp_path / "workspaces"
    workspaces.mkdir()
    old_dir = workspaces / "EPP-old"
    old_dir.mkdir()
    old = datetime.now(UTC) - timedelta(days=10)
    os.utime(old_dir, (old.timestamp(), old.timestamp()))

    new_dir = workspaces / "EPP-new"
    new_dir.mkdir()

    removed = cleanup_workspaces(workspaces, max_age_days=7, active_ids=set())
    assert removed == 1
    assert not old_dir.exists()
    assert new_dir.exists()


def test_cleanup_workspaces_skips_active(tmp_path: Path) -> None:
    workspaces = tmp_path / "workspaces"
    workspaces.mkdir()
    old_dir = workspaces / "EPP-active"
    old_dir.mkdir()
    old = datetime.now(UTC) - timedelta(days=10)
    os.utime(old_dir, (old.timestamp(), old.timestamp()))

    removed = cleanup_workspaces(workspaces, max_age_days=7, active_ids={"EPP-active"})
    assert removed == 0
    assert old_dir.exists()


def test_cleanup_artifacts_removes_old(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    old_dir = artifacts / "EPP-old"
    old_dir.mkdir()
    old = datetime.now(UTC) - timedelta(days=40)
    os.utime(old_dir, (old.timestamp(), old.timestamp()))

    removed = cleanup_artifacts(artifacts, max_age_days=30, active_ids=set())
    assert removed == 1
    assert not old_dir.exists()


def test_cleanup_artifacts_skips_active(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    old_dir = artifacts / "EPP-active"
    old_dir.mkdir()
    old = datetime.now(UTC) - timedelta(days=40)
    os.utime(old_dir, (old.timestamp(), old.timestamp()))

    removed = cleanup_artifacts(artifacts, max_age_days=30, active_ids={"EPP-active"})
    assert removed == 0
    assert old_dir.exists()
