from datetime import datetime

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class CanLog(Base):
    """One raw CAN recording (BLF file in the data folder)."""

    __tablename__ = "can_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int | None] = mapped_column(Integer, index=True)  # diagnostic sessions arrive in stage 08
    interface: Mapped[str] = mapped_column(String(64))
    channel: Mapped[str] = mapped_column(String(16))
    bitrate: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime, index=True)  # UTC
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    file_path: Mapped[str] = mapped_column(String(1024))
    frame_count: Mapped[int] = mapped_column(Integer, default=0)
    connection_profile_id: Mapped[int | None] = mapped_column(Integer)  # stage 03: profile used, if any
