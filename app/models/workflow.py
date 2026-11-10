"""Workflow steps of a session (stage 08). Strict order (owner decision 2026-11-10): one row per step, in order."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class WorkflowStep(Base):
    __tablename__ = "workflow_steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("diagnostic_sessions.id"), index=True)
    step_key: Mapped[str] = mapped_column(String(40))
    order_index: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending / done
    technician_id: Mapped[int | None] = mapped_column(Integer)
    result: Mapped[str] = mapped_column(String(32), default="")  # ok / issue_found / not_applicable
    notes: Mapped[str] = mapped_column(Text, default="")
    done_at: Mapped[datetime | None] = mapped_column(DateTime)  # UTC
