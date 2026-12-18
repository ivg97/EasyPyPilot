from __future__ import annotations

from pathlib import Path

from babel.messages.pofile import read_po

from easypypilot.infrastructure.i18n.translator import Translator, normalize_language

LOCALES = Path(__file__).resolve().parents[2] / "locales"


def catalog_ids(path: Path) -> set[str]:
    with path.open("rb") as handle:
        catalog = read_po(handle)
    result: set[str] = set()
    for message in catalog:
        if not message.id:
            continue
        if isinstance(message.id, tuple):
            result.add(message.id[0])
        else:
            result.add(message.id)
    return result


def test_catalogs_have_same_keys() -> None:
    ru = catalog_ids(LOCALES / "ru" / "LC_MESSAGES" / "easypypilot.po")
    en = catalog_ids(LOCALES / "en" / "LC_MESSAGES" / "easypypilot.po")
    assert ru == en


def test_russian_plural_forms() -> None:
    tr = Translator("ru", locales_dir=LOCALES)
    key, plural = "cli.doctor.checks_passed", "cli.doctor.checks_passed.plural"
    assert tr.n(key, plural, 1) == "1 проверка пройдена"
    assert tr.n(key, plural, 2) == "2 проверки пройдены"
    assert tr.n(key, plural, 5) == "5 проверок пройдено"


def test_english_switch() -> None:
    tr = Translator("en", locales_dir=LOCALES)
    assert tr.t("cli.doctor.title") == "EasyPyPilot environment check"
    assert tr.n("cli.doctor.checks_passed", "cli.doctor.checks_passed.plural", 3) == (
        "3 checks passed"
    )


def test_unknown_key_falls_back_to_key() -> None:
    tr = Translator("ru", locales_dir=LOCALES)
    assert tr.t("no.such.key") == "no.such.key"


def test_language_normalization() -> None:
    assert normalize_language("en-US") == "en"
    assert normalize_language("ru") == "ru"
    assert normalize_language("de") == "ru"
    assert normalize_language(None) == "ru"
