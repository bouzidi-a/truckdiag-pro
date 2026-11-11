"""Brake-chamber stroke and slack-adjuster records (stage 11). Pure evaluation against the limits.

A measured stroke over the chamber-type limit, or a free stroke over the slack limit, is a **fail** (something to
check and adjust) — never a statement that a part is defective. An unknown chamber type or a missing reading is
**inconclusive**.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from app.assistants.air_brake.limits import AirBrakeLimits

PASS = "pass"
FAIL = "fail"
INCONCLUSIVE = "inconclusive"


class Side(StrEnum):
    LEFT = "left"
    RIGHT = "right"


class SlackType(StrEnum):
    AUTOMATIC = "automatic"
    MANUAL = "manual"


@dataclass(frozen=True)
class WheelRecord:
    axle: int
    side: Side
    chamber_type: str
    stroke_mm: float | None
    slack_type: SlackType
    free_stroke_mm: float | None
    result: str


def evaluate_stroke(stroke_mm: float | None, chamber_type: str, limits: AirBrakeLimits) -> str:
    chamber = limits.chamber(chamber_type)
    if stroke_mm is None or chamber is None:
        return INCONCLUSIVE
    return FAIL if stroke_mm > chamber.max_stroke_mm.value else PASS


def evaluate_slack(free_stroke_mm: float | None, limits: AirBrakeLimits) -> str:
    if free_stroke_mm is None:
        return INCONCLUSIVE
    return FAIL if free_stroke_mm > limits.slack_free_stroke_mm.value else PASS


def wheel_result(stroke_outcome: str, slack_outcome: str) -> str:
    """Overall result for a wheel: fail if either fails, pass if both pass, else inconclusive."""
    outcomes = (stroke_outcome, slack_outcome)
    if FAIL in outcomes:
        return FAIL
    if all(o == PASS for o in outcomes):
        return PASS
    return INCONCLUSIVE
