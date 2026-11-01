"""Immutable scan snapshots (stage 04) and the engine's grouping of a whole ECU list."""

from datetime import datetime

import pytest

from app.models import ScanSnapshot
from app.models.scan_snapshot import ScanSnapshotImmutableError
from app.protocols.j1939.dm import DmType, decode_dm, encode_dm
from app.services.ecu_discovery import EcuInfo
from app.services.fault_engine import FaultEngine, silent_ecus
from app.services.scan_snapshots import ScanSnapshotService

FIXED = datetime(2026, 11, 1, 10, 0, 0)


def _ecu(address, dm1=None, dm2=None, frames=10, last_seen=100.0):
    return EcuInfo(address, None, None, {}, frames, 0.0, last_seen, dm1, dm2)


def _dm(dm_type, address, dtcs):
    return decode_dm(encode_dm((0x04, 0xFF), dtcs), dm_type, address)


def test_snapshot_is_canonical_hashed_and_audited(db, audit):
    service = ScanSnapshotService(db, audit, clock=lambda: FIXED)
    ecus = [_ecu(3), _ecu(0, dm1=_dm(DmType.DM1, 0, [(110, 0, 3, 0)]))]
    first = service.save(ecus, connection_id="c1")
    assert [e["source_address"] for e in first.payload["ecus"]] == [0, 3]  # sorted
    assert first.payload["ecus"][0]["dm1"]["dtcs"][0]["spn"] == 110
    assert len(first.payload_hash) == 64
    assert service.get(first.id).payload_hash == first.payload_hash
    assert service.latest_for_connection("c1").id == first.id
    assert service.latest_for_connection("other") is None
    assert service.get(999) is None
    entry = audit.recent(category="scan")[0]
    assert entry.action == "scan_snapshot_saved" and entry.details["payload_hash"] == first.payload_hash


def test_each_snapshot_records_its_own_time(db, audit):
    service = ScanSnapshotService(db, audit, clock=lambda: FIXED)
    ecus = [_ecu(0)]
    service.save(ecus, connection_id="c1")
    other = ScanSnapshotService(db, audit, clock=lambda: datetime(2026, 11, 1, 10, 0, 1)).save(ecus, connection_id="c1")
    assert other.payload["created_at"] != FIXED.isoformat()


def test_snapshot_rows_cannot_be_changed_or_deleted(db, audit):
    saved = ScanSnapshotService(db, audit).save([_ecu(0)], connection_id="c1")
    with pytest.raises(ScanSnapshotImmutableError), db.session() as session:
        session.get(ScanSnapshot, saved.id).payload = {}
    with pytest.raises(ScanSnapshotImmutableError), db.session() as session:
        session.delete(session.get(ScanSnapshot, saved.id))


def test_connection_id_required(db, audit):
    with pytest.raises(ValueError):
        ScanSnapshotService(db, audit).save([], connection_id="")


def test_collect_groups_dm1_dm2_silent_ecus_and_suggestion(knowledge):
    engine = FaultEngine(knowledge)
    ecus = [
        _ecu(0, dm1=_dm(DmType.DM1, 0, [(100, 1, 1, 0)]), dm2=_dm(DmType.DM2, 0, [(636, 2, 5, 0)])),
        _ecu(3, dm1=_dm(DmType.DM1, 3, [(523, 9, 127, 1)])),
        _ecu(0x0B, last_seen=10.0),  # silent for 90 s
    ]
    records = engine.collect(ecus, now=100.0)
    classes = [r.classifications for r in records]
    assert ("active", "ecu_reported") in classes
    assert ("previously_active", "ecu_reported") in classes
    assert ("communication", "app_suggestion") in classes
    suggestion = records[-1]
    assert suggestion.classifications == ("app_suggestion",) and suggestion.is_app_suggestion
    assert "0x03" in suggestion.failure_description and "0x0B" in suggestion.failure_description
    assert suggestion.reported.source_address == 0xFE  # several ECUs
    oil = next(r for r in records if r.reported.spn == 100)
    assert oil.severity == "safety-critical" and oil.reported.lamps_on == ("amber_warning",)
    assert [e.source_address for e in silent_ecus(ecus, 100.0)] == [0x0B]
    assert engine.collect([_ecu(0)], now=100.0) == []  # nothing reported, nothing invented


def test_unknown_spn_falls_back_to_fmi_meaning_in_french(knowledge):
    record = FaultEngine(knowledge).collect(
        [_ecu(0x0B, dm2=_dm(DmType.DM2, 0x0B, [(789, 5, 1, 0)]))], now=100.0, language="fr"
    )[0]
    assert record.parameter_name == "SPN 789 inconnu"
    assert "circuit ouvert" in record.failure_description
    assert record.verification_warning == "nécessite une vérification constructeur"
