"""SQLite database: engine, sessions and Alembic migrations.

Schema changes are made only through Alembic migrations in ``migrations/versions`` (one or more per stage).
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, event, select
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session, sessionmaker

from app import __version__
from app.core.paths import migrations_dir
from app.models import AppMeta

log = logging.getLogger(__name__)


def _set_sqlite_pragmas(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    # The CAN listener thread writes audit entries while the GUI thread writes too; without a busy timeout a
    # concurrent writer fails immediately with "database is locked". Wait instead of erroring.
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        # The CAN listener thread writes audit entries too; each pooled connection is used by one thread at a time.
        self.engine: Engine = create_engine(
            URL.create("sqlite", database=str(path)),
            connect_args={"check_same_thread": False},
        )
        event.listen(self.engine, "connect", _set_sqlite_pragmas)
        self._session_factory = sessionmaker(self.engine, expire_on_commit=False)

    def alembic_config(self) -> Config:
        cfg = Config()
        cfg.set_main_option("script_location", str(migrations_dir()))
        return cfg

    def migrate(self, revision: str = "head") -> None:
        with self.engine.begin() as connection:
            cfg = self.alembic_config()
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, revision)
        log.info("Database %s migrated to %s", self.path, self.current_revision())

    def downgrade(self, revision: str) -> None:
        with self.engine.begin() as connection:
            cfg = self.alembic_config()
            cfg.attributes["connection"] = connection
            command.downgrade(cfg, revision)

    def current_revision(self) -> str | None:
        with self.engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()

    def head_revision(self) -> str | None:
        return ScriptDirectory.from_config(self.alembic_config()).get_current_head()

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Session that commits on success and rolls back on error."""
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def ensure_app_meta(self) -> AppMeta:
        """Create the ``app_meta`` row on first start; keep its schema version current."""
        revision = self.current_revision() or "none"
        with self.session() as session:
            meta = session.scalars(select(AppMeta)).first()
            if meta is None:
                meta = AppMeta(
                    schema_version=revision,
                    app_version=__version__,
                    created_at=datetime.now(UTC).replace(tzinfo=None),
                )
                session.add(meta)
            elif meta.schema_version != revision:
                meta.schema_version = revision
            return meta

    def dispose(self) -> None:
        self.engine.dispose()
