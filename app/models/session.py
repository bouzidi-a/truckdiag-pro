"""A diagnostic session: one vehicle visit (stage 08). Links the scans, recordings and steps of one job."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DiagnosticSession(Base):
    __tablename__ = "diagnostic_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id"), index=True)
    technician_id: Mapped[int | None] = mapped_column(ForeignKey("technicians.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime, index=True)  # UTC
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    customer_name: Mapped[str] = mapped_column(String(120), default="")
    customer_phone: Mapped[str] = mapped_column(String(40), default="")
    complaint: Mapped[str] = mapped_column(Text, default="")
    warning_lamps_reported: Mapped[str] = mapped_column(Text, default="")
    driving_conditions: Mapped[str] = mapped_column(Text, default="")
    fault_frequency: Mapped[str] = mapped_column(String(16), default="")  # always / intermittent / once
    environmental_conditions: Mapped[str] = mapped_column(Text, default="")
    odometer_km: Mapped[int | None] = mapped_column(Integer)
    engine_hours: Mapped[float | None] = mapped_column(Float)
    is_training: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open / closed
    original_snapshot_id: Mapped[int | None] = mapped_column(Integer)  # stage 04 pre-repair scan
    post_repair_snapshot_id: Mapped[int | None] = mapped_column(Integer)
