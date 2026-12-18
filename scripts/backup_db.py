#!/usr/bin/env python3
"""Back up the EasyPyPilot SQLite database with retention.

Uses the SQLite online backup API, so it is safe while the worker runs.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path


def backup(db_path: Path, backup_dir: Path, keep: int = 7) -> Path:
    """Create a consistent copy of ``db_path`` and prune old copies."""
    if not db_path.exists():
        raise FileNotFoundError(db_path)
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"easypypilot-{datetime.now(UTC):%Y%m%d-%H%M%S}.db"

    source = sqlite3.connect(db_path)
    destination = sqlite3.connect(target)
    try:
        with destination:
            source.backup(destination)
    finally:
        source.close()
        destination.close()

    copies = sorted(backup_dir.glob("easypypilot-*.db"))
    for old in copies[:-keep] if keep > 0 else []:
        old.unlink()
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backup EasyPyPilot database")
    parser.add_argument(
        "--db", type=Path, default=Path.home() / "easypypilot" / "data" / "easypypilot.db"
    )
    parser.add_argument(
        "--backup-dir", type=Path, default=Path.home() / "easypypilot" / "backups"
    )
    parser.add_argument("--keep", type=int, default=7)
    args = parser.parse_args(argv)

    try:
        target = backup(args.db, args.backup_dir, keep=args.keep)
    except FileNotFoundError:
        print(f"database not found: {args.db}", file=sys.stderr)
        return 1
    print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
