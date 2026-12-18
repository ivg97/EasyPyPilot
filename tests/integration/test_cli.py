from __future__ import annotations

from pathlib import Path

import pytest

from easypypilot.config import bootstrap as bootstrap_module
from easypypilot.interfaces.cli import main


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    runtime = tmp_path / "runtime"
    monkeypatch.setenv("EASYPYPILOT_HOME", str(runtime))
    monkeypatch.setenv("EASYPYPILOT_ENV_FILE", str(tmp_path / "missing.env"))
    monkeypatch.setattr(bootstrap_module, "DEFAULT_CONFIG_PATH", tmp_path / "missing.yaml")
    return runtime


def test_db_init_creates_database(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--home", str(home), "db", "init"]) == 0
    assert (home / "data" / "easypypilot.db").exists()
    output = capsys.readouterr().out
    assert str(home / "data" / "easypypilot.db") in output


def test_config_set_and_get(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--home", str(home), "db", "init"]) == 0
    assert main(["--home", str(home), "config", "set", "autonomy.mode", "cautious"]) == 0
    capsys.readouterr()
    assert main(["--home", str(home), "config", "get", "autonomy.mode"]) == 0
    assert capsys.readouterr().out.strip() == "cautious"


def test_config_rejects_invalid_value(home: Path) -> None:
    assert main(["--home", str(home), "db", "init"]) == 0
    assert main(["--home", str(home), "config", "set", "autonomy.mode", "yolo"]) == 2


def test_doctor_after_init(home: Path) -> None:
    assert main(["--home", str(home), "db", "init"]) == 0
    assert main(["--home", str(home), "doctor"]) == 0


def test_project_add_and_list(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--home", str(home), "db", "init"]) == 0
    assert (
        main(
            [
                "--home",
                str(home),
                "project",
                "add",
                "demo",
                str(tmp_path / "demo"),
                "--forge",
                "github",
                "--remote",
                "git@github.com:owner/demo.git",
                "--check",
                "test=true",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["--home", str(home), "project", "list"]) == 0
    output = capsys.readouterr().out
    assert "demo" in output
    assert "github" in output


def test_build_orchestrator_smoke(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from easypypilot.config.bootstrap import Bootstrap
    from easypypilot.interfaces.worker import build_orchestrator

    assert main(["--home", str(home), "db", "init"]) == 0
    assert main(["--home", str(home), "config", "set", "yougile.board_id", "board-1"]) == 0
    monkeypatch.setenv("EASYPYPILOT_YOUGILE_TOKEN", "token")

    orchestrator = build_orchestrator(Bootstrap(home=home))

    assert orchestrator is not None


def test_memory_cli(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from easypypilot.infrastructure.storage.memory import MemoryStore

    store = MemoryStore(home / "memory")
    proposal = store.propose("demo", "conventions", "test: pytest", source="EPP-1")

    assert main(["--home", str(home), "memory", "pending", "demo"]) == 0
    assert proposal.id in capsys.readouterr().out

    assert main(["--home", str(home), "memory", "approve", "demo", proposal.id]) == 0
    capsys.readouterr()
    assert main(["--home", str(home), "memory", "show", "demo"]) == 0
    assert "pytest" in capsys.readouterr().out


def test_stats_cli_without_data(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--home", str(home), "stats"]) == 0
    assert "Нет данных" in capsys.readouterr().out


def test_agents_cli(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(["--home", str(home), "db", "init"]) == 0
    assert main(["--home", str(home), "agents", "list"]) == 0
    assert "Агенты не настроены" in capsys.readouterr().out

    monkeypatch.setattr(
        "easypypilot.infrastructure.llm.registry.run_command",
        lambda command: "opencode/one\nopencode/two\n",
    )
    assert (
        main(
            [
                "--home",
                str(home),
                "agents",
                "discover",
                "--agent",
                "opencode",
                "--executable",
                "opencode",
            ]
        )
        == 0
    )
    assert "2" in capsys.readouterr().out

    assert main(["--home", str(home), "agents", "list"]) == 0
    listing = capsys.readouterr().out
    assert "opencode" in listing
    assert "models=2" in listing

    assert main(["--home", str(home), "agents", "disable", "opencode"]) == 0
    assert main(["--home", str(home), "agents", "list"]) == 0
    assert "enabled=нет" in capsys.readouterr().out
