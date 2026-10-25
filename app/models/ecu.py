"""ECUs found on the bus during one connection (stage 02)."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Ecu(Base):
    __tablename__ = "ecus"
    __table_args__ = (Index("ix_ecus_session_id_source_address", "session_id", "source_address"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int | None] = mapped_column(Integer)  # diagnostic sessions arrive in stage 08
    source_address: Mapped[int] = mapped_column(Integer)
    # 64-bit J1939 NAME as 16 hex digits (bit 63 does not fit SQLite's signed integer)
    name_raw: Mapped[str | None] = mapped_column(String(16))
    manufacturer_code: Mapped[int | None] = mapped_column(Integer)
    function: Mapped[int | None] = mapped_column(Integer)
    identification: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    first_seen: Mapped[datetime] = mapped_column(DateTime)  # UTC
    last_seen: Mapped[datetime] = mapped_column(DateTime)  # UTC
