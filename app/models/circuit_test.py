"""Circuit test runs (stage 10). One row per completed circuit assistant run, linked to a session and, through
the session's test plan, to the test step and measurements it produced."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class CircuitTest(Base):
    __tablename__ = "circuit_tests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("diagnostic_sessions.id"), index=True)
    test_step_id: Mapped[int | None] = mapped_column(ForeignKey("test_steps.id", ondelete="SET NULL"))
    template_key: Mapped[str] = mapped_column(String(80))
    component: Mapped[str] = mapped_column(String(160), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    result: Mapped[str] = mapped_column(String(16), default="")  # pass / fail / inconclusive
    started_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
