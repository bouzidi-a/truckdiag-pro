"""Alembic environment.

The application passes an open connection in ``config.attributes["connection"]`` (see app/services/db.py).
From the command line (``alembic upgrade head``) it targets the database in the data folder.
"""

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from app.core.paths import database_path
from app.models import Base

config = context.config
target_metadata = Base.metadata


def _run(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    engine = create_engine(URL.create("sqlite", database=str(database_path())))
    with engine.begin() as conn:
        _run(conn)
    engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline (SQL script) migrations are not supported")
run_migrations_online()
