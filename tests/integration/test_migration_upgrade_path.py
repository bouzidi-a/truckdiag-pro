"""Stage 13 — migration upgrade path (spec §17: verify the DB upgrades cleanly).

Checks that a fresh database upgrades to head, that every migration applies one step at a time from base to head
(the path a user who installed an earlier version would take), and that downgrading back to base is clean.
"""

from alembic.script import ScriptDirectory

from app.core import paths
from app.services.db import Database


def _revisions(db: Database) -> list[str]:
    script = ScriptDirectory.from_config(db.alembic_config())
    # Base → head order.
    return [rev.revision for rev in reversed(list(script.walk_revisions("base", "heads")))]


def test_stepwise_upgrade_from_base_to_head(tmp_path):
    database = Database(tmp_path / "step" / paths.DATABASE_FILE)
    try:
        revisions = _revisions(database)
        assert revisions[0] == "0001" and revisions[-1] == database.head_revision()
        database.downgrade("base")
        assert database.current_revision() is None
        for revision in revisions:
            database.migrate(revision)
            assert database.current_revision() == revision
        assert database.current_revision() == database.head_revision() == "0013"
    finally:
        database.dispose()


def test_fresh_database_upgrades_and_downgrades_cleanly(tmp_path):
    database = Database(tmp_path / "fresh" / paths.DATABASE_FILE)
    try:
        database.migrate()
        assert database.current_revision() == database.head_revision()
        database.downgrade("base")
        assert database.current_revision() is None
        database.migrate()  # upgrade again is clean (idempotent path)
        assert database.current_revision() == database.head_revision()
    finally:
        database.dispose()
