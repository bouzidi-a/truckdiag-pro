"""Objects shared by the whole application, created once at start-up."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.core.config import AppSettings
from app.services.audit import AuditService
from app.services.connection import ConnectionManager
from app.services.connection_profiles import ConnectionProfiles, ConnectorCatalog
from app.services.air_brake_service import AirBrakeService
from app.services.circuit_service import CircuitService
from app.services.db import Database
from app.services.knowledge_base import KnowledgeBase
from app.services.report_search import ReportSearch
from app.services.report_service import ReportService
from app.services.scan_snapshots import ScanSnapshotService
from app.services.profile_service import ProfileService
from app.services.session_service import SessionService
from app.services.training import TrainingService


@dataclass
class AppContext:
    data_dir: Path
    settings_path: Path
    settings: AppSettings
    db: Database
    audit: AuditService
    connection: ConnectionManager
    catalog: ConnectorCatalog
    profiles: ConnectionProfiles
    knowledge: KnowledgeBase  # stage 04: SPN/FMI definitions and guidance
    snapshots: ScanSnapshotService  # stage 04: immutable scan snapshots
    training: TrainingService  # stage 05: learning mode scenarios and attempts
    sessions: SessionService  # stage 08: diagnostic sessions, workflow, test plans
    profiles_lib: ProfileService  # stage 09: vehicle profiles
    circuits: CircuitService  # stage 10: circuit test assistant
    air_brake: AirBrakeService  # stage 11: air-system and brake assistant
    reports: ReportService  # stage 12: PDF reports
    report_search: ReportSearch  # stage 12: report search
