import logging
import re
import string

import pytest

from app import i18n
from app.i18n import META_KEY, Translator, available_languages, load_catalog

LANGUAGES = available_languages()


def _keys(language: str) -> set[str]:
    return {k for k in load_catalog(language) if k != META_KEY}


def _placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_english_and_french_present():
    assert {"en", "fr"} <= set(LANGUAGES)


@pytest.mark.parametrize("language", [lang for lang in LANGUAGES if lang != "en"])
def test_same_keys_as_english(language):
    english, other = _keys("en"), _keys(language)
    assert sorted(english - other) == [], f"missing in {language}"
    assert sorted(other - english) == [], f"only in {language}, missing in en"


@pytest.mark.parametrize("language", LANGUAGES)
def test_values_non_empty_and_placeholders_match(language):
    english = load_catalog("en")
    catalog = load_catalog(language)
    assert catalog[META_KEY]["direction"] in ("ltr", "rtl")
    assert catalog[META_KEY]["name"]
    for key, value in catalog.items():
        if key == META_KEY:
            continue
        assert isinstance(value, str) and value.strip(), key
        assert _placeholders(value) == _placeholders(english[key]), key


def test_tr_formats_and_switches_language():
    assert i18n.tr("tab.settings") == "Settings"
    assert i18n.tr("placeholder.coming", stage="06") == "This screen will be built in stage 06."
    i18n.set_language("fr")
    assert i18n.current_language() == "fr"
    assert i18n.tr("tab.settings") == "Paramètres"
    assert i18n.tr("connection.statistics.tx_rx", tx=3, rx=7) == "Émission 3 / Réception 7"


def test_fallback_to_english_with_warning(caplog):
    translator = Translator(
        "fr",
        catalogs={"en": {"only.en": "Hello {name}"}, "fr": {}},
    )
    with caplog.at_level(logging.WARNING):
        assert translator.tr("only.en", name="Ali") == "Hello Ali"
    assert "only.en" in caplog.text


def test_unknown_key_returns_key_with_warning(caplog):
    with caplog.at_level(logging.WARNING):
        assert i18n.tr("no.such.key") == "no.such.key"
    assert "no.such.key" in caplog.text


def test_unsupported_language_rejected():
    with pytest.raises(ValueError):
        i18n.set_language("de")
    with pytest.raises(ValueError):
        Translator(catalogs={"fr": {}})


def test_right_to_left_language_supported():
    translator = Translator("ar", catalogs={"en": {"k": "v"}, "ar": {META_KEY: {"name": "ar", "direction": "rtl"}}})
    assert translator.direction == "rtl"


def test_gui_has_no_hard_coded_visible_strings():
    """Widgets get text only through tr(): no string literals passed to setText/setTitle/addTab etc."""
    from app.core.paths import project_root

    pattern = re.compile(r"\.(setText|setTitle|setWindowTitle|setToolTip|setPlaceholderText|addMenu|addTab)\(\s*['\"]")
    offenders = []
    for path in (project_root() / "app" / "gui").rglob("*.py"):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line) and not re.search(r"\(\s*(['\"])\1", line):  # empty "" is allowed
                offenders.append(f"{path.name}:{number}: {line.strip()}")
    assert offenders == []
