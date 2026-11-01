"""Training attempts in Learning mode (stage 05). Always flagged ``is_training``."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class TrainingAttempt(Base):
    __tablename__ = "training_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scenario_id: Mapped[str] = mapped_column(String(80), index=True)
    scenario_version: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime, index=True)  # UTC
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)  # UTC
    answers: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    hints_shown: Mapped[int] = mapped_column(Integer, default=0)
    score: Mapped[int | None] = mapped_column(Integer)  # not scored automatically yet
    is_training: Mapped[bool] = mapped_column(Boolean, default=True)
