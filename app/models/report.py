"""Saved PDF reports (stage 12). One row per generated report; regenerating creates a new version and never
overwrites a finalized one. The searchable text lives in an FTS5 virtual table created in the migration."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("diagnostic_sessions.id"), index=True)
    report_id: Mapped[str] = mapped_column(String(64), index=True)  # human id, e.g. 20261112-12-v1
    version: Mapped[int] = mapped_column(Integer, default=1)
    language: Mapped[str] = mapped_column(String(4))
    technician: Mapped[str] = mapped_column(String(120), default="")
    vin: Mapped[str] = mapped_column(String(32), default="", index=True)
    file_path: Mapped[str] = mapped_column(Text)
    file_hash: Mapped[str] = mapped_column(String(64))
    finalized: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)  # UTC
