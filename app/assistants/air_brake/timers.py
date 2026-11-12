"""Air-pressure timers and their pass/fail logic (stage 11). Pure and clock-injectable.

Build-up: the time for the pressure to rise from one value to another, from timed samples (live or manual marks).
Leak-down: the pressure drop over a measured window, compared against the allowed drop for that window. All
pressures are in kPa, times in seconds. A missing reading is **inconclusive**, never a pass.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

PASS = "pass"
FAIL = "fail"
INCONCLUSIVE = "inconclusive"

# A pressure mark: (time in seconds since the start, pressure in kPa).
Mark = tuple[float, float]


class Stopwatch:
    """Elapsed-time helper for the GUI (start / stop / read), clock-injectable for tests."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._started: float | None = None
        self._stopped: float | None = None

    def start(self) -> None:
        self._started = self._clock()
        self._stopped = None

    def stop(self) -> float:
        if self._started is None:
            return 0.0
        self._stopped = self._clock()
        return self.elapsed

    @property
    def running(self) -> bool:
        return self._started is not None and self._stopped is None

    @property
    def elapsed(self) -> float:
        if self._started is None:
            return 0.0
        end = self._stopped if self._stopped is not None else self._clock()
        return max(0.0, end - self._started)


def build_up_seconds(marks: Sequence[Mark], from_kpa: float, to_kpa: float) -> float | None:
    """Time between first reaching ``from_kpa`` and first reaching ``to_kpa`` (None if not both reached)."""
    ordered = sorted(marks)
    t_from = next((t for t, p in ordered if p >= from_kpa), None)
    if t_from is None:
        return None
    t_to = next((t for t, p in ordered if t >= t_from and p >= to_kpa), None)
    if t_to is None:
        return None
    return max(0.0, t_to - t_from)


def evaluate_build_up(seconds: float | None, max_seconds: float) -> str:
    if seconds is None:
        return INCONCLUSIVE
    return PASS if seconds <= max_seconds else FAIL


@dataclass(frozen=True)
class LeakDownResult:
    drop_kpa: float | None
    rate_kpa_per_min: float | None
    allowed_drop_kpa: float | None
    outcome: str


def leak_down(start_kpa: float | None, end_kpa: float | None, seconds: float,
              max_drop_kpa: float, window_seconds: float) -> LeakDownResult:
    """Drop over ``seconds`` vs the allowed drop scaled to that time (allowed = max_drop · seconds / window)."""
    if start_kpa is None or end_kpa is None or seconds <= 0:
        return LeakDownResult(None, None, None, INCONCLUSIVE)
    drop = start_kpa - end_kpa
    rate = drop / (seconds / 60.0)
    allowed = max_drop_kpa * (seconds / window_seconds) if window_seconds > 0 else max_drop_kpa
    outcome = PASS if drop <= allowed else FAIL
    return LeakDownResult(drop, rate, allowed, outcome)
