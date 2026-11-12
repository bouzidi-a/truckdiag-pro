import os

# Qt must not need a real screen in tests.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402

from app import i18n  # noqa: E402
from app.core import paths  # noqa: E402
from app.core.config import AppSettings  # noqa: E402
from app.core.context import AppContext  # noqa: E402
from app.services.audit import AuditService  # noqa: E402
from app.services.connection import ConnectionManager  # noqa: E402
from app.services.connection_profiles import ConnectionProfiles, ConnectorCatalog  # noqa: E402
from app.services.knowledge_base import KnowledgeBase  # noqa: E402
from app.services.scan_snapshots import ScanSnapshotService  # noqa: E402
from app.services.session_service import SessionService  # noqa: E402
from app.services.training import TrainingService  # noqa: E402
from app.services.db import Database  # noqa: E402
from app.profiles.loader import ProfileLibrary  # noqa: E402
from app.services.profile_service import ProfileService  # noqa: E402
from app.assistants.circuit.loader import CircuitTemplateLibrary  # noqa: E402
from app.services.circuit_service import CircuitService  # noqa: E402
from app.services.air_brake_service import AirBrakeService  # noqa: E402
from app.services.report_service import ReportService  # noqa: E402
from app.services.report_search import ReportSearch  # noqa: E402


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "data"
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(folder))
    return paths.data_dir()


@pytest.fixture
def db(data_dir: Path):
    database = Database(paths.database_path(data_dir))
    database.migrate()
    yield database
    database.dispose()


@pytest.fixture
def audit(db: Database) -> AuditService:
    return AuditService(db)


@pytest.fixture
def catalog(db: Database, audit: AuditService) -> ConnectorCatalog:
    catalog = ConnectorCatalog(db, audit)
    catalog.load_seed()
    return catalog


@pytest.fixture
def knowledge(db: Database) -> KnowledgeBase:
    knowledge = KnowledgeBase(db)
    knowledge.load_seed()
    return knowledge


@pytest.fixture
def context(
    data_dir: Path, db: Database, audit: AuditService, catalog: ConnectorCatalog, knowledge: KnowledgeBase
) -> AppContext:
    connection = ConnectionManager(audit, db, data_dir)
    snapshots = ScanSnapshotService(db, audit)
    profile_library = ProfileLibrary(data_dir)
    sessions = SessionService(db, audit, snapshots)
    circuit_library = CircuitTemplateLibrary(data_dir)
    return AppContext(
        data_dir=data_dir,
        settings_path=paths.settings_path(data_dir),
        settings=AppSettings(),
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
        reports=ReportService(db, audit, sessions, knowledge, snapshots, data_dir),
        report_search=ReportSearch(db),
    )


@pytest.fixture(autouse=True)
def english_ui():
    """Every test starts in English and leaves the UI language as it found it."""
    i18n.set_language("en")
    yield
    i18n.set_language("en")


@pytest.fixture
def manager(context):
    yield context.connection
    context.connection.disconnect()
