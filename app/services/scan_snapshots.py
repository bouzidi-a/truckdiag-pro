"""Canonical, immutable snapshots of the ECU and DM state for one connection."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from app.models import ScanSnapshot
from app.protocols.j1939.dm import DiagnosticMessage
from app.services.audit import AuditCategory, AuditService
from app.services.db import Database
from app.services.ecu_discovery import EcuDiscovery, EcuInfo


def _utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _dm_payload(dm: DiagnosticMessage | None) -> dict[str, Any] | None:
    if dm is None:
        return None
    return {
        "dm_type": dm.dm_type.value,
        "source_address": dm.source_address,
        "lamps": dm.lamps.as_dict(),
        "dtcs": [
            {"spn": dtc.spn, "fmi": dtc.fmi, "oc": dtc.oc, "cm": dtc.cm, "raw": dtc.raw.hex()}
            for dtc in dm.dtcs
        ],
        "raw": dm.raw.hex(),
        "timestamp": dm.timestamp,
    }


def _ecu_payload(ecu: EcuInfo) -> dict[str, Any]:
    return {
        "source_address": ecu.source_address,
        "preferred": ecu.preferred.i18n_key if ecu.preferred else None,
        "name": ecu.name.hex if ecu.name else None,
        "identification": ecu.identification,
        "frames": ecu.frames,
        "frames_per_second": ecu.frames_per_second,
        "last_seen": ecu.last_seen,
        "dm1": _dm_payload(ecu.dm1),
        "dm2": _dm_payload(ecu.dm2),
    }


def canonical_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


@dataclass(frozen=True)
class SavedScanSnapshot:
    id: int
    connection_id: str
    created_at: datetime
    payload: dict[str, Any]
    payload_hash: str


class ScanSnapshotService:
    def __init__(
        self,
        db: Database,
        audit: AuditService,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._db = db
        self._audit = audit
        self._clock = clock

    def save_current(
        self,
        discovery: EcuDiscovery,
        *,
        connection_id: str,
        session_id: int | None = None,
        is_training: bool = False,
    ) -> SavedScanSnapshot:
        return self.save(discovery.snapshot(), connection_id=connection_id, session_id=session_id,
                         is_training=is_training)

    def save(
        self,
        ecus: Sequence[EcuInfo],
        *,
        connection_id: str,
        session_id: int | None = None,
        is_training: bool = False,
    ) -> SavedScanSnapshot:
        if not connection_id:
            raise ValueError("connection_id is required")
        created_at = self._clock()
        payload = {
            "connection_id": connection_id,
            "created_at": created_at.isoformat(),
            "is_training": is_training,
            "ecus": [_ecu_payload(ecu) for ecu in sorted(ecus, key=lambda item: item.source_address)],
        }
        digest = hashlib.sha256(canonical_bytes(payload)).hexdigest()
        row = ScanSnapshot(
            session_id=session_id,
            connection_id=connection_id,
            created_at=created_at,
            payload=payload,
            payload_hash=digest,
            is_training=is_training,
        )
        with self._db.session() as session:
            session.add(row)
            session.flush()
            result = SavedScanSnapshot(row.id, connection_id, created_at, payload, digest)
        self._audit.record(
            AuditCategory.SCAN,
            "scan_snapshot_saved",
            {"snapshot_id": result.id, "connection_id": connection_id, "payload_hash": digest, "ecus": len(ecus)},
            session_id,
        )
        return result

    def get(self, snapshot_id: int) -> SavedScanSnapshot | None:
        with self._db.session() as session:
            row = session.get(ScanSnapshot, snapshot_id)
            if row is None:
                return None
            return SavedScanSnapshot(row.id, row.connection_id or "", row.created_at, dict(row.payload), row.payload_hash)

    def latest_for_connection(self, connection_id: str) -> SavedScanSnapshot | None:
        with self._db.session() as session:
            row = session.scalars(
                select(ScanSnapshot)
                .where(ScanSnapshot.connection_id == connection_id)
                .order_by(ScanSnapshot.id.desc())
                .limit(1)
            ).first()
            if row is None:
                return None
            return SavedScanSnapshot(row.id, connection_id, row.created_at, dict(row.payload), row.payload_hash)
