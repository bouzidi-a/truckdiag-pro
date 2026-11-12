"""Air/brake assistant records (stage 11): procedure runs and per-wheel brake records, linked to a session."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AirBrakeTest(Base):
    __tablename__ = "air_brake_tests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("diagnostic_sessions.id"), index=True)
    test_step_id: Mapped[int | None] = mapped_column(ForeignKey("test_steps.id", ondelete="SET NULL"))
    type: Mapped[str] = mapped_column(String(32))  # build_up / leak_down_* / compressor / air_dryer / reservoir
    summary: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[str] = mapped_column(String(16), default="")  # pass / fail / inconclusive / recorded
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # procedure inputs/outputs (kPa, seconds …)
    started_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class BrakeWheelRecord(Base):
    __tablename__ = "brake_wheel_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("diagnostic_sessions.id"), index=True)
    axle: Mapped[int] = mapped_column(Integer)
    side: Mapped[str] = mapped_column(String(8))  # left / right
    chamber_type: Mapped[str] = mapped_column(String(16), default="")
    stroke_mm: Mapped[float | None] = mapped_column(Float)
    slack_type: Mapped[str] = mapped_column(String(16), default="")  # automatic / manual
    free_stroke_mm: Mapped[float | None] = mapped_column(Float)
    result: Mapped[str] = mapped_column(String(16), default="")
    recorded_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
