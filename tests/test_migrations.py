from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text

from app.core import paths
from app.models import AppMeta, Base
from app.services.db import Database


def _tables(db: Database) -> set[str]:
    return set(inspect(db.engine).get_table_names())


def test_upgrade_to_head_creates_tables(db):
    assert db.current_revision() == db.head_revision() == "0002"
    assert {"app_meta", "audit_logs", "can_logs"} <= _tables(db)
    indexes = {ix["name"] for ix in inspect(db.engine).get_indexes("audit_logs")}
    assert {"ix_audit_logs_ts", "ix_audit_logs_session_id"} <= indexes


def test_downgrade_to_base_and_upgrade_again(db):
    db.downgrade("base")
    assert db.current_revision() is None
    assert not {"app_meta", "audit_logs", "can_logs"} & _tables(db)
    db.migrate()
    assert db.current_revision() == "0002"


def test_models_match_migrations(db):
    with db.engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    assert diff == []


def test_sqlite_pragmas(db):
    with db.engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"


def test_ensure_app_meta_creates_one_row(db):
    first = db.ensure_app_meta()
    second = db.ensure_app_meta()
    assert first.id == second.id
    assert first.schema_version == "0002"
    with db.session() as session:
        assert session.query(AppMeta).count() == 1


def test_database_in_path_with_spaces(tmp_path):
    database = Database(tmp_path / "folder with spaces" / paths.DATABASE_FILE)
    try:
        database.migrate()
        assert database.current_revision() == "0002"
    finally:
        database.dispose()


def test_step_by_step_migrations(db):
    db.downgrade("0001")
    assert "can_logs" not in _tables(db)
    assert {"app_meta", "audit_logs"} <= _tables(db)
    db.migrate("0002")
    indexes = {ix["name"] for ix in inspect(db.engine).get_indexes("can_logs")}
    assert {"ix_can_logs_session_id", "ix_can_logs_started_at"} <= indexes
