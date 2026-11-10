"""Diagnostic sessions, vehicles, technicians, the guided workflow, test plans, measurements and repairs
(stage 08). One session is one vehicle visit; it ties together the scans, recordings and steps of that job.

Safety (CLAUDE.md, strict): fault memory cannot be cleared until this session's **original** scan snapshot is
saved; the workflow runs in strict order; training and real sessions are kept apart (``is_training`` is set at
creation and never changed); every action is audited with the session id.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select

from app.models import (
    DiagnosticSession,
    Measurement,
    Repair,
    Technician,
    TestPlan,
    TestStep,
    Vehicle,
    WorkflowStep,
)
from app.services.audit import AuditCategory, AuditService
from app.services.db import Database
from app.services.scan_snapshots import SavedScanSnapshot, ScanSnapshotService
from app.services.vin import validate_vin
from app.services.workflow import (
    GATED_STEPS,
    WORKFLOW_STEPS,
    StepState,
    WorkflowError,
    check_can_complete,
    current_step,
    is_complete,
)


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class SessionError(ValueError):
    """Invalid session operation (unknown id, closed session, bad VIN …)."""


# --- read models (detached from the ORM) ---


@dataclass(frozen=True)
class VehicleData:
    id: int
    vin: str | None
    make: str
    model: str
    model_year: int | None
    engine: str
    gearbox: str
    brake_system: str
    registration: str
    notes: str


@dataclass(frozen=True)
class SessionData:
    id: int
    vehicle_id: int
    technician_id: int | None
    started_at: datetime
    closed_at: datetime | None
    customer_name: str
    customer_phone: str
    complaint: str
    warning_lamps_reported: str
    driving_conditions: str
    fault_frequency: str
    environmental_conditions: str
    odometer_km: int | None
    engine_hours: float | None
    is_training: bool
    status: str
    original_snapshot_id: int | None
    post_repair_snapshot_id: int | None

    @property
    def is_open(self) -> bool:
        return self.status == "open"


@dataclass(frozen=True)
class StepData:
    key: str
    order_index: int
    status: str
    result: str
    notes: str
    technician_id: int | None
    done_at: datetime | None


@dataclass(frozen=True)
class TestStepData:
    id: int
    order_index: int
    description: str
    expected_result: str
    actual_result: str
    outcome: str
    source_spn: int | None
    source_fmi: int | None


@dataclass(frozen=True)
class MeasurementData:
    id: int
    name: str
    value: float | None
    unit: str
    expected_min: float | None
    expected_max: float | None
    method: str
    outcome: str


def _vehicle(row: Vehicle) -> VehicleData:
    return VehicleData(row.id, row.vin, row.make, row.model, row.model_year, row.engine, row.gearbox,
                       row.brake_system, row.registration, row.notes)


def _session(row: DiagnosticSession) -> SessionData:
    return SessionData(
        row.id, row.vehicle_id, row.technician_id, row.started_at, row.closed_at, row.customer_name,
        row.customer_phone, row.complaint, row.warning_lamps_reported, row.driving_conditions, row.fault_frequency,
        row.environmental_conditions, row.odometer_km, row.engine_hours, row.is_training, row.status,
        row.original_snapshot_id, row.post_repair_snapshot_id,
    )


def outcome_for_range(value: float | None, low: float | None, high: float | None) -> str:
    """pass / fail / inconclusive for a measurement against its expected range."""
    if value is None or (low is None and high is None):
        return "inconclusive"
    if (low is not None and value < low) or (high is not None and value > high):
        return "fail"
    return "pass"


class SessionService:
    def __init__(
        self,
        db: Database,
        audit: AuditService,
        snapshots: ScanSnapshotService,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._db = db
        self._audit = audit
        self._snapshots = snapshots
        self._clock = clock

    def _record(self, action: str, details: dict[str, Any], session_id: int | None = None) -> None:
        self._audit.record(AuditCategory.USER_ACTION, action, details, session_id)

    # --- technicians ---

    def add_technician(self, name: str) -> int:
        name = name.strip()
        if not name:
            raise SessionError("A technician needs a name")
        with self._db.session() as session:
            existing = session.scalars(select(Technician).where(Technician.name == name)).first()
            if existing is not None:
                existing.active = True
                return existing.id
            row = Technician(name=name, active=True)
            session.add(row)
            session.flush()
            technician_id = row.id
        self._record("technician_added", {"technician_id": technician_id, "name": name})
        return technician_id

    def technicians(self) -> list[tuple[int, str]]:
        with self._db.session() as session:
            rows = session.scalars(select(Technician).where(Technician.active).order_by(Technician.name)).all()
            return [(row.id, row.name) for row in rows]

    def technician_name(self, technician_id: int | None) -> str:
        if technician_id is None:
            return ""
        with self._db.session() as session:
            row = session.get(Technician, technician_id)
            return row.name if row else ""

    # --- vehicles ---

    def save_vehicle(self, data: dict[str, Any], vehicle_id: int | None = None) -> VehicleData:
        vin = data.get("vin")
        if vin:
            check = validate_vin(vin)
            if not check.acceptable:
                raise SessionError("Invalid VIN format")
            data = {**data, "vin": check.vin}
        with self._db.session() as session:
            row = session.get(Vehicle, vehicle_id) if vehicle_id else None
            created = row is None
            if row is None:
                row = Vehicle(created_at=self._clock())
                session.add(row)
            for key in ("vin", "make", "model", "model_year", "engine", "gearbox", "brake_system",
                        "registration", "notes"):
                if key in data:
                    setattr(row, key, data[key])
            session.flush()
            result = _vehicle(row)
        self._record("vehicle_created" if created else "vehicle_updated",
                     {"vehicle_id": result.id, "vin": result.vin, "registration": result.registration})
        return result

    def vehicles(self, search: str = "") -> list[VehicleData]:
        with self._db.session() as session:
            query = select(Vehicle).order_by(Vehicle.id.desc())
            if search.strip():
                like = f"%{search.strip()}%"
                query = query.where(or_(Vehicle.vin.like(like), Vehicle.registration.like(like),
                                        Vehicle.make.like(like), Vehicle.model.like(like)))
            return [_vehicle(row) for row in session.scalars(query)]

    def find_by_vin(self, vin: str) -> VehicleData | None:
        check = validate_vin(vin)
        with self._db.session() as session:
            row = session.scalars(select(Vehicle).where(Vehicle.vin == check.vin)).first()
            return _vehicle(row) if row else None

    # --- sessions ---

    def start_session(self, vehicle_id: int, *, technician_id: int | None = None, is_training: bool = False,
                      **fields: Any) -> SessionData:
        allowed = {"customer_name", "customer_phone", "complaint", "warning_lamps_reported", "driving_conditions",
                   "fault_frequency", "environmental_conditions", "odometer_km", "engine_hours"}
        with self._db.session() as session:
            if session.get(Vehicle, vehicle_id) is None:
                raise SessionError(f"Unknown vehicle {vehicle_id}")
            row = DiagnosticSession(vehicle_id=vehicle_id, technician_id=technician_id, started_at=self._clock(),
                                    is_training=is_training, status="open",
                                    **{k: v for k, v in fields.items() if k in allowed})
            session.add(row)
            session.flush()
            for index, key in enumerate(WORKFLOW_STEPS):
                session.add(WorkflowStep(session_id=row.id, step_key=key, order_index=index, status="pending"))
            data = _session(row)
        self._record("session_started",
                     {"session_id": data.id, "vehicle_id": vehicle_id, "technician_id": technician_id,
                      "is_training": is_training}, data.id)
        return data

    def get_session(self, session_id: int) -> SessionData:
        with self._db.session() as session:
            row = session.get(DiagnosticSession, session_id)
            if row is None:
                raise SessionError(f"Unknown session {session_id}")
            return _session(row)

    def sessions(self, search: str = "") -> list[SessionData]:
        with self._db.session() as session:
            query = select(DiagnosticSession).order_by(DiagnosticSession.id.desc())
            rows = list(session.scalars(query))
            result = [_session(row) for row in rows]
        if search.strip():
            text = search.strip().casefold()
            result = [s for s in result if text in (s.customer_name + s.customer_phone + s.complaint).casefold()]
        return result

    def close_session(self, session_id: int) -> SessionData:
        with self._db.session() as session:
            row = session.get(DiagnosticSession, session_id)
            if row is None:
                raise SessionError(f"Unknown session {session_id}")
            row.closed_at = self._clock()
            row.status = "closed"
            data = _session(row)
        self._record("session_closed", {"session_id": session_id}, session_id)
        return data

    # --- workflow ---

    def steps(self, session_id: int) -> list[StepData]:
        with self._db.session() as session:
            rows = session.scalars(
                select(WorkflowStep).where(WorkflowStep.session_id == session_id).order_by(WorkflowStep.order_index)
            ).all()
            return [StepData(r.step_key, r.order_index, r.status, r.result, r.notes, r.technician_id, r.done_at)
                    for r in rows]

    def current_step(self, session_id: int) -> str | None:
        return current_step([StepState(s.key, s.order_index, s.status, s.result, s.notes)
                             for s in self.steps(session_id)])

    def _gates_met(self, data: SessionData) -> set[str]:
        met = set()
        if data.original_snapshot_id is not None:
            met.add("original_scan_saved")
        if data.post_repair_snapshot_id is not None:
            met.add("post_repair_scan_saved")
        return met

    def complete_step(self, session_id: int, step_key: str, result: str = "ok", notes: str = "",
                      technician_id: int | None = None) -> StepData:
        data = self.get_session(session_id)
        if not data.is_open:
            raise SessionError("This session is closed")
        states = [StepState(s.key, s.order_index, s.status, s.result, s.notes) for s in self.steps(session_id)]
        check_can_complete(states, step_key, self._gates_met(data))  # raises WorkflowError
        with self._db.session() as session:
            row = session.scalars(
                select(WorkflowStep).where(WorkflowStep.session_id == session_id, WorkflowStep.step_key == step_key)
            ).one()
            row.status = "done"
            row.result = result
            row.notes = notes
            row.technician_id = technician_id if technician_id is not None else data.technician_id
            row.done_at = self._clock()
            done = StepData(row.step_key, row.order_index, row.status, row.result, row.notes, row.technician_id,
                            row.done_at)
        self._record("workflow_step_completed",
                     {"session_id": session_id, "step": step_key, "result": result}, session_id)
        return done

    @property
    def gated_steps(self) -> dict[str, str]:
        return dict(GATED_STEPS)

    def is_complete(self, session_id: int) -> bool:
        return is_complete([StepState(s.key, s.order_index, s.status, s.result, s.notes)
                            for s in self.steps(session_id)])

    # --- scans linked to the session ---

    def _set_snapshot(self, session_id: int, field_name: str, snapshot_id: int) -> None:
        with self._db.session() as session:
            row = session.get(DiagnosticSession, session_id)
            if row is None:
                raise SessionError(f"Unknown session {session_id}")
            setattr(row, field_name, snapshot_id)

    def save_original_scan(self, session_id: int, ecus: Any, *, connection_id: str) -> SavedScanSnapshot:
        data = self.get_session(session_id)
        snapshot = self._snapshots.save(ecus, connection_id=connection_id, session_id=session_id,
                                        is_training=data.is_training)
        self._set_snapshot(session_id, "original_snapshot_id", snapshot.id)
        self._record("original_scan_saved", {"session_id": session_id, "snapshot_id": snapshot.id}, session_id)
        return snapshot

    def save_post_repair_scan(self, session_id: int, ecus: Any, *, connection_id: str) -> SavedScanSnapshot:
        data = self.get_session(session_id)
        if data.original_snapshot_id is None:
            raise SessionError("Save the original scan before the post-repair scan")
        snapshot = self._snapshots.save(ecus, connection_id=connection_id, session_id=session_id,
                                        is_training=data.is_training)
        self._set_snapshot(session_id, "post_repair_snapshot_id", snapshot.id)
        self._record("post_repair_scan_saved", {"session_id": session_id, "snapshot_id": snapshot.id}, session_id)
        return snapshot

    def can_clear_fault_memory(self, session_id: int) -> bool:
        """Fault memory (DM3) may be cleared only after this session's original scan is saved (CLAUDE.md)."""
        return self.get_session(session_id).original_snapshot_id is not None

    def original_snapshot(self, session_id: int) -> SavedScanSnapshot | None:
        data = self.get_session(session_id)
        return self._snapshots.get(data.original_snapshot_id) if data.original_snapshot_id else None

    def post_repair_snapshot(self, session_id: int) -> SavedScanSnapshot | None:
        data = self.get_session(session_id)
        return self._snapshots.get(data.post_repair_snapshot_id) if data.post_repair_snapshot_id else None

    # --- test plan ---

    def test_plan(self, session_id: int, create: bool = True) -> int | None:
        with self._db.session() as session:
            row = session.scalars(select(TestPlan).where(TestPlan.session_id == session_id)).first()
            if row is None and create:
                row = TestPlan(session_id=session_id, created_at=self._clock())
                session.add(row)
                session.flush()
            return row.id if row else None

    def add_test_step(self, session_id: int, description: str, *, expected_result: str = "",
                      source_spn: int | None = None, source_fmi: int | None = None) -> int:
        plan_id = self.test_plan(session_id)
        with self._db.session() as session:
            count = len(session.scalars(select(TestStep).where(TestStep.test_plan_id == plan_id)).all())
            row = TestStep(test_plan_id=plan_id, order_index=count, description=description,
                           expected_result=expected_result, source_spn=source_spn, source_fmi=source_fmi)
            session.add(row)
            session.flush()
            step_id = row.id
        self._record("test_step_added", {"session_id": session_id, "test_step_id": step_id}, session_id)
        return step_id

    def add_test_steps_from_guidance(self, session_id: int, checks: list[str], *, spn: int, fmi: int) -> list[int]:
        return [self.add_test_step(session_id, check, source_spn=spn, source_fmi=fmi) for check in checks]

    def set_test_step_outcome(self, test_step_id: int, outcome: str, actual_result: str = "") -> None:
        with self._db.session() as session:
            row = session.get(TestStep, test_step_id)
            if row is None:
                raise SessionError(f"Unknown test step {test_step_id}")
            row.outcome = outcome
            row.actual_result = actual_result

    def test_steps(self, session_id: int) -> list[TestStepData]:
        plan_id = self.test_plan(session_id, create=False)
        if plan_id is None:
            return []
        with self._db.session() as session:
            rows = session.scalars(
                select(TestStep).where(TestStep.test_plan_id == plan_id).order_by(TestStep.order_index)
            ).all()
            return [TestStepData(r.id, r.order_index, r.description, r.expected_result, r.actual_result, r.outcome,
                                 r.source_spn, r.source_fmi) for r in rows]

    # --- measurements ---

    def add_measurement(self, session_id: int, name: str, value: float | None, *, unit: str = "",
                        expected_min: float | None = None, expected_max: float | None = None, method: str = "",
                        test_step_id: int | None = None) -> MeasurementData:
        outcome = outcome_for_range(value, expected_min, expected_max)
        with self._db.session() as session:
            row = Measurement(session_id=session_id, test_step_id=test_step_id, name=name, value=value, unit=unit,
                              expected_min=expected_min, expected_max=expected_max, method=method, outcome=outcome,
                              recorded_at=self._clock())
            session.add(row)
            session.flush()
            data = MeasurementData(row.id, name, value, unit, expected_min, expected_max, method, outcome)
        self._record("measurement_added",
                     {"session_id": session_id, "name": name, "value": value, "outcome": outcome}, session_id)
        return data

    def measurements(self, session_id: int) -> list[MeasurementData]:
        with self._db.session() as session:
            rows = session.scalars(
                select(Measurement).where(Measurement.session_id == session_id).order_by(Measurement.id)
            ).all()
            return [MeasurementData(r.id, r.name, r.value, r.unit, r.expected_min, r.expected_max, r.method,
                                    r.outcome) for r in rows]

    # --- repairs ---

    def add_repair(self, session_id: int, work_performed: str, *, parts: list[dict[str, Any]] | None = None,
                   technician_id: int | None = None, minutes: int | None = None) -> int:
        with self._db.session() as session:
            row = Repair(session_id=session_id, work_performed=work_performed, parts=parts or [],
                         technician_id=technician_id, minutes=minutes, done_at=self._clock())
            session.add(row)
            session.flush()
            repair_id = row.id
        self._record("repair_added",
                     {"session_id": session_id, "repair_id": repair_id, "parts": len(parts or [])}, session_id)
        return repair_id

    def repairs(self, session_id: int) -> list[dict[str, Any]]:
        with self._db.session() as session:
            rows = session.scalars(select(Repair).where(Repair.session_id == session_id).order_by(Repair.id)).all()
            return [{"id": r.id, "work_performed": r.work_performed, "parts": r.parts,
                     "technician_id": r.technician_id, "minutes": r.minutes} for r in rows]
