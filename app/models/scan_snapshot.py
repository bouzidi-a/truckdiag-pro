"""Immutable diagnostic scan snapshots."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, event, false
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ScanSnapshotImmutableError(RuntimeError):
    """Raised when an immutable scan snapshot is changed or deleted."""


class ScanSnapshot(Base):
    __tablename__ = "scan_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int | None] = mapped_column(Integer, index=True)
    connection_id: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    payload_hash: Mapped[str] = mapped_column(String(64), unique=True)
    is_training: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # stage 05


@event.listens_for(ScanSnapshot, "before_update")
def _refuse_update(mapper: Any, connection: Any, target: ScanSnapshot) -> None:
    raise ScanSnapshotImmutableError("Scan snapshots cannot be modified")


@event.listens_for(ScanSnapshot, "before_delete")
def _refuse_delete(mapper: Any, connection: Any, target: ScanSnapshot) -> None:
    raise ScanSnapshotImmutableError("Scan snapshots cannot be deleted")
