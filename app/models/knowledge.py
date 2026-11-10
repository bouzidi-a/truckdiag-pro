"""Fault-code knowledge models (stage 04).

Starter and imported knowledge is deliberately separate from ECU-reported DTC
evidence.  Every row carries provenance and a verification status.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class FmiDefinition(Base):
    __tablename__ = "fmi_definitions"

    fmi: Mapped[int] = mapped_column(Integer, primary_key=True)
    name_en: Mapped[str] = mapped_column(String(160))
    name_fr: Mapped[str] = mapped_column(String(160))
    description_en: Mapped[str] = mapped_column(Text)
    description_fr: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    seed_version: Mapped[int] = mapped_column(Integer)


class SpnDefinition(Base):
    __tablename__ = "spn_definitions"

    spn: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name_en: Mapped[str] = mapped_column(String(200))
    name_fr: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str | None] = mapped_column(String(48))
    system: Mapped[str] = mapped_column(String(48))
    source: Mapped[str] = mapped_column(Text)
    source_reference: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(String(40))
    licence_note: Mapped[str] = mapped_column(Text, default="")
    user_entered: Mapped[bool] = mapped_column(Boolean, default=False)
    seed_version: Mapped[int | None] = mapped_column(Integer)


class FaultGuidance(Base):
    __tablename__ = "fault_guidance"
    __table_args__ = (UniqueConstraint("spn", "fmi", "profile", name="uq_fault_guidance_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    spn: Mapped[int] = mapped_column(Integer, index=True)
    fmi: Mapped[int | None] = mapped_column(Integer, index=True)  # null means any FMI
    profile: Mapped[str] = mapped_column(String(80), default="")
    severity: Mapped[str] = mapped_column(String(32))
    affected_system: Mapped[str] = mapped_column(String(48))
    diagnostic_categories: Mapped[list[str]] = mapped_column(JSON)
    checks_en: Mapped[list[str]] = mapped_column(JSON)
    checks_fr: Mapped[list[str]] = mapped_column(JSON)
    tools_en: Mapped[list[str]] = mapped_column(JSON)
    tools_fr: Mapped[list[str]] = mapped_column(JSON)
    warnings_en: Mapped[list[str]] = mapped_column(JSON)
    warnings_fr: Mapped[list[str]] = mapped_column(JSON)
    related_spns: Mapped[list[int]] = mapped_column(JSON)
    wiring_diagram_reference: Mapped[str | None] = mapped_column(Text)
    service_manual_reference: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(String(40))
    seed_version: Mapped[int | None] = mapped_column(Integer)
    profile_key: Mapped[str | None] = mapped_column(String(80), index=True)  # stage 09: brand-specific rows


class UserNote(Base):
    __tablename__ = "user_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int | None] = mapped_column(Integer, index=True)
    vehicle_id: Mapped[int | None] = mapped_column(Integer, index=True)
    spn: Mapped[int] = mapped_column(Integer, index=True)
    fmi: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
