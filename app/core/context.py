"""Objects shared by the whole application, created once at start-up."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.core.config import AppSettings
from app.services.audit import AuditService
from app.services.connection import ConnectionManager
from app.services.connection_profiles import ConnectionProfiles, ConnectorCatalog
from app.services.db import Database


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
