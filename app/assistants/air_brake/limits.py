"""Air/brake limits schema and loader (stage 11).

The limits (build-up time, leak-down rate, governor cut-in/out window, brake-chamber stroke limits, slack free
stroke) ship as **typical workshop values marked ``requires_oem_verification``** (owner decision 2026-11-11). They
are data (safe YAML), validated with Pydantic, every value carrying a ``source`` and a ``verification`` state so
nothing is presented as confirmed OEM/legal data. The owner corrects them with a recorded source (owner check #2).
Pressures are in kPa, times in seconds, stroke in millimetres.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.profiles.schema import Sourced, Verification

LIMITS_FILE = Path(__file__).resolve().parent / "limits.yaml"

__all__ = ["Verification", "Sourced", "AirBrakeLimits", "LimitsError", "load_limits", "limits_file"]


class LimitsError(ValueError):
    """The limits file is invalid; the message names the location and the problem."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PressureWindow(_Model):
    min_kpa: float | None = None
    max_kpa: float | None = None
    nominal_kpa: float | None = None


class BuildUp(_Model):
    from_kpa: Sourced[float]
    to_kpa: Sourced[float]
    max_seconds: Sourced[float]


class LeakDownVariant(_Model):
    max_drop_kpa: Sourced[float]  # allowed pressure drop over ``window_seconds``
    window_seconds: Sourced[float]


class LeakDown(_Model):
    service_released: LeakDownVariant
    service_applied: LeakDownVariant


class Governor(_Model):
    cut_out: Sourced[PressureWindow]
    cut_in: Sourced[PressureWindow]


class ChamberLimit(_Model):
    label: str = Field(min_length=1)  # e.g. "Type 20", "Type 30 long-stroke"
    max_stroke_mm: Sourced[float]


class AirBrakeLimits(_Model):
    schema_version: int = Field(ge=1)
    build_up: BuildUp
    leak_down: LeakDown
    governor: Governor
    chambers: dict[str, ChamberLimit]
    slack_free_stroke_mm: Sourced[float]

    def chamber(self, chamber_type: str) -> ChamberLimit | None:
        return self.chambers.get(chamber_type)

    def sourced_facts(self) -> list[Sourced]:
        facts: list[Sourced] = [
            self.build_up.from_kpa, self.build_up.to_kpa, self.build_up.max_seconds,
            self.leak_down.service_released.max_drop_kpa, self.leak_down.service_released.window_seconds,
            self.leak_down.service_applied.max_drop_kpa, self.leak_down.service_applied.window_seconds,
            self.governor.cut_out, self.governor.cut_in, self.slack_free_stroke_mm,
        ]
        facts += [c.max_stroke_mm for c in self.chambers.values()]
        return facts


def limits_file() -> Path:
    return LIMITS_FILE


def load_limits(path: Path | None = None) -> AirBrakeLimits:
    path = path or LIMITS_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise LimitsError(f"{path.name}: cannot read the file — {exc}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise LimitsError(f"{path.name}: not valid YAML — {exc}") from exc
    try:
        return AirBrakeLimits.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        location = " → ".join(str(p) for p in first["loc"]) or "(root)"
        raise LimitsError(f"{path.name}: {location}: {first['msg']}") from exc
