"""Cautious summaries for the air/brake assistant (stage 11).

No summary states that a part is defective (CLAUDE.md wording rules, enforced by ``validate_safe_text``). It
reports what was measured against the (owner-verifiable) limit and proposes the next step — a leak check, a
compressor/governor check, a brake adjustment and re-measure. Pressures are formatted in the chosen unit.
"""

from __future__ import annotations

from app.assistants.air_brake.timers import FAIL, INCONCLUSIVE, LeakDownResult, PASS
from app.assistants.air_brake.units import PressureUnit, format_pressure
from app.services.wording import validate_safe_text


def _fmt(value_kpa: float | None, unit: PressureUnit) -> str:
    return format_pressure(value_kpa, unit)


def build_up_summary(outcome: str, seconds: float | None, from_kpa: float, to_kpa: float,
                     max_seconds: float, unit: PressureUnit, language: str = "en") -> str:
    fr = language == "fr"
    window = f"{_fmt(from_kpa, unit)} → {_fmt(to_kpa, unit)}"
    if outcome == INCONCLUSIVE:
        text = (f"Montée {window} non mesurée : relancez le test et notez le temps."
                if fr else f"Build-up {window} not measured: run the test again and note the time.")
    elif outcome == FAIL:
        text = (f"La pression met {seconds:.0f} s pour monter {window}, plus que la limite de {max_seconds:.0f} s : "
                "contrôlez le compresseur, le régulateur/déchargeur, le dessiccateur et cherchez des fuites."
                if fr else
                f"The pressure takes {seconds:.0f} s to build {window}, longer than the {max_seconds:.0f} s limit: "
                "check the compressor, governor/unloader and air dryer and look for leaks.")
    else:
        text = (f"La montée {window} en {seconds:.0f} s est dans la limite de {max_seconds:.0f} s."
                if fr else f"The build-up {window} in {seconds:.0f} s is within the {max_seconds:.0f} s limit.")
    validate_safe_text(text)
    return text


def leak_down_summary(result: LeakDownResult, applied: bool, seconds: float, unit: PressureUnit,
                      language: str = "en") -> str:
    fr = language == "fr"
    variant = ("freins appliqués" if applied else "freins relâchés") if fr else \
        ("brakes applied" if applied else "brakes released")
    if result.outcome == INCONCLUSIVE:
        text = (f"Test de fuite ({variant}) non mesuré : notez la pression de départ et d'arrivée et la durée."
                if fr else
                f"Leak-down test ({variant}) not measured: note the start and end pressure and the time.")
    elif result.outcome == FAIL:
        drop = _fmt(result.drop_kpa, unit)
        allowed = _fmt(result.allowed_drop_kpa, unit)
        text = (f"La chute de {drop} sur {seconds:.0f} s ({variant}) dépasse la limite de {allowed} : "
                "recherchez les fuites (raccords, chambres, valves) moteur arrêté."
                if fr else
                f"The drop of {drop} over {seconds:.0f} s ({variant}) exceeds the {allowed} limit: "
                "look for leaks (fittings, chambers, valves) with the engine off.")
    else:
        drop = _fmt(result.drop_kpa, unit)
        text = (f"La chute de {drop} sur {seconds:.0f} s ({variant}) est dans la limite."
                if fr else f"The drop of {drop} over {seconds:.0f} s ({variant}) is within the limit.")
    validate_safe_text(text)
    return text


def wheel_records_summary(total: int, failed: int, inconclusive: int, language: str = "en") -> str:
    fr = language == "fr"
    if failed:
        text = (f"{failed} position(s) sur {total} dépassent la limite de course : ajustez le frein et "
                "re-mesurez avant de remettre le véhicule en service."
                if fr else
                f"{failed} of {total} positions exceed the stroke limit: adjust the brake and re-measure before "
                "returning the vehicle to service.")
    elif inconclusive:
        text = (f"{inconclusive} position(s) sur {total} sans verdict : complétez le type de chambre et la mesure."
                if fr else
                f"{inconclusive} of {total} positions have no verdict: complete the chamber type and the reading.")
    else:
        text = (f"Les {total} position(s) mesurées sont dans les limites."
                if fr else f"All {total} measured positions are within the limits.")
    validate_safe_text(text)
    return text
