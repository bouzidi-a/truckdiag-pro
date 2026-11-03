"""Staleness and signal quality rules (stage 06). Pure functions: easy to test with a fake clock.

A value is **stale** when it was received once but not for longer than its timeout:
``timeout = max(global stale timeout (Settings), STALE_FACTOR × expected period)``. A stale value is never shown
as current. A value that was never received is **missing** (shown as "—" with the reason).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

STALE_FACTOR = 3.0
QUALITY_WINDOW_S = 10.0


def timeout_for(expected_period_s: float, global_timeout_s: float, factor: float = STALE_FACTOR) -> float:
    return max(global_timeout_s, factor * expected_period_s)


def is_stale(last_seen: float, now: float, timeout_s: float) -> bool:
    return now - last_seen > timeout_s


@dataclass(frozen=True)
class Quality:
    rate_hz: float  # updates per second over the window
    expected_hz: float
    bad_percent: float  # error / not-available share of updates in the window
    max_gap_s: float  # longest gap between updates in the window (including up to now)
    updates: int

    @property
    def rate_ratio(self) -> float:
        return self.rate_hz / self.expected_hz if self.expected_hz else 0.0


def quality(
    times: Sequence[float],
    bad: Sequence[bool],
    expected_period_s: float,
    now: float,
    window_s: float = QUALITY_WINDOW_S,
) -> Quality:
    """Quality over the last ``window_s`` seconds. ``times`` ascending, ``bad[i]`` true for error / n/a."""
    start = now - window_s
    pairs = [(t, b) for t, b in zip(times, bad, strict=True) if t >= start]
    expected = 1.0 / expected_period_s
    if not pairs:
        gap = now - times[-1] if times else window_s
        return Quality(0.0, expected, 0.0, gap, 0)
    stamps = [t for t, _ in pairs]
    gaps = [b - a for a, b in zip(stamps, stamps[1:], strict=False)] + [now - stamps[-1]]
    span = min(window_s, now - stamps[0]) if len(stamps) > 1 else window_s
    rate = len(stamps) / span if span > 0 else 0.0
    bad_share = 100.0 * sum(1 for _, b in pairs if b) / len(pairs)
    return Quality(rate, expected, bad_share, max(gaps), len(pairs))
