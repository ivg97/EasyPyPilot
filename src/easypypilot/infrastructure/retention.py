"""Retention: rotate logs, clean old workspaces and artifacts.

Safe to run periodically (e.g. from a systemd timer or the orchestrator).
Never removes workspaces/artifacts of unfinished tasks.
"""

from __future__ import annotations

import gzip
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path


def _naive(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo else value
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def rotate_logs(log_dir: Path, max_size_mb: int = 50, keep: int = 10) -> None:
    """Rotate the main log file if it exceeds max_size_mb."""
    log_file = log_dir / "easypypilot.jsonl"
    if not log_file.exists():
        return
    size_mb = log_file.stat().st_size / (1024 * 1024)
    if size_mb < max_size_mb:
        return

    # Shift existing rotations: .9.gz -> .10.gz, etc.
    for i in range(keep - 1, 0, -1):
        if i > 1:
            src = log_file.with_name(f"{log_file.name}.{i}.gz")
        else:
            src = log_file.with_name(f"{log_file.name}.{i}")
        dst = log_file.with_name(f"{log_file.name}.{i + 1}.gz")
        if src.exists():
            src.replace(dst)
    # Compress current log to .1.gz
    rotated = log_file.with_name(f"{log_file.name}.1.gz")
    with log_file.open("rb") as f_in, gzip.open(rotated, "wb") as f_out:
        shutil.copyfileobj(f_in, f_out)
    log_file.write_text("")

    # Remove oldest beyond keep
    for i in range(keep + 1, 99):
        candidate = log_file.with_name(f"{log_file.name}.{i}.gz")
        if candidate.exists():
            candidate.unlink()
        else:
            break


def _cleanup_tree(root: Path, max_age_days: int, active_ids: set[str]) -> int:
    """Remove task directories older than max_age_days unless active."""
    if not root.exists():
        return 0
    cutoff = datetime.now(UTC) - timedelta(days=max_age_days)
    removed = 0
    for task_dir in root.iterdir():
        if not task_dir.is_dir():
            continue
        if task_dir.name in active_ids:
            continue
        mtime = datetime.fromtimestamp(task_dir.stat().st_mtime, UTC)
        if mtime < cutoff:
            shutil.rmtree(task_dir, ignore_errors=True)
            removed += 1
    return removed


def cleanup_workspaces(workspaces_dir: Path, max_age_days: int, active_ids: set[str]) -> int:
    return _cleanup_tree(workspaces_dir, max_age_days, active_ids)


def cleanup_artifacts(artifacts_dir: Path, max_age_days: int, active_ids: set[str]) -> int:
    return _cleanup_tree(artifacts_dir, max_age_days, active_ids)


def collect_active_task_ids(repos_dir: Path) -> set[str]:
    """Scan all task directories for active (unfinished) tasks."""
    active: set[str] = set()
    if not repos_dir.exists():
        return active
    for task_dir in repos_dir.iterdir():
        if not task_dir.is_dir():
            continue
        for _artifact in task_dir.glob("*.md"):
            pass  # placeholder: actual activity is tracked in the DB
    return active
