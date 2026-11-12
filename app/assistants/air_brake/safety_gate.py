"""Air/brake safety gate (stage 11).

No air/brake procedure may run until the session's safety checklist has been confirmed. The confirmation is tied
to the diagnostic session **and** its vehicle, and expires after 30 minutes or when the vehicle changes — then it
must be re-confirmed (spec §9, CLAUDE.md). The fixed warning text is shown through i18n key ``air_brake.warning``
and can never be disabled. Pure and clock-injectable so the expiry is testable with a fake clock.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Checklist items (i18n keys). All must be confirmed before any procedure opens.
CHECKLIST_ITEMS: tuple[str, ...] = (
    "air_brake.check.level_ground",
    "air_brake.check.wheels_chocked",
    "air_brake.check.parking_brake_rule",
    "air_brake.check.ignition_state",
    "air_brake.check.no_one_under",
    "air_brake.check.not_on_air_suspension",
    "air_brake.check.stands_in_place",
)

#: The confirmation is valid for this long before it must be renewed.
EXPIRY_S = 30 * 60


@dataclass(frozen=True)
class GateState:
    session_id: int
    vehicle_id: int | None
    confirmed_at: float  # monotonic seconds


class SafetyGate:
    """Tracks the confirmed safety checklist per session; a procedure may run only while the gate is open."""

    def __init__(self) -> None:
        self._state: GateState | None = None

    def confirm(self, session_id: int, vehicle_id: int | None, now: float) -> GateState:
        self._state = GateState(session_id, vehicle_id, now)
        return self._state

    def clear(self) -> None:
        self._state = None

    def remaining_s(self, session_id: int, vehicle_id: int | None, now: float) -> float:
        state = self._state
        if state is None or state.session_id != session_id or state.vehicle_id != vehicle_id:
            return 0.0
        return max(0.0, EXPIRY_S - (now - state.confirmed_at))

    def is_open(self, session_id: int, vehicle_id: int | None, now: float) -> bool:
        return self.remaining_s(session_id, vehicle_id, now) > 0.0
