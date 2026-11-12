from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text

from app.core import paths
from app.models import AppMeta, Base
from app.services.db import Database


def _tables(db: Database) -> set[str]:
    return set(inspect(db.engine).get_table_names())


def test_upgrade_to_head_creates_tables(db):
    assert db.current_revision() == db.head_revision() == "0013"
    assert {
        "app_meta", "audit_logs", "can_logs", "ecus", "dtc_readings", "fmi_definitions",
        "spn_definitions", "fault_guidance", "user_notes", "scan_snapshots", "circuit_tests",
        "air_brake_tests", "brake_wheel_records", "reports", "reports_fts",
    } <= _tables(db)
    indexes = {ix["name"] for ix in inspect(db.engine).get_indexes("audit_logs")}
    assert {"ix_audit_logs_ts", "ix_audit_logs_session_id"} <= indexes


def test_downgrade_to_base_and_upgrade_again(db):
    db.downgrade("base")
    assert db.current_revision() is None
    assert not {"app_meta", "audit_logs", "can_logs", "ecus", "dtc_readings"} & _tables(db)
    db.migrate()
    assert db.current_revision() == "0013"


def test_models_match_migrations(db):
    # FTS5 virtual tables (reports_fts and its shadow tables) are created by raw SQL, not ORM metadata.
    def include_name(name, type_, _parent):
        return not (type_ == "table" and name is not None and name.startswith("reports_fts"))

    with db.engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"include_name": include_name})
        diff = compare_metadata(context, Base.metadata)
    assert diff == []


def test_sqlite_pragmas(db):
    with db.engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"


def test_ensure_app_meta_creates_one_row(db):
    first = db.ensure_app_meta()
    second = db.ensure_app_meta()
    assert first.id == second.id
    assert first.schema_version == "0013"
    with db.session() as session:
        assert session.query(AppMeta).count() == 1


def test_database_in_path_with_spaces(tmp_path):
    database = Database(tmp_path / "folder with spaces" / paths.DATABASE_FILE)
    try:
        database.migrate()
        assert database.current_revision() == "0013"
    finally:
        database.dispose()


def test_step_by_step_migrations(db):
    db.downgrade("0001")
    assert "can_logs" not in _tables(db)
    assert {"app_meta", "audit_logs"} <= _tables(db)
    db.migrate("0002")
    indexes = {ix["name"] for ix in inspect(db.engine).get_indexes("can_logs")}
    assert {"ix_can_logs_session_id", "ix_can_logs_started_at"} <= indexes


def test_stage_02_tables_and_indexes(db):
    db.downgrade("0002")
    assert not {"ecus", "dtc_readings"} & _tables(db)
    db.migrate("0003")
    ecu_indexes = {ix["name"] for ix in inspect(db.engine).get_indexes("ecus")}
    assert "ix_ecus_session_id_source_address" in ecu_indexes
    dtc_indexes = {ix["name"] for ix in inspect(db.engine).get_indexes("dtc_readings")}
    assert {
        "ix_dtc_readings_spn",
        "ix_dtc_readings_fmi",
        "ix_dtc_readings_ecu_id",
        "ix_dtc_readings_session_id",
        "ix_dtc_readings_read_at",
    } <= dtc_indexes


def test_stage_04_migration_round_trip(db):
    db.downgrade("0004")
    assert not {"fmi_definitions", "spn_definitions", "fault_guidance", "user_notes", "scan_snapshots"} & _tables(db)
    db.migrate("0005")
    assert db.current_revision() == "0005"
    assert "ix_spn_definitions_spn" in {
        ix["name"] for ix in inspect(db.engine).get_indexes("spn_definitions")
    }
    assert {"ix_fault_guidance_spn", "ix_fault_guidance_fmi"} <= {
        ix["name"] for ix in inspect(db.engine).get_indexes("fault_guidance")
    }
    assert {"ix_scan_snapshots_session_id", "ix_scan_snapshots_connection_id", "ix_scan_snapshots_created_at"} <= {
        ix["name"] for ix in inspect(db.engine).get_indexes("scan_snapshots")
    }


def test_stage_05_migration_round_trip(db):
    db.downgrade("0005")
    assert "training_attempts" not in _tables(db)
    assert "is_training" not in {c["name"] for c in inspect(db.engine).get_columns("scan_snapshots")}
    db.migrate("0006")
    assert {"ix_training_attempts_scenario_id", "ix_training_attempts_started_at"} <= {
        ix["name"] for ix in inspect(db.engine).get_indexes("training_attempts")
    }
    assert "is_training" in {c["name"] for c in inspect(db.engine).get_columns("scan_snapshots")}


def test_stage_06_migration_round_trip(db):
    db.downgrade("0006")
    assert not {"live_parameters", "recordings", "live_samples", "recording_markers"} & _tables(db)
    db.migrate("0007")
    assert {"ix_live_samples_recording_id_ts", "ix_live_samples_spn"} <= {
        ix["name"] for ix in inspect(db.engine).get_indexes("live_samples")
    }


def test_stage_07_migration_round_trip(db):
    db.downgrade("0007")
    assert "device" not in {c["name"] for c in inspect(db.engine).get_columns("connection_profiles")}
    db.migrate("0010")
    assert "device" in {c["name"] for c in inspect(db.engine).get_columns("connection_profiles")}


def test_stage_08_migration_round_trip(db):
    db.downgrade("0008")
    assert not {"vehicles", "diagnostic_sessions", "workflow_steps", "test_plans", "test_steps", "measurements",
                "repairs", "technicians"} & _tables(db)
    db.migrate("0010")
    assert {"ix_diagnostic_sessions_vehicle_id", "ix_diagnostic_sessions_started_at"} <= {
        ix["name"] for ix in inspect(db.engine).get_indexes("diagnostic_sessions")
    }
    assert "ix_vehicles_vin" in {ix["name"] for ix in inspect(db.engine).get_indexes("vehicles")}


def test_stage_09_migration_round_trip(db):
    db.downgrade("0009")
    assert "vehicle_profiles" not in _tables(db)
    assert "profile_id" not in {c["name"] for c in inspect(db.engine).get_columns("vehicles")}
    db.migrate("0010")
    assert "vehicle_profiles" in _tables(db)
    assert "profile_id" in {c["name"] for c in inspect(db.engine).get_columns("vehicles")}
    assert "profile_key" in {c["name"] for c in inspect(db.engine).get_columns("fault_guidance")}


def test_stage_10_migration_round_trip(db):
    db.downgrade("0010")
    assert "circuit_tests" not in _tables(db)
    db.migrate("0011")
    assert "circuit_tests" in _tables(db)
    assert {"ix_circuit_tests_session_id"} <= {
        ix["name"] for ix in inspect(db.engine).get_indexes("circuit_tests")
    }


def test_stage_11_migration_round_trip(db):
    db.downgrade("0011")
    assert not {"air_brake_tests", "brake_wheel_records"} & _tables(db)
    db.migrate("0012")
    assert {"air_brake_tests", "brake_wheel_records"} <= _tables(db)
    assert {"ix_air_brake_tests_session_id"} <= {
        ix["name"] for ix in inspect(db.engine).get_indexes("air_brake_tests")
    }


def test_stage_12_migration_round_trip(db):
    db.downgrade("0012")
    assert not {"reports", "reports_fts"} & _tables(db)
    db.migrate("0013")
    assert {"reports", "reports_fts"} <= _tables(db)
    assert {"ix_reports_vin", "ix_reports_created_at"} <= {
        ix["name"] for ix in inspect(db.engine).get_indexes("reports")
    }
