from __future__ import annotations

import importlib.util
import sqlite3
import subprocess
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]


def load_backup_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "backup_db", ROOT / "scripts" / "backup_db.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_backup_copies_database_and_prunes(tmp_path: Path) -> None:
    db = tmp_path / "easypypilot.db"
    connection = sqlite3.connect(db)
    connection.execute("create table t (x int)")
    connection.execute("insert into t values (1)")
    connection.commit()
    connection.close()

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    for name in (
        "easypypilot-20200101-000000.db",
        "easypypilot-20200102-000000.db",
        "easypypilot-20200103-000000.db",
    ):
        (backup_dir / name).write_bytes(b"old")

    target = load_backup_module().backup(db, backup_dir, keep=2)

    assert target.exists()
    copies = sorted(backup_dir.glob("easypypilot-*.db"))
    assert len(copies) == 2
    assert copies[-1] == target
    restored = sqlite3.connect(target)
    assert restored.execute("select x from t").fetchone() == (1,)
    restored.close()


def test_install_script_syntax() -> None:
    result = subprocess.run(
        ["bash", "-n", str(ROOT / "scripts" / "install.sh")],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_systemd_units_and_timer() -> None:
    for name in (
        "easypypilot.service.in",
        "easypypilot-http.service.in",
        "easypypilot-backup.service.in",
    ):
        content = (ROOT / "scripts" / name).read_text(encoding="utf-8")
        assert "ExecStart=" in content
        # user units must not set User=: the user manager cannot set groups
        assert "User=" not in content
        # the service PATH must include the user's agent binaries
        assert 'Environment="PATH=@PATH@"' in content
    timer = (ROOT / "scripts" / "easypypilot-backup.timer").read_text(encoding="utf-8")
    assert "OnCalendar=" in timer
    assert "WantedBy=timers.target" in timer
