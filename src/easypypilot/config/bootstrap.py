"""Bootstrap configuration.

Runtime behaviour is configured in the database; this module only covers
what is needed to start: where the data lives, how to reach the DB, secrets
from the environment and a few service-level switches.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "easypypilot" / "bootstrap.yaml"
DEFAULT_ENV_FILE = Path.home() / ".config" / "easypypilot" / "env"
ENV_PREFIX = "EASYPYPILOT_"


def read_env_file(path: Path) -> dict[str, str]:
    """Parse a simple ``KEY=VALUE`` env file (comments and export are allowed)."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :]
        key, separator, value = line.partition("=")
        if not separator:
            continue
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


class Bootstrap(BaseSettings):
    """Startup settings: YAML file < environment variables."""

    model_config = SettingsConfigDict(env_prefix="EASYPYPILOT_", extra="ignore")

    home: Path = Field(default_factory=lambda: Path.home() / "easypypilot")
    db_path: Path | None = None
    locales_dir: Path | None = None
    log_level: str = "info"
    http_host: str = "127.0.0.1"
    http_port: int = 9101
    lang: str = "ru"

    # Secrets: never stored in the DB.
    yougile_token: SecretStr | None = None
    telegram_bot_token: SecretStr | None = None
    github_token: SecretStr | None = None
    gitlab_token: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None

    @property
    def database_path(self) -> Path:
        return self.db_path or self.home / "data" / "easypypilot.db"

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.database_path}"

    def ensure_dirs(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)

    @classmethod
    def load(cls, path: Path | None = None) -> Bootstrap:
        """Load settings with precedence: env vars > YAML > env file > defaults."""
        config_path = path or DEFAULT_CONFIG_PATH
        file_data: dict[str, Any] = {}
        if config_path.exists():
            raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
            if not isinstance(raw, dict):
                raise ValueError(f"Ожидался словарь в {config_path}")
            file_data = raw

        env_settings = cls()
        merged = env_settings.model_dump()

        env_file = Path(os.environ.get("EASYPYPILOT_ENV_FILE", str(DEFAULT_ENV_FILE)))
        for key, value in read_env_file(env_file).items():
            if key.startswith(ENV_PREFIX) and key not in os.environ:
                field = key[len(ENV_PREFIX) :].lower()
                if field in cls.model_fields:
                    merged[field] = value

        for key, value in file_data.items():
            if key not in cls.model_fields:
                continue
            if f"{ENV_PREFIX}{key.upper()}" in os.environ:
                continue  # environment wins
            merged[key] = value
        return cls.model_validate(merged)
