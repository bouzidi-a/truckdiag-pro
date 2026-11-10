"""Generic measurements taken during a session (stage 08). Stages 10/11 add specialized templates on top."""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Measurement(Base):
    __tablename__ = "measurements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("diagnostic_sessions.id"), index=True)
    test_step_id: Mapped[int | None] = mapped_column(ForeignKey("test_steps.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(120))
    value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(24), default="")
    expected_min: Mapped[float | None] = mapped_column(Float)
    expected_max: Mapped[float | None] = mapped_column(Float)
    method: Mapped[str] = mapped_column(String(80), default="")  # multimeter, pressure gauge, …
    outcome: Mapped[str] = mapped_column(String(16), default="")  # pass / fail / inconclusive
    recorded_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
