import pytest
import yaml

from app.services.knowledge_base import SEED_DIR
from app.services.wording import BANNED_PHRASES, legacy_label, unsafe_phrases, validate_safe_text


def _all_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _all_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _all_strings(item)


def test_all_seed_text_uses_safe_wording():
    texts = []
    for path in SEED_DIR.glob("*fmi*.yaml"):
        texts.extend(_all_strings(yaml.safe_load(path.read_text(encoding="utf-8"))))
    for name in ("spn_starter.yaml", "guidance_starter.yaml"):
        texts.extend(_all_strings(yaml.safe_load((SEED_DIR / name).read_text(encoding="utf-8"))))
    validate_safe_text(texts)


@pytest.mark.parametrize("phrase", BANNED_PHRASES)
def test_banned_phrases_are_detected_case_insensitively(phrase):
    assert unsafe_phrases(f"Prefix {phrase.upper()} suffix")
    with pytest.raises(ValueError):
        validate_safe_text(phrase)


def test_legacy_warning_is_bilingual():
    assert legacy_label(True, "en") == "legacy format — requires verification"
    assert legacy_label(True, "fr") == "format historique — vérification requise"
    assert legacy_label(False) is None
