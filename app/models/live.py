"""Live-data definitions cache, recordings, samples and markers (stage 06)."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class LiveParameter(Base):
    """Cache of the signal definitions in use (seed and loaded DBC), so recordings stay readable later."""

    __tablename__ = "live_parameters"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    spn: Mapped[int | None] = mapped_column(Integer, index=True)
    pgn: Mapped[int] = mapped_column(Integer)
    name_en: Mapped[str] = mapped_column(String(200))
    name_fr: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str] = mapped_column(String(24))
    valid_min: Mapped[float | None] = mapped_column(Float)
    valid_max: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(Text)
    verification: Mapped[str] = mapped_column(String(40))


class Recording(Base):
    __tablename__ = "recordings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int | None] = mapped_column(Integer, index=True)  # diagnostic sessions arrive in stage 08
    started_at: Mapped[datetime] = mapped_column(DateTime, index=True)  # UTC
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    can_log_id: Mapped[int | None] = mapped_column(ForeignKey("can_logs.id", ondelete="SET NULL"))
    notes: Mapped[str] = mapped_column(Text, default="")
    is_training: Mapped[bool] = mapped_column(Boolean, default=False)
    sample_count: Mapped[int] = mapped_column(Integer, default=0)


class LiveSample(Base):
    __tablename__ = "live_samples"
    __table_args__ = (Index("ix_live_samples_recording_id_ts", "recording_id", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recording_id: Mapped[int] = mapped_column(ForeignKey("recordings.id", ondelete="CASCADE"))
    ts: Mapped[float] = mapped_column(Float)  # seconds since the recording started
    sa: Mapped[int] = mapped_column(Integer)
    spn: Mapped[int | None] = mapped_column(Integer, index=True)
    signal: Mapped[str] = mapped_column(String(80))
    value: Mapped[float | None] = mapped_column(Float)  # definition unit (kPa for pressures)
    status: Mapped[str] = mapped_column(String(16))


class RecordingMarker(Base):
    __tablename__ = "recording_markers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recording_id: Mapped[int] = mapped_column(ForeignKey("recordings.id", ondelete="CASCADE"), index=True)
    ts: Mapped[float] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text)
