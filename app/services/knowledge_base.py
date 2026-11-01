"""Validated, versioned fault knowledge and lookup service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from app.models import FaultGuidance, FmiDefinition, SpnDefinition, UserNote
from app.services.db import Database
from app.services.wording import validate_safe_text

SEED_DIR = Path(__file__).resolve().parents[2] / "databases" / "seed"
Verification = Literal["verified", "requires_oem_verification", "user_entered"]


class FmiSeedRow(BaseModel):
    fmi: int = Field(ge=0, le=31)
    name_en: str = Field(min_length=1)
    name_fr: str = Field(min_length=1)
    description_en: str = Field(min_length=1)
    description_fr: str = Field(min_length=1)
    source: str = Field(min_length=1)


class SpnSeedRow(BaseModel):
    spn: int = Field(ge=0)
    name_en: str = Field(min_length=1)
    name_fr: str = Field(min_length=1)
    unit: str | None = None
    system: str = Field(min_length=1)
    source: str = Field(min_length=1)
    source_reference: str | None = None
    verification_status: Verification
    licence_note: str = ""


class GuidanceSeedRow(BaseModel):
    spn: int = Field(ge=0)
    fmi: int | None = Field(default=None, ge=0, le=31)
    profile: str = ""
    severity: Literal["informational", "warning", "critical", "safety-critical"]
    affected_system: str
    diagnostic_categories: list[str]
    checks_en: list[str]
    checks_fr: list[str]
    tools_en: list[str] = []
    tools_fr: list[str] = []
    warnings_en: list[str] = []
    warnings_fr: list[str] = []
    related_spns: list[int] = []
    wiring_diagram_reference: str | None = None
    service_manual_reference: str | None = None
    source: str = Field(min_length=1)
    verification_status: Verification

    @model_validator(mode="after")
    def safe_wording(self) -> GuidanceSeedRow:
        validate_safe_text(
            self.checks_en + self.checks_fr + self.tools_en + self.tools_fr + self.warnings_en + self.warnings_fr
        )
        return self


class FmiSeed(BaseModel):
    seed_version: int = Field(gt=0)
    definitions: list[FmiSeedRow]

    @model_validator(mode="after")
    def complete(self) -> FmiSeed:
        if {row.fmi for row in self.definitions} != set(range(32)):
            raise ValueError("FMI seed must contain exactly FMI 0 through 31")
        return self


class SpnSeed(BaseModel):
    seed_version: int = Field(gt=0)
    definitions: list[SpnSeedRow]


class GuidanceSeed(BaseModel):
    seed_version: int = Field(gt=0)
    guidance: list[GuidanceSeedRow]


@dataclass(frozen=True)
class SeedLoadResult:
    written: int
    skipped: int
    conflicts: int


def _load(path: Path, model: type[BaseModel]) -> BaseModel:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return model.model_validate(data)


class KnowledgeBase:
    def __init__(self, db: Database) -> None:
        self._db = db

    def load_seed(
        self,
        fmi_file: Path | None = None,
        spn_file: Path | None = None,
        guidance_file: Path | None = None,
    ) -> SeedLoadResult:
        fmis = _load(fmi_file or SEED_DIR / "fmi.yaml", FmiSeed)
        spns = _load(spn_file or SEED_DIR / "spn_starter.yaml", SpnSeed)
        guidance = _load(guidance_file or SEED_DIR / "guidance_starter.yaml", GuidanceSeed)
        assert isinstance(fmis, FmiSeed) and isinstance(spns, SpnSeed) and isinstance(guidance, GuidanceSeed)
        written = skipped = conflicts = 0
        with self._db.session() as session:
            for item in fmis.definitions:
                row = session.get(FmiDefinition, item.fmi)
                if row is not None and row.seed_version >= fmis.seed_version:
                    skipped += 1
                    continue
                values = item.model_dump() | {"seed_version": fmis.seed_version}
                if row is None:
                    session.add(FmiDefinition(**values))
                else:
                    for key, value in values.items():
                        setattr(row, key, value)
                written += 1
            for item in spns.definitions:
                row = session.get(SpnDefinition, item.spn)
                if row is not None and (row.user_entered or row.verification_status == "verified"):
                    conflicts += 1
                    continue
                if row is not None and (row.seed_version or 0) >= spns.seed_version:
                    skipped += 1
                    continue
                values = item.model_dump() | {
                    "seed_version": spns.seed_version,
                    "user_entered": False,
                }
                if row is None:
                    session.add(SpnDefinition(**values))
                else:
                    for key, value in values.items():
                        setattr(row, key, value)
                written += 1
            for item in guidance.guidance:
                row = session.scalar(
                    select(FaultGuidance).where(
                        FaultGuidance.spn == item.spn,
                        FaultGuidance.fmi == item.fmi,
                        FaultGuidance.profile == item.profile,
                    )
                )
                if row is not None and row.verification_status in ("verified", "user_entered"):
                    conflicts += 1
                    continue
                if row is not None and (row.seed_version or 0) >= guidance.seed_version:
                    skipped += 1
                    continue
                values = item.model_dump() | {"seed_version": guidance.seed_version}
                if row is None:
                    session.add(FaultGuidance(**values))
                else:
                    for key, value in values.items():
                        setattr(row, key, value)
                written += 1
        return SeedLoadResult(written, skipped, conflicts)

    def fmi(self, number: int) -> FmiDefinition | None:
        with self._db.session() as session:
            row = session.get(FmiDefinition, number)
            if row is not None:
                session.expunge(row)
            return row

    def spn(self, number: int) -> SpnDefinition | None:
        with self._db.session() as session:
            row = session.get(SpnDefinition, number)
            if row is not None:
                session.expunge(row)
            return row

    def guidance(self, spn: int, fmi: int, profile: str | None = None) -> FaultGuidance | None:
        with self._db.session() as session:
            rows = session.scalars(select(FaultGuidance).where(FaultGuidance.spn == spn)).all()
            candidates = [
                row for row in rows if row.fmi in (None, fmi) and row.profile in ("", profile or "")
            ]
            candidates.sort(key=lambda row: (row.profile == (profile or ""), row.fmi == fmi), reverse=True)
            row = candidates[0] if candidates else None
            if row is not None:
                session.expunge(row)
            return row

    # --- user notes on a fault (stage 08 links them to sessions and vehicles) ---

    def add_note(self, spn: int, fmi: int, note: str, session_id: int | None = None) -> UserNote:
        text = note.strip()
        if not text:
            raise ValueError("A note cannot be empty")
        with self._db.session() as session:
            row = UserNote(session_id=session_id, spn=spn, fmi=fmi, note=text,
                           created_at=datetime.now(UTC).replace(tzinfo=None), metadata_json={})
            session.add(row)
            session.flush()
            session.expunge(row)
            return row

    def notes(self, spn: int, fmi: int) -> list[UserNote]:
        with self._db.session() as session:
            rows = session.scalars(
                select(UserNote).where(UserNote.spn == spn, UserNote.fmi == fmi).order_by(UserNote.id)
            ).all()
            for row in rows:
                session.expunge(row)
            return list(rows)
