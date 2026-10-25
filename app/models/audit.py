"""Audit log table. Rows are append-only: the ORM refuses updates and deletes."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String, event
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AuditLogImmutableError(RuntimeError):
    """Raised when code tries to change or delete an audit log entry."""


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, index=True)  # UTC, stored without tz info
    category: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(128))
    details: Mapped[dict[str, Any]] = mapped_column(JSON)
    session_id: Mapped[int | None] = mapped_column(Integer, index=True)
    app_version: Mapped[str] = mapped_column(String(32))


@event.listens_for(AuditLog, "before_update")
def _refuse_update(mapper: Any, connection: Any, target: AuditLog) -> None:
    raise AuditLogImmutableError("Audit log entries cannot be modified")


@event.listens_for(AuditLog, "before_delete")
def _refuse_delete(mapper: Any, connection: Any, target: AuditLog) -> None:
    raise AuditLogImmutableError("Audit log entries cannot be deleted")
