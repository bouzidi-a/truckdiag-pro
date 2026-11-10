"""VIN handling (stage 08). A VIN is 17 characters, letters (no I, O, Q) and digits.

North American VINs carry a check digit in position 9 (ISO 3779 / 49 CFR 565); many European VINs do not, so a
check-digit mismatch is a **warning**, never a reason to reject the VIN (owner note in the stage prompt).
"""

from __future__ import annotations

from dataclasses import dataclass

VIN_LENGTH = 17
ALLOWED = set("ABCDEFGHJKLMNPRSTUVWXYZ0123456789")  # no I, O, Q
_TRANSLIT = {**{str(d): d for d in range(10)},
             "A": 1, "B": 2, "C": 3, "D": 4, "E": 5, "F": 6, "G": 7, "H": 8,
             "J": 1, "K": 2, "L": 3, "M": 4, "N": 5, "P": 7, "R": 9,
             "S": 2, "T": 3, "U": 4, "V": 5, "W": 6, "X": 7, "Y": 8, "Z": 9}
_WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)


@dataclass(frozen=True)
class VinCheck:
    vin: str
    valid_format: bool
    check_digit_ok: bool | None  # None: not a North American VIN (no check digit expected)
    errors: tuple[str, ...]  # translation keys of hard format problems
    warnings: tuple[str, ...]  # translation keys of non-blocking issues

    @property
    def acceptable(self) -> bool:
        """A VIN with the right format is accepted even if the check digit does not match (EU VINs)."""
        return self.valid_format


def normalize_vin(raw: str) -> str:
    return "".join(raw.upper().split()).replace("*", "")


def check_digit(vin: str) -> str:
    total = sum(_TRANSLIT[c] * w for c, w in zip(vin, _WEIGHTS, strict=True))
    remainder = total % 11
    return "X" if remainder == 10 else str(remainder)


def validate_vin(raw: str) -> VinCheck:
    vin = normalize_vin(raw)
    errors: list[str] = []
    warnings: list[str] = []
    if len(vin) != VIN_LENGTH:
        errors.append("vin.error.length")
    bad = sorted(set(vin) - ALLOWED)
    if bad:
        errors.append("vin.error.chars")
    valid_format = not errors
    check_ok: bool | None = None
    if valid_format:
        # North American VINs (WMI region 1–5) use the check digit; others usually do not.
        if vin[0] in "12345":
            check_ok = vin[8] == check_digit(vin)
            if not check_ok:
                warnings.append("vin.warn.check_digit")
    return VinCheck(vin, valid_format, check_ok, tuple(errors), tuple(warnings))
