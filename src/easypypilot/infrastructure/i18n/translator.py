"""gettext-based translator with RU default and EN fallback.

The language is a runtime setting (``ui.language``) and can be overridden by
``--lang`` or ``EASYPYPILOT_LANG``. Technical identifiers (metric names, DB
fields, log events) are never translated.
"""

from __future__ import annotations

import gettext
import logging
from pathlib import Path

DEFAULT_LANGUAGE = "ru"
SUPPORTED_LANGUAGES = ("ru", "en")
DOMAIN = "easypypilot"

_log = logging.getLogger(__name__)


def normalize_language(language: str | None) -> str:
    if not language:
        return DEFAULT_LANGUAGE
    base = language.split("-")[0].lower()
    return base if base in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


def default_locales_dir() -> Path | None:
    """Locate the ``locales`` directory in a checkout or next to the package."""
    candidates = [
        Path.cwd() / "locales",
        Path(__file__).resolve().parents[4] / "locales",
        Path(__file__).resolve().parents[3] / "locales",
    ]
    for candidate in candidates:
        if (candidate / "ru" / "LC_MESSAGES" / f"{DOMAIN}.mo").exists() or (
            candidate / "ru" / "LC_MESSAGES" / f"{DOMAIN}.po"
        ).exists():
            return candidate
    return None


class Translator:
    def __init__(self, language: str | None = None, locales_dir: Path | None = None) -> None:
        self.language = normalize_language(language)
        self._locales_dir = locales_dir or default_locales_dir()
        self._catalogs: dict[str, gettext.NullTranslations] = {}

    def _catalog(self, language: str) -> gettext.NullTranslations:
        if language not in self._catalogs:
            catalog: gettext.NullTranslations
            if self._locales_dir is None:
                catalog = gettext.NullTranslations()
            else:
                try:
                    catalog = gettext.translation(
                        DOMAIN, localedir=str(self._locales_dir), languages=[language]
                    )
                except FileNotFoundError:
                    catalog = gettext.NullTranslations()
            self._catalogs[language] = catalog
        return self._catalogs[language]

    def _fallback_chain(self) -> list[str]:
        chain = [self.language]
        for language in (*SUPPORTED_LANGUAGES, DEFAULT_LANGUAGE):
            if language not in chain:
                chain.append(language)
        return chain

    def t(self, message_key: str, **params: object) -> str:
        """Translate ``message_key``; unknown keys fall back to the key itself."""
        for language in self._fallback_chain():
            message = self._catalog(language).gettext(message_key)
            if message != message_key:
                return message.format(**params) if params else message
        _log.warning("missing translation: %s", message_key)
        return message_key

    def n(self, singular_key: str, plural_key: str, n: int, **params: object) -> str:
        """Translate a plural message using the catalog's plural rules."""
        for language in self._fallback_chain():
            message = self._catalog(language).ngettext(singular_key, plural_key, n)
            if message != singular_key:
                return message.format(n=n, **params)
        _log.warning("missing plural translation: %s", singular_key)
        return singular_key
