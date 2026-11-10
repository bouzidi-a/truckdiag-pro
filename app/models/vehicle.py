"""A vehicle the workshop works on (stage 08). The VIN is kept as given; its check digit is only a warning."""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Vehicle(Base):
    __tablename__ = "vehicles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vin: Mapped[str | None] = mapped_column(String(32), index=True)
    make: Mapped[str] = mapped_column(String(80), default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    model_year: Mapped[int | None] = mapped_column(Integer)
    engine: Mapped[str] = mapped_column(String(120), default="")
    gearbox: Mapped[str] = mapped_column(String(120), default="")
    brake_system: Mapped[str] = mapped_column(String(120), default="")
    registration: Mapped[str] = mapped_column(String(32), default="")
    profile_id: Mapped[int | None] = mapped_column(Integer)  # stage 09: selected vehicle profile (vehicle_profiles.id)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
