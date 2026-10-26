"""One DTC as reported by an ECU in a DM1 (active) or DM2 (previously active) message (stage 02)."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DtcReading(Base):
    __tablename__ = "dtc_readings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int | None] = mapped_column(Integer, index=True)  # diagnostic sessions arrive in stage 08
    ecu_id: Mapped[int] = mapped_column(ForeignKey("ecus.id"), index=True)
    dm_type: Mapped[str] = mapped_column(String(3))  # "DM1" or "DM2"
    spn: Mapped[int] = mapped_column(Integer, index=True)
    fmi: Mapped[int] = mapped_column(Integer, index=True)
    oc: Mapped[int] = mapped_column(Integer)  # 127 = not available
    cm: Mapped[int] = mapped_column(Integer)  # 1 = legacy SPN format, requires verification (D16)
    lamp_status: Mapped[dict[str, Any]] = mapped_column(JSON)
    raw: Mapped[bytes] = mapped_column(LargeBinary)  # the 4 DTC bytes as received
    read_at: Mapped[datetime] = mapped_column(DateTime, index=True)  # UTC
