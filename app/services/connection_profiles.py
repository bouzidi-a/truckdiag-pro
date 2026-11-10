"""Connector catalog (seeded definitions, adapter cables) and saved connection profiles (stage 03).

Seed loading is idempotent and versioned: definitions from ``databases/seed/*.yaml`` are written when the table
holds an older ``seed_version`` (or nothing); user-defined cables are never touched by the seed loader. Only
user-defined cables can be edited or deleted; a preset can be copied into a user cable.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.communication.connectors.cable import AdapterCable, load_cable_seed
from app.communication.connectors.model import DiagnosticConnector, load_connector_seed
from app.models import AdapterCableRow, ConnectionProfile, ConnectionTest, DiagnosticConnectorRow
from app.services.audit import AuditCategory, AuditService
from app.services.db import Database

log = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class CatalogError(ValueError):
    """Invalid catalog operation (unknown id, editing a preset, duplicate name …)."""


class ConnectorCatalog:
    def __init__(self, db: Database, audit: AuditService | None = None) -> None:
        self._db = db
        self._audit = audit

    # --- seed ---

    def load_seed(self, connectors_file: Path | None = None, cables_file: Path | None = None) -> dict[str, int]:
        """Write seed definitions newer than the stored ones. Returns how many rows were written per table."""
        connector_seed = load_connector_seed(connectors_file)
        cable_seed = load_cable_seed(cables_file)
        written = {"connectors": 0, "cables": 0}
        with self._db.session() as session:
            for connector in connector_seed.connectors:
                row = session.get(DiagnosticConnectorRow, connector.connector_id)
                if row is not None and row.seed_version >= connector_seed.seed_version:
                    continue
                values = {
                    "connector_name": connector.connector_name,
                    "connector_standard": connector.connector_standard,
                    "number_of_pins": connector.number_of_pins,
                    "support_level": connector.support_level.value,
                    "pin_map": [p.model_dump(mode="json") for p in connector.pin_map],
                    "definition": connector.model_dump(mode="json"),
                    "source": connector.source,
                    "verification": connector.verification.value,
                    "seed_version": connector_seed.seed_version,
                }
                if row is None:
                    session.add(DiagnosticConnectorRow(connector_id=connector.connector_id, **values))
                else:
                    for key, value in values.items():
                        setattr(row, key, value)
                written["connectors"] += 1
            for cable in cable_seed.cables:
                row = session.get(AdapterCableRow, cable.cable_id)
                if row is not None and (row.user_defined or (row.seed_version or 0) >= cable_seed.seed_version):
                    continue
                self._write_cable(session, row, cable, cable_seed.seed_version)
                written["cables"] += 1
        if any(written.values()):
            log.info("Connector seed loaded: %s", written)
        return written

    @staticmethod
    def _write_cable(session: Any, row: AdapterCableRow | None, cable: AdapterCable, seed_version: int | None) -> None:
        values = {
            "name": cable.name,
            "vehicle_connector_id": cable.vehicle_connector_id,
            "interface_connector": cable.interface_connector.value,
            "mapping": [m.model_dump(mode="json") for m in cable.mapping],
            "supplies_interface_power": cable.supplies_interface_power,
            "definition": cable.model_dump(mode="json"),
            "notes": cable.notes,
            "source": cable.source,
            "user_defined": cable.user_defined,
            "seed_version": seed_version,
            "updated_at": _utc_now(),
        }
        if row is None:
            session.add(AdapterCableRow(cable_id=cable.cable_id, **values))
        else:
            for key, value in values.items():
                setattr(row, key, value)

    # --- connectors ---

    def connectors(self) -> list[DiagnosticConnector]:
        """Fully supported connectors first, then definitions only."""
        with self._db.session() as session:
            rows = session.scalars(select(DiagnosticConnectorRow)).all()
            items = [DiagnosticConnector.model_validate(row.definition) for row in rows]
        return sorted(items, key=lambda c: (not c.is_supported, c.connector_id))

    def connector(self, connector_id: str) -> DiagnosticConnector:
        with self._db.session() as session:
            row = session.get(DiagnosticConnectorRow, connector_id)
            if row is None:
                raise CatalogError(f"Unknown connector {connector_id!r}")
            return DiagnosticConnector.model_validate(row.definition)

    # --- cables ---

    def cables(self, connector_id: str | None = None) -> list[AdapterCable]:
        with self._db.session() as session:
            rows = session.scalars(select(AdapterCableRow)).all()
            items = [AdapterCable.model_validate(row.definition) for row in rows]
        if connector_id is not None:
            items = [c for c in items if c.fits(connector_id)]
        return sorted(items, key=lambda c: (c.user_defined, c.name.lower()))

    def cable(self, cable_id: str) -> AdapterCable:
        with self._db.session() as session:
            row = session.get(AdapterCableRow, cable_id)
            if row is None:
                raise CatalogError(f"Unknown cable {cable_id!r}")
            return AdapterCable.model_validate(row.definition)

    def new_cable_id(self, name: str) -> str:
        base = "user_" + (re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "cable")[:40]
        existing = {c.cable_id for c in self.cables()}
        candidate, number = base, 2
        while candidate in existing:
            candidate, number = f"{base}_{number}", number + 1
        return candidate

    def save_user_cable(self, cable: AdapterCable) -> AdapterCable:
        """Create or replace a user-defined cable (presets cannot be changed)."""
        cable = cable.model_copy(update={"user_defined": True})
        with self._db.session() as session:
            row = session.get(AdapterCableRow, cable.cable_id)
            if row is not None and not row.user_defined:
                raise CatalogError("Preset cables cannot be changed; copy them first")
            created = row is None
            self._write_cable(session, row, cable, None)
        self._record("cable_created" if created else "cable_changed", {"cable_id": cable.cable_id, "name": cable.name,
                     "mapping": [m.model_dump(mode="json") for m in cable.mapping],
                     "supplies_interface_power": cable.supplies_interface_power})
        return cable

    def copy_cable(self, cable_id: str, name: str) -> AdapterCable:
        original = self.cable(cable_id)
        copy = original.model_copy(
            update={
                "cable_id": self.new_cable_id(name),
                "name": name,
                "user_defined": True,
                "source": f"User copy of {original.cable_id}",
                "notes_key": None,
            }
        )
        return self.save_user_cable(copy)

    def delete_user_cable(self, cable_id: str) -> None:
        with self._db.session() as session:
            row = session.get(AdapterCableRow, cable_id)
            if row is None:
                raise CatalogError(f"Unknown cable {cable_id!r}")
            if not row.user_defined:
                raise CatalogError("Preset cables cannot be deleted")
            session.delete(row)
        self._record("cable_deleted", {"cable_id": cable_id})

    def _record(self, action: str, details: dict[str, Any]) -> None:
        if self._audit is not None:
            self._audit.record(AuditCategory.USER_ACTION, action, details)


@dataclass(frozen=True)
class ProfileData:
    id: int | None
    name: str
    connector_id: str
    cable_id: str
    interface_type: str
    channel: str
    bitrate: int
    termination: bool = False
    notes: str = ""
    last_used_at: datetime | None = None
    device: str | None = None  # stage 07: real adapter channel


def _profile_data(row: ConnectionProfile) -> ProfileData:
    return ProfileData(
        id=row.id,
        name=row.name,
        connector_id=row.connector_id,
        cable_id=row.cable_id,
        interface_type=row.interface_type,
        channel=row.channel,
        bitrate=row.bitrate,
        termination=row.termination,
        notes=row.notes,
        last_used_at=row.last_used_at,
        device=row.device,
    )


class ConnectionProfiles:
    """Saved set-ups. Loading a profile never connects by itself: the checklist is always shown."""

    def __init__(self, db: Database, audit: AuditService, clock: Callable[[], datetime] = _utc_now) -> None:
        self._db = db
        self._audit = audit
        self._clock = clock

    def save(self, profile: ProfileData) -> ProfileData:
        """Create a profile, or overwrite the one with the same name."""
        name = profile.name.strip()
        if not name:
            raise CatalogError("A profile needs a name")
        with self._db.session() as session:
            row = session.scalars(select(ConnectionProfile).where(ConnectionProfile.name == name)).first()
            if row is None:
                row = ConnectionProfile(name=name, created_at=self._clock())
                session.add(row)
            row.connector_id = profile.connector_id
            row.cable_id = profile.cable_id
            row.interface_type = profile.interface_type
            row.channel = profile.channel
            row.bitrate = profile.bitrate
            row.termination = profile.termination
            row.notes = profile.notes
            row.device = profile.device
            session.flush()
            saved = _profile_data(row)
        self._audit.record(AuditCategory.USER_ACTION, "profile_saved", _audit_details(saved))
        return saved

    def list(self) -> list[ProfileData]:
        with self._db.session() as session:
            rows = session.scalars(select(ConnectionProfile).order_by(ConnectionProfile.name)).all()
            return [_profile_data(row) for row in rows]

    def get(self, profile_id: int) -> ProfileData:
        with self._db.session() as session:
            row = session.get(ConnectionProfile, profile_id)
            if row is None:
                raise CatalogError(f"Unknown profile {profile_id}")
            return _profile_data(row)

    def delete(self, profile_id: int) -> None:
        with self._db.session() as session:
            row = session.get(ConnectionProfile, profile_id)
            if row is None:
                raise CatalogError(f"Unknown profile {profile_id}")
            name = row.name
            session.delete(row)
        self._audit.record(AuditCategory.USER_ACTION, "profile_deleted", {"profile_id": profile_id, "name": name})

    def mark_used(self, profile_id: int) -> None:
        with self._db.session() as session:
            row = session.get(ConnectionProfile, profile_id)
            if row is not None:
                row.last_used_at = self._clock()

    def last_used(self) -> ProfileData | None:
        with self._db.session() as session:
            row = session.scalars(
                select(ConnectionProfile)
                .where(ConnectionProfile.last_used_at.is_not(None))
                .order_by(ConnectionProfile.last_used_at.desc(), ConnectionProfile.id.desc())
            ).first()
            return _profile_data(row) if row else None


def _audit_details(profile: ProfileData) -> dict[str, Any]:
    return {
        "profile_id": profile.id,
        "name": profile.name,
        "connector_id": profile.connector_id,
        "cable_id": profile.cable_id,
        "interface": profile.interface_type,
        "channel": profile.channel,
        "bitrate": profile.bitrate,
        "termination": profile.termination,
    }


def record_connection_test(
    db: Database,
    test_type: str,
    result: str,
    details: dict[str, Any],
    profile_id: int | None = None,
    session_id: int | None = None,
    started_at: datetime | None = None,
) -> int:
    """Store one connection-test run in ``connection_tests``."""
    with db.session() as session:
        row = ConnectionTest(
            session_id=session_id,
            profile_id=profile_id,
            test_type=test_type,
            started_at=started_at or _utc_now(),
            result=result,
            details=details,
        )
        session.add(row)
        session.flush()
        return row.id
