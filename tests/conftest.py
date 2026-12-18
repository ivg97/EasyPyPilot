"""Shared test setup: compile translation catalogs once per session."""

from __future__ import annotations

from pathlib import Path

import pytest
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po

from easypypilot.infrastructure.storage.db import Database

ROOT = Path(__file__).resolve().parents[1]
LOCALES = ROOT / "locales"


@pytest.fixture
def database(tmp_path: Path):
    """A temporary SQLite database with the full schema."""
    db = Database.from_path(tmp_path / "easypypilot.db")
    db.create_all()
    yield db
    db.dispose()


@pytest.fixture(scope="session", autouse=True)
def compile_catalogs() -> None:
    for po_path in LOCALES.glob("*/LC_MESSAGES/easypypilot.po"):
        with po_path.open("rb") as handle:
            catalog = read_po(handle)
        with po_path.with_suffix(".mo").open("wb") as handle:
            write_mo(handle, catalog)
