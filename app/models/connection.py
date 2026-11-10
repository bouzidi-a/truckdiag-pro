"""Connector definitions, adapter cables, connection profiles and connection tests (stage 03)."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DiagnosticConnectorRow(Base):
    """One connector definition (seed data). ``definition`` is the full validated definition as JSON."""

    __tablename__ = "diagnostic_connectors"

    connector_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    connector_name: Mapped[str] = mapped_column(String(120))
    connector_standard: Mapped[str] = mapped_column(String(120))
    number_of_pins: Mapped[int | None] = mapped_column(Integer)
    support_level: Mapped[str] = mapped_column(String(32))
    pin_map: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    definition: Mapped[dict[str, Any]] = mapped_column(JSON)
    source: Mapped[str] = mapped_column(Text)
    verification: Mapped[str] = mapped_column(String(32))
    seed_version: Mapped[int] = mapped_column(Integer)


class AdapterCableRow(Base):
    """One adapter cable: seed presets (``user_defined`` false) and the user's own cables."""

    __tablename__ = "adapter_cables"

    cable_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    vehicle_connector_id: Mapped[str] = mapped_column(String(64))
    interface_connector: Mapped[str] = mapped_column(String(32))
    mapping: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    supplies_interface_power: Mapped[bool] = mapped_column(Boolean, default=False)
    definition: Mapped[dict[str, Any]] = mapped_column(JSON)
    notes: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(Text)
    user_defined: Mapped[bool] = mapped_column(Boolean, default=False)
    seed_version: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime)  # UTC


class ConnectionProfile(Base):
    """A saved connection set-up: connector + cable + interface + channel + bitrate."""

    __tablename__ = "connection_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    connector_id: Mapped[str] = mapped_column(String(64))
    cable_id: Mapped[str] = mapped_column(String(64))
    interface_type: Mapped[str] = mapped_column(String(64))
    channel: Mapped[str] = mapped_column(String(32))
    bitrate: Mapped[int] = mapped_column(Integer)
    termination: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    device: Mapped[str | None] = mapped_column(String(80))  # stage 07: real adapter channel
    created_at: Mapped[datetime] = mapped_column(DateTime)  # UTC
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)  # UTC


class ConnectionTest(Base):
    """One connector/connection test run (presence, CAN H/L check, voltage, wizard checks, auto-detect)."""

    __tablename__ = "connection_tests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int | None] = mapped_column(Integer, index=True)  # diagnostic sessions arrive in stage 08
    profile_id: Mapped[int | None] = mapped_column(ForeignKey("connection_profiles.id", ondelete="SET NULL"))
    test_type: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[datetime] = mapped_column(DateTime, index=True)  # UTC
    result: Mapped[str] = mapped_column(String(32))
    details: Mapped[dict[str, Any]] = mapped_column(JSON)
