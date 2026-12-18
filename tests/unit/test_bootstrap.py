from __future__ import annotations

from pathlib import Path

import pytest

from easypypilot.config.bootstrap import Bootstrap, read_env_file


@pytest.fixture(autouse=True)
def isolated_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EASYPYPILOT_ENV_FILE", str(tmp_path / "missing.env"))


def test_yaml_values_are_loaded(tmp_path: Path, monkeypatch) -> None:
    for name in ("HOME", "HTTP_PORT", "LANG"):
        monkeypatch.delenv(f"EASYPYPILOT_{name}", raising=False)
    config = tmp_path / "bootstrap.yaml"
    config.write_text("home: /tmp/from-yaml\nhttp_port: 9200\n", encoding="utf-8")

    bootstrap = Bootstrap.load(config)

    assert bootstrap.home == Path("/tmp/from-yaml")
    assert bootstrap.http_port == 9200


def test_environment_wins_over_yaml(tmp_path: Path, monkeypatch) -> None:
    config = tmp_path / "bootstrap.yaml"
    config.write_text("home: /tmp/from-yaml\n", encoding="utf-8")
    monkeypatch.setenv("EASYPYPILOT_HOME", str(tmp_path / "from-env"))

    bootstrap = Bootstrap.load(config)

    assert bootstrap.home == tmp_path / "from-env"


def test_database_path_defaults_to_home(tmp_path: Path) -> None:
    bootstrap = Bootstrap(home=tmp_path)
    assert bootstrap.database_path == tmp_path / "data" / "easypypilot.db"
    assert bootstrap.database_url.startswith("sqlite:///")


def test_env_file_is_loaded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / "env"
    env_file.write_text(
        "# секреты\n"
        "EASYPYPILOT_YOUGILE_TOKEN=from-file\n"
        "export EASYPYPILOT_HTTP_PORT=9300\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("EASYPYPILOT_ENV_FILE", str(env_file))
    monkeypatch.delenv("EASYPYPILOT_YOUGILE_TOKEN", raising=False)
    monkeypatch.delenv("EASYPYPILOT_HTTP_PORT", raising=False)

    bootstrap = Bootstrap.load(tmp_path / "missing.yaml")

    assert bootstrap.yougile_token is not None
    assert bootstrap.yougile_token.get_secret_value() == "from-file"
    assert bootstrap.http_port == 9300


def test_real_environment_wins_over_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / "env"
    env_file.write_text("EASYPYPILOT_YOUGILE_TOKEN=from-file\n", encoding="utf-8")
    monkeypatch.setenv("EASYPYPILOT_ENV_FILE", str(env_file))
    monkeypatch.setenv("EASYPYPILOT_YOUGILE_TOKEN", "from-env")

    bootstrap = Bootstrap.load(tmp_path / "missing.yaml")

    assert bootstrap.yougile_token is not None
    assert bootstrap.yougile_token.get_secret_value() == "from-env"


def test_read_env_file_parses_quotes_and_comments(tmp_path: Path) -> None:
    path = tmp_path / "env"
    path.write_text(
        'A=1\nB="two words"\n# skip\nC=\'three\'\nexport D=4\nbroken-line\n',
        encoding="utf-8",
    )
    assert read_env_file(path) == {"A": "1", "B": "two words", "C": "three", "D": "4"}
