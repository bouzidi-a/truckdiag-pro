"""Pressure units for the air/brake assistant (stage 11).

Canonical pressure is **kPa** (the unit the AIR1 signals decode to, stage 06). The user works in the unit chosen
in Settings — bar, kPa or psi (owner decision 2026-11-11) — so values are converted only at the edges. Stroke is
always millimetres.
"""

from __future__ import annotations

from enum import StrEnum

KPA_PER_BAR = 100.0
KPA_PER_PSI = 6.894757293168361


class PressureUnit(StrEnum):
    BAR = "bar"
    KPA = "kPa"
    PSI = "psi"


_FACTOR = {PressureUnit.BAR: KPA_PER_BAR, PressureUnit.KPA: 1.0, PressureUnit.PSI: KPA_PER_PSI}


def to_kpa(value: float, unit: PressureUnit) -> float:
    return value * _FACTOR[unit]


def from_kpa(value_kpa: float, unit: PressureUnit) -> float:
    return value_kpa / _FACTOR[unit]


def unit_label(unit: PressureUnit) -> str:
    return unit.value


def format_pressure(value_kpa: float | None, unit: PressureUnit, decimals: int = 1) -> str:
    if value_kpa is None:
        return "—"
    return f"{from_kpa(value_kpa, unit):.{decimals}f} {unit.value}"
