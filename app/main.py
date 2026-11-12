"""Application start-up: data folder, settings, logging, database, audit log, main window."""

from __future__ import annotations

import logging
import sys
from collections.abc import Sequence

from PySide6.QtWidgets import QApplication

from app import APP_NAME, __version__
from app.core import paths
from app.assistants.circuit.loader import CircuitTemplateLibrary
from app.profiles.loader import ProfileLibrary
from app.core.config import load_settings
from app.core.context import AppContext
from app.core.logging_setup import setup_logging
from app.i18n import set_language
from app.services.air_brake_service import AirBrakeService
from app.services.audit import AuditCategory, AuditService
from app.services.circuit_service import CircuitService
from app.services.connection import ConnectionManager
from app.services.connection_profiles import ConnectionProfiles, ConnectorCatalog
from app.services.knowledge_base import KnowledgeBase
from app.services.report_search import ReportSearch
from app.services.report_service import ReportService
from app.services.scan_snapshots import ScanSnapshotService
from app.services.profile_service import ProfileService
from app.services.session_service import SessionService
from app.services.training import TrainingService
from app.services.db import Database

log = logging.getLogger(__name__)


def create_context() -> AppContext:
    """Prepare everything the GUI needs. Runs database migrations."""
    data = paths.data_dir()
    settings_file = paths.settings_path(data)
    settings = load_settings(settings_file)
    setup_logging(settings.log_level, paths.log_dir(data))
    log.info("%s %s starting, data folder %s", APP_NAME, __version__, data)

    db = Database(paths.database_path(data))
    db.migrate()
    db.ensure_app_meta()
    set_language(settings.language.value)
    audit = AuditService(db)
    catalog = ConnectorCatalog(db, audit)
    catalog.load_seed()
    knowledge = KnowledgeBase(db)
    knowledge.load_seed()
    connection = ConnectionManager(audit, db, data)
    snapshots = ScanSnapshotService(db, audit)
    profile_library = ProfileLibrary(data)
    sessions = SessionService(db, audit, snapshots)
    circuit_library = CircuitTemplateLibrary(data)
    return AppContext(
        data_dir=data,
        settings_path=settings_file,
        settings=settings,
        db=db,
        audit=audit,
        connection=connection,
        catalog=catalog,
        profiles=ConnectionProfiles(db, audit),
        knowledge=knowledge,
        snapshots=snapshots,
        training=TrainingService(connection, db, audit),
        sessions=sessions,
        profiles_lib=ProfileService(db, audit, profile_library),
        circuits=CircuitService(db, audit, circuit_library, sessions),
        air_brake=AirBrakeService(db, audit, sessions, connection),
        reports=ReportService(db, audit, sessions, knowledge, snapshots, data),
        report_search=ReportSearch(db),
    )


def main(argv: Sequence[str] | None = None) -> int:
    # Imported here so that tests can import app.main without creating widgets.
    from app.gui.main_window import MainWindow, layout_direction
    from app.gui.theme import apply_theme

    context = create_context()
    app = QApplication.instance() or QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    apply_theme(app, context.settings.theme)
    app.setLayoutDirection(layout_direction())

    context.audit.record(
        AuditCategory.APP,
        "app_started",
        {"version": __version__, "language": context.settings.language.value, "theme": context.settings.theme.value},
    )
    window = MainWindow(context)
    window.show()
    exit_code = app.exec()
    context.connection.disconnect()
    context.audit.record(AuditCategory.APP, "app_stopped", {"exit_code": exit_code})
    log.info("%s stopped (exit code %s)", APP_NAME, exit_code)
    context.db.dispose()
    return exit_code
