"""Central safety wording rules for fault explanations."""

from __future__ import annotations

from collections.abc import Iterable

from app.i18n import tr_lang

BANNED_PHRASES = (
    "is defective",
    "is faulty",
    "replace the",
    "must be replaced",
    "est défectueux",
    "est défectueuse",
    "est en panne",
    "remplacer le",
    "remplacer la",
    "doit être remplacé",
    "doit être remplacée",
)



def unsafe_phrases(text: str) -> tuple[str, ...]:
    folded = text.casefold()
    return tuple(phrase for phrase in BANNED_PHRASES if phrase.casefold() in folded)


def validate_safe_text(texts: str | Iterable[str]) -> None:
    values = (texts,) if isinstance(texts, str) else texts
    found = sorted({phrase for text in values for phrase in unsafe_phrases(text)})
    if found:
        raise ValueError(f"Unsafe diagnostic wording: {', '.join(found)}")


def generic_failure_description(fmi_name: str, language: str = "en") -> str:
    text = tr_lang(language, "fault.generic_description", fmi=fmi_name)
    validate_safe_text(text)
    return text


def verification_label(status: str, language: str = "en") -> str | None:
    return tr_lang(language, "fault.requires_oem") if status == "requires_oem_verification" else None


def legacy_label(legacy: bool, language: str = "en") -> str | None:
    return tr_lang(language, "fault.legacy") if legacy else None
