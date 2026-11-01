"""User-interface translations.

Format choice (stage 00): one flat JSON file per language in this folder (``en.json``, ``fr.json``), keys such as
``"tab.settings"``, values using ``{name}`` placeholders. JSON was chosen over Qt ``.ts`` files because it needs no
extra tools (lupdate/lrelease), the owner can edit it in any text editor, and tests can check that every key exists
in every language. Each file has a ``_meta`` block with the language's display name and text direction (``ltr`` or
``rtl``), so a right-to-left language such as Arabic can be added later by adding one file.

Rules: no user-visible text is hard-coded in the GUI; every key exists in every language (enforced by tests);
a key missing in the current language falls back to English with a logged warning.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

I18N_DIR = Path(__file__).resolve().parent
DEFAULT_LANGUAGE = "en"
META_KEY = "_meta"


def available_languages(directory: Path = I18N_DIR) -> list[str]:
    return sorted(p.stem for p in directory.glob("*.json"))


def load_catalog(language: str, directory: Path = I18N_DIR) -> dict[str, Any]:
    path = directory / f"{language}.json"
    if not path.exists():
        raise ValueError(f"Unsupported language: {language!r}")
    return json.loads(path.read_text(encoding="utf-8"))


class Translator:
    def __init__(self, language: str = DEFAULT_LANGUAGE, catalogs: dict[str, dict[str, Any]] | None = None) -> None:
        self._catalogs = catalogs if catalogs is not None else {
            lang: load_catalog(lang) for lang in available_languages()
        }
        if DEFAULT_LANGUAGE not in self._catalogs:
            raise ValueError("The English catalog is required as fallback")
        self.language = DEFAULT_LANGUAGE
        self.set_language(language)

    @property
    def languages(self) -> list[str]:
        return sorted(self._catalogs)

    def set_language(self, language: str) -> None:
        if language not in self._catalogs:
            raise ValueError(f"Unsupported language: {language!r}")
        self.language = language

    def meta(self, language: str | None = None) -> dict[str, str]:
        return dict(self._catalogs[language or self.language].get(META_KEY, {}))

    @property
    def direction(self) -> str:
        return self.meta().get("direction", "ltr")

    def has(self, key: str) -> bool:
        """True if ``key`` exists in English (the reference catalog)."""
        return key in self._catalogs[DEFAULT_LANGUAGE]

    def tr(self, key: str, **kwargs: Any) -> str:
        text = self._catalogs[self.language].get(key)
        if text is None:
            fallback = self._catalogs[DEFAULT_LANGUAGE].get(key)
            if fallback is None:
                log.warning("Missing translation key %r", key)
                return key
            log.warning("Missing %s translation for %r; using English", self.language, key)
            text = fallback
        return text.format(**kwargs) if kwargs else text


_translator: Translator | None = None


def translator() -> Translator:
    global _translator
    if _translator is None:
        _translator = Translator()
    return _translator


def set_language(language: str) -> None:
    translator().set_language(language)


def current_language() -> str:
    return translator().language


def tr(key: str, **kwargs: Any) -> str:
    return translator().tr(key, **kwargs)


def tr_lang(language: str, key: str, **kwargs: Any) -> str:
    """Translation in a given language (services that build texts for a chosen language, e.g. fault records)."""
    t = translator()
    if language not in t.languages:
        raise ValueError(f"Unsupported language: {language!r}")
    previous = t.language
    t.language = language
    try:
        return t.tr(key, **kwargs)
    finally:
        t.language = previous


def tr_or(key: str, fallback: str, **kwargs: Any) -> str:
    """Translation of ``key`` if it exists, else ``fallback`` (e.g. a name typed by the user)."""
    return translator().tr(key, **kwargs) if translator().has(key) else fallback
