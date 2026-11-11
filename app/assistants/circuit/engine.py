"""Circuit-test rule engine (stage 10): measurements → per-step outcomes and a cautious interpretation.

Pure and side-effect free (no database, no Qt): given a template and the values the technician entered, it decides
pass / fail / inconclusive per measurement and which interpretation rules match. Persisting the result and building
the human summary are done elsewhere (``circuit_service`` and ``summary``). A missing reading is **inconclusive**,
never a pass — the app never fills in a value it was not given.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.assistants.circuit.schema import CircuitTemplate, Condition, MeasurementSpec

PASS = "pass"
FAIL = "fail"
INCONCLUSIVE = "inconclusive"


def outcome_for_range(value: float | None, low: float | None, high: float | None) -> str:
    """pass / fail / inconclusive for a value against an expected range (a missing reading is inconclusive)."""
    if value is None or (low is None and high is None):
        return INCONCLUSIVE
    if (low is not None and value < low) or (high is not None and value > high):
        return FAIL
    return PASS


def condition_matches(condition: Condition, value: float | None, spec: MeasurementSpec) -> bool:
    low, high = spec.expected.value.min, spec.expected.value.max
    if condition is Condition.MISSING:
        return value is None
    if value is None:
        return False
    below = low is not None and value < low
    above = high is not None and value > high
    if condition is Condition.BELOW_MIN:
        return below
    if condition is Condition.ABOVE_MAX:
        return above
    if condition is Condition.OUT_OF_RANGE:
        return below or above
    if condition is Condition.WITHIN_RANGE:
        return not below and not above
    return False


@dataclass(frozen=True)
class StepOutcome:
    step_key: str
    measurement_key: str
    name_en: str
    name_fr: str
    value: float | None
    unit: str
    expected_min: float | None
    expected_max: float | None
    outcome: str  # pass / fail / inconclusive


@dataclass(frozen=True)
class CircuitEvaluation:
    template_key: str
    step_outcomes: tuple[StepOutcome, ...]
    matched_rules: tuple[str, ...]  # rule keys whose condition matched, in template order
    missing: tuple[str, ...]  # measurement keys with no reading
    result: str  # pass / fail / inconclusive

    def outcome(self, measurement_key: str) -> str | None:
        return next((s.outcome for s in self.step_outcomes if s.measurement_key == measurement_key), None)


def evaluate(template: CircuitTemplate, measured: Mapping[str, float | None]) -> CircuitEvaluation:
    """Evaluate the readings in ``measured`` (keyed by measurement key) against ``template``."""
    step_outcomes: list[StepOutcome] = []
    missing: list[str] = []
    for step in template.steps:
        spec = step.measurement
        if spec is None:
            continue
        value = measured.get(spec.key)
        low, high = spec.expected.value.min, spec.expected.value.max
        outcome = outcome_for_range(value, low, high)
        if value is None:
            missing.append(spec.key)
        step_outcomes.append(StepOutcome(step.key, spec.key, spec.name_en, spec.name_fr, value, spec.unit,
                                         low, high, outcome))

    matched: list[str] = []
    for rule in template.rules:
        spec = template.measurement(rule.measurement)
        if spec is None:
            continue
        if condition_matches(rule.condition, measured.get(spec.key), spec):
            matched.append(rule.key)

    if missing:
        result = INCONCLUSIVE
    elif any(s.outcome == FAIL for s in step_outcomes):
        result = FAIL
    else:
        result = PASS
    return CircuitEvaluation(template.key, tuple(step_outcomes), tuple(matched), tuple(missing), result)
