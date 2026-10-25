"""Local audit log: every connection, scan, command and user action, with a UTC timestamp.

The service can only add and read entries. There is deliberately no update or delete operation.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import select

from app import __version__
from app.models import AuditLog
from app.services.db import Database


class AuditCategory(StrEnum):
    APP = "app"
    CONNECTION = "connection"
    SCAN = "scan"
    COMMAND = "command"
    USER_ACTION = "user_action"
    SAFETY = "safety"


@dataclass(frozen=True)
class AuditEntry:
    id: int
    ts: datetime
    category: AuditCategory
    action: str
    details: dict[str, Any]
    session_id: int | None
    app_version: str


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class AuditService:
    def __init__(
        self,
        db: Database,
        app_version: str = __version__,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._db = db
        self._app_version = app_version
        self._clock = clock

    def record(
        self,
        category: AuditCategory | str,
        action: str,
        details: dict[str, Any] | None = None,
        session_id: int | None = None,
    ) -> int:
        """Append one entry and return its id. ``details`` must be JSON-serialisable."""
        category = AuditCategory(category)
        if not action:
            raise ValueError("Audit action must not be empty")
        details = dict(details or {})
        json.dumps(details)  # raises TypeError early for values the JSON column cannot store
        entry = AuditLog(
            ts=self._clock(),
            category=category.value,
            action=action,
            details=details,
            session_id=session_id,
            app_version=self._app_version,
        )
        with self._db.session() as session:
            session.add(entry)
            session.flush()
            return entry.id

    def recent(self, limit: int = 100, category: AuditCategory | str | None = None) -> list[AuditEntry]:
        """Newest entries first."""
        query = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
        if category is not None:
            query = query.where(AuditLog.category == AuditCategory(category).value)
        with self._db.session() as session:
            return [
                AuditEntry(
                    id=row.id,
                    ts=row.ts,
                    category=AuditCategory(row.category),
                    action=row.action,
                    details=dict(row.details),
                    session_id=row.session_id,
                    app_version=row.app_version,
                )
                for row in session.scalars(query)
            ]
