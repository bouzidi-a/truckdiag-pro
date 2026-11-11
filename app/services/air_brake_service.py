"""Air-system and brake assistant service (stage 11).

Guards every procedure behind the session safety gate, reads live circuit pressures where the truck broadcasts
them (AIR1, stage 06), evaluates build-up / leak-down / brake-chamber stroke against the owner-verifiable limits,
and records each run into the session (a test step + measurements) plus an ``air_brake_tests`` or
``brake_wheel_records`` row. Readings only — nothing is ever sent to a brake/air ECU (CLAUDE.md §11). Every action
is audited with the session id.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select

from app.assistants.air_brake.limits import AirBrakeLimits, load_limits
from app.assistants.air_brake.procedures import LEAK_DOWN_VARIANTS, RECORDED, ProcedureType
from app.assistants.air_brake.records import (
    Side,
    SlackType,
    WheelRecord,
    evaluate_slack,
    evaluate_stroke,
    wheel_result,
)
from app.assistants.air_brake.safety_gate import CHECKLIST_ITEMS, SafetyGate
from app.assistants.air_brake.summary import build_up_summary, leak_down_summary
from app.assistants.air_brake.timers import Mark, build_up_seconds, evaluate_build_up, leak_down
from app.assistants.air_brake.units import PressureUnit
from app.models import AirBrakeTest, BrakeWheelRecord
from app.services.audit import AuditCategory, AuditService
from app.services.connection import ConnectionManager
from app.services.db import Database
from app.services.live_decoder import LiveDataHub
from app.services.session_service import SessionError, SessionService

CIRCUIT_SIGNALS = {1: "air_pressure", 2: "air_pressure_2"}


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class AirBrakeError(ValueError):
    """Invalid air/brake operation."""


class SafetyGateError(AirBrakeError):
    """A procedure was attempted before the safety checklist was confirmed (or it has expired)."""


@dataclass(frozen=True)
class AirBrakeRunResult:
    air_brake_test_id: int
    type: str
    result: str
    summary: str


class AirBrakeService:
    def __init__(
        self,
        db: Database,
        audit: AuditService,
        sessions: SessionService,
        connection: ConnectionManager,
        limits: AirBrakeLimits | None = None,
        hub: LiveDataHub | None = None,
        clock: Callable[[], float] = time.monotonic,
        utc_clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._db = db
        self._audit = audit
        self._sessions = sessions
        self._hub = hub if hub is not None else LiveDataHub(connection)
        self.limits = limits or load_limits()
        self.gate = SafetyGate()
        self._clock = clock
        self._utc = utc_clock

    # --- safety gate ---

    @property
    def checklist_items(self) -> tuple[str, ...]:
        return CHECKLIST_ITEMS

    def _vehicle_id(self, session_id: int) -> int | None:
        return self._sessions.get_session(session_id).vehicle_id

    def confirm_safety(self, session_id: int) -> None:
        data = self._sessions.get_session(session_id)  # raises SessionError if unknown
        if not data.is_open:
            raise AirBrakeError("This session is closed")
        self.gate.confirm(session_id, data.vehicle_id, self._clock())
        self._audit.record(AuditCategory.SAFETY, "air_brake_safety_confirmed",
                           {"session_id": session_id, "items": list(CHECKLIST_ITEMS)}, session_id)

    def safety_open(self, session_id: int) -> bool:
        try:
            vehicle_id = self._vehicle_id(session_id)
        except SessionError:
            return False
        return self.gate.is_open(session_id, vehicle_id, self._clock())

    def safety_remaining_s(self, session_id: int) -> float:
        try:
            vehicle_id = self._vehicle_id(session_id)
        except SessionError:
            return 0.0
        return self.gate.remaining_s(session_id, vehicle_id, self._clock())

    def _require_gate(self, session_id: int) -> None:
        data = self._sessions.get_session(session_id)
        if not data.is_open:
            raise AirBrakeError("This session is closed")
        if not self.gate.is_open(session_id, data.vehicle_id, self._clock()):
            raise SafetyGateError("Confirm the safety checklist before running an air/brake procedure")

    # --- live pressure ---

    def pressure_kpa(self, circuit: int) -> float | None:
        key = CIRCUIT_SIGNALS.get(circuit)
        store = self._hub.store
        if key is None or store is None:
            return None
        signal = store.signal(key)
        if signal is not None and signal.value is not None and signal.is_current:
            return signal.value
        return None

    # --- persistence helpers ---

    def _insert_test(self, session_id: int, type_: str, result: str, summary: str, data: dict,
                     started: datetime, test_step_id: int | None) -> int:
        with self._db.session() as session:
            row = AirBrakeTest(session_id=session_id, test_step_id=test_step_id, type=type_, result=result,
                               summary=summary, data=data, started_at=started, finished_at=self._utc())
            session.add(row)
            session.flush()
            return row.id

    def _record_run(self, session_id: int, type_: str, result: str, summary: str, data: dict, started: datetime,
                    *, measurement: dict | None = None) -> AirBrakeRunResult:
        step_id = self._sessions.add_test_step(session_id, summary)
        self._sessions.set_test_step_outcome(step_id, result, actual_result=summary)
        if measurement is not None:
            self._sessions.add_measurement(session_id, test_step_id=step_id, **measurement)
        test_id = self._insert_test(session_id, type_, result, summary, data, started, step_id)
        self._audit.record(AuditCategory.USER_ACTION, "air_brake_test_recorded",
                           {"session_id": session_id, "air_brake_test_id": test_id, "type": type_,
                            "result": result}, session_id)
        return AirBrakeRunResult(test_id, type_, result, summary)

    # --- procedures ---

    def run_build_up(self, session_id: int, marks: Sequence[Mark], *, unit: PressureUnit = PressureUnit.BAR,
                     language: str = "en") -> AirBrakeRunResult:
        self._require_gate(session_id)
        started = self._utc()
        from_kpa = self.limits.build_up.from_kpa.value
        to_kpa = self.limits.build_up.to_kpa.value
        max_s = self.limits.build_up.max_seconds.value
        seconds = build_up_seconds(marks, from_kpa, to_kpa)
        outcome = evaluate_build_up(seconds, max_s)
        summary = build_up_summary(outcome, seconds, from_kpa, to_kpa, max_s, unit, language)
        data = {"marks_kpa": [list(m) for m in marks], "from_kpa": from_kpa, "to_kpa": to_kpa,
                "seconds": seconds, "max_seconds": max_s}
        measurement = None
        if seconds is not None:
            measurement = {"name": "Air build-up time", "value": round(seconds, 1), "unit": "s",
                           "expected_max": max_s, "method": ProcedureType.BUILD_UP.value}
        return self._record_run(session_id, ProcedureType.BUILD_UP.value, outcome, summary, data, started,
                                measurement=measurement)

    def run_leak_down(self, session_id: int, *, applied: bool, start_kpa: float | None, end_kpa: float | None,
                      seconds: float, unit: PressureUnit = PressureUnit.BAR,
                      language: str = "en") -> AirBrakeRunResult:
        self._require_gate(session_id)
        started = self._utc()
        type_ = ProcedureType.LEAK_DOWN_APPLIED if applied else ProcedureType.LEAK_DOWN_RELEASED
        variant = getattr(self.limits.leak_down, LEAK_DOWN_VARIANTS[type_])
        result = leak_down(start_kpa, end_kpa, seconds, variant.max_drop_kpa.value, variant.window_seconds.value)
        summary = leak_down_summary(result, applied, seconds, unit, language)
        data = {"applied": applied, "start_kpa": start_kpa, "end_kpa": end_kpa, "seconds": seconds,
                "drop_kpa": result.drop_kpa, "allowed_drop_kpa": result.allowed_drop_kpa}
        measurement = None
        if result.drop_kpa is not None:
            measurement = {"name": "Leak-down drop", "value": round(result.drop_kpa, 1), "unit": "kPa",
                           "expected_max": result.allowed_drop_kpa, "method": type_.value}
        return self._record_run(session_id, type_.value, result.outcome, summary, data, started,
                                measurement=measurement)

    def record_observation(self, session_id: int, type_: ProcedureType, note: str, data: dict | None = None,
                           ) -> AirBrakeRunResult:
        """Compressor cut-in/out, air-dryer purge and reservoir tracking are recorded, not pass/fail."""
        self._require_gate(session_id)
        if type_ not in (ProcedureType.COMPRESSOR, ProcedureType.AIR_DRYER, ProcedureType.RESERVOIR):
            raise AirBrakeError(f"{type_} is not an observational procedure")
        started = self._utc()
        summary = note.strip() or type_.value
        return self._record_run(session_id, type_.value, RECORDED, summary, data or {}, started)

    # --- per-wheel brake records ---

    def add_wheel_record(self, session_id: int, *, axle: int, side: Side, chamber_type: str,
                         stroke_mm: float | None, slack_type: SlackType,
                         free_stroke_mm: float | None) -> WheelRecord:
        self._require_gate(session_id)
        stroke_outcome = evaluate_stroke(stroke_mm, chamber_type, self.limits)
        slack_outcome = evaluate_slack(free_stroke_mm, self.limits)
        result = wheel_result(stroke_outcome, slack_outcome)
        chamber = self.limits.chamber(chamber_type)
        step_id = self._sessions.add_test_step(
            session_id, f"Brake record axle {axle} {side.value}: {chamber_type}")
        self._sessions.set_test_step_outcome(step_id, result)
        if stroke_mm is not None:
            self._sessions.add_measurement(
                session_id, f"Brake stroke axle {axle} {side.value}", stroke_mm, unit="mm",
                expected_max=chamber.max_stroke_mm.value if chamber else None, method="brake_stroke",
                test_step_id=step_id)
        with self._db.session() as session:
            row = BrakeWheelRecord(session_id=session_id, axle=axle, side=side.value, chamber_type=chamber_type,
                                   stroke_mm=stroke_mm, slack_type=slack_type.value, free_stroke_mm=free_stroke_mm,
                                   result=result, recorded_at=self._utc())
            session.add(row)
            session.flush()
        self._audit.record(AuditCategory.USER_ACTION, "brake_wheel_recorded",
                           {"session_id": session_id, "axle": axle, "side": side.value, "result": result},
                           session_id)
        return WheelRecord(axle, side, chamber_type, stroke_mm, slack_type, free_stroke_mm, result)

    def wheel_records(self, session_id: int) -> list[WheelRecord]:
        with self._db.session() as session:
            rows = session.scalars(
                select(BrakeWheelRecord).where(BrakeWheelRecord.session_id == session_id)
                .order_by(BrakeWheelRecord.axle, BrakeWheelRecord.side)
            ).all()
            return [WheelRecord(r.axle, Side(r.side), r.chamber_type, r.stroke_mm, SlackType(r.slack_type),
                                r.free_stroke_mm, r.result) for r in rows]

    def tests(self, session_id: int) -> list[AirBrakeTest]:
        with self._db.session() as session:
            rows = session.scalars(
                select(AirBrakeTest).where(AirBrakeTest.session_id == session_id).order_by(AirBrakeTest.id)
            ).all()
            for row in rows:
                session.expunge(row)
            return list(rows)
