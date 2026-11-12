"""SQLAlchemy ORM models. Import every model module here so Alembic sees the full metadata."""

from app.models.app_meta import AppMeta
from app.models.air_brake import AirBrakeTest, BrakeWheelRecord
from app.models.audit import AuditLog, AuditLogImmutableError
from app.models.base import Base
from app.models.can_log import CanLog
from app.models.circuit_test import CircuitTest
from app.models.connection import AdapterCableRow, ConnectionProfile, ConnectionTest, DiagnosticConnectorRow
from app.models.dtc_reading import DtcReading
from app.models.ecu import Ecu
from app.models.live import LiveParameter, LiveSample, Recording, RecordingMarker
from app.models.measurement import Measurement
from app.models.profile import VehicleProfileRow
from app.models.report import Report
from app.models.repair import Repair
from app.models.session import DiagnosticSession
from app.models.technician import Technician
from app.models.test_plan import TestPlan, TestStep
from app.models.vehicle import Vehicle
from app.models.workflow import WorkflowStep
from app.models.knowledge import FmiDefinition, FaultGuidance, SpnDefinition, UserNote
from app.models.training import TrainingAttempt
from app.models.scan_snapshot import ScanSnapshot, ScanSnapshotImmutableError

__all__ = [
    "AdapterCableRow",
    "AirBrakeTest",
    "AppMeta",
    "AuditLog",
    "BrakeWheelRecord",
    "AuditLogImmutableError",
    "Base",
    "CanLog",
    "CircuitTest",
    "ConnectionProfile",
    "ConnectionTest",
    "DiagnosticConnectorRow",
    "DtcReading",
    "Ecu",
    "DiagnosticSession",
    "Measurement",
    "Repair",
    "Technician",
    "TestPlan",
    "TestStep",
    "Vehicle",
    "WorkflowStep",
    "VehicleProfileRow",
    "Report",
    "LiveParameter",
    "LiveSample",
    "Recording",
    "RecordingMarker",
    "FmiDefinition",
    "FaultGuidance",
    "ScanSnapshot",
    "ScanSnapshotImmutableError",
    "SpnDefinition",
    "TrainingAttempt",
    "UserNote",
]
