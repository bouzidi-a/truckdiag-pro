"""Build the cautious human summary of a circuit test (stage 10).

The summary never states that a part is defective (CLAUDE.md wording rules, enforced by ``validate_safe_text`` on
the result). It reports what was measured against what was expected and proposes the next verification:
- **inconclusive** (a reading is missing): say which readings are still needed.
- **fail**: list the conclusions of the rules that matched; if a reading is out of range with no specific rule,
  fall back to a neutral "outside the expected range — recheck the measurement and wiring" line.
- **pass**: the template's "all within range" summary.
"""

from __future__ import annotations

from app.assistants.circuit.engine import FAIL, INCONCLUSIVE, CircuitEvaluation
from app.assistants.circuit.schema import CircuitTemplate
from app.services.wording import validate_safe_text

LIST_SEPARATOR = ", "
LINE_SEPARATOR = " "


def _name(template: CircuitTemplate, measurement_key: str, language: str) -> str:
    spec = template.measurement(measurement_key)
    if spec is None:
        return measurement_key
    return spec.name_fr if language == "fr" else spec.name_en


def _range_text(low: float | None, high: float | None, unit: str) -> str:
    if low is not None and high is not None:
        body = f"{low:g}–{high:g} {unit}"
    elif low is not None:
        body = f"≥ {low:g} {unit}"
    elif high is not None:
        body = f"≤ {high:g} {unit}"
    else:
        return ""
    return body.strip()


def build_summary(template: CircuitTemplate, evaluation: CircuitEvaluation, language: str = "en") -> str:
    fr = language == "fr"
    if evaluation.result == INCONCLUSIVE:
        names = LIST_SEPARATOR.join(_name(template, key, language) for key in evaluation.missing)
        lead = template.summary_incomplete_fr if fr else template.summary_incomplete_en
        needed = (f" Mesures encore nécessaires : {names}." if fr
                  else f" Readings still needed: {names}.") if names else ""
        text = lead + needed
    elif evaluation.result == FAIL:
        lines: list[str] = []
        matched = set(evaluation.matched_rules)
        for rule in template.rules:
            if rule.key in matched:
                lines.append(rule.conclusion_fr if fr else rule.conclusion_en)
        # Any out-of-range reading not explained by a specific rule → neutral fallback.
        explained = {template.rules_by_key()[k].measurement for k in matched} if matched else set()
        for step in evaluation.step_outcomes:
            if step.outcome == FAIL and step.measurement_key not in explained:
                name = step.name_fr if fr else step.name_en
                window = _range_text(step.expected_min, step.expected_max, step.unit)
                if fr:
                    lines.append(f"{name} hors de la plage attendue ({window}) : vérifiez la mesure et le câblage "
                                 "avant de remplacer une pièce.")
                else:
                    lines.append(f"{name} is outside the expected range ({window}): recheck the measurement and "
                                 "the wiring before replacing any part.")
        text = LINE_SEPARATOR.join(lines)
    else:
        text = template.summary_ok_fr if fr else template.summary_ok_en
    validate_safe_text(text)
    return text
