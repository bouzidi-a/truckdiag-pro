"""SQLAlchemy ORM models. Import every model module here so Alembic sees the full metadata."""

from app.models.app_meta import AppMeta
from app.models.audit import AuditLog, AuditLogImmutableError
from app.models.base import Base
from app.models.can_log import CanLog
from app.models.connection import AdapterCableRow, ConnectionProfile, ConnectionTest, DiagnosticConnectorRow
from app.models.dtc_reading import DtcReading
from app.models.ecu import Ecu
from app.models.live import LiveParameter, LiveSample, Recording, RecordingMarker
from app.models.knowledge import FmiDefinition, FaultGuidance, SpnDefinition, UserNote
from app.models.training import TrainingAttempt
from app.models.scan_snapshot import ScanSnapshot, ScanSnapshotImmutableError

__all__ = [
    "AdapterCableRow",
    "AppMeta",
    "AuditLog",
    "AuditLogImmutableError",
    "Base",
    "CanLog",
    "ConnectionProfile",
    "ConnectionTest",
    "DiagnosticConnectorRow",
    "DtcReading",
    "Ecu",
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
