"""Passive ECU discovery: ECU list, NAME, DM1/DM2, identification, database rows and audit entries."""

from sqlalchemy import select

from app.models import DtcReading, Ecu
from app.protocols.j1939.parser import J1939Parser
from app.services.audit import AuditCategory
from app.services.ecu_discovery import EcuDiscovery
from tests.j1939_helpers import ENGINE_DM1_BAM, frame
from tests.test_j1939_name_address_claim import ENGINE_NAME_BYTES, TRANSMISSION_NAME_BYTES


def scan_actions(audit):
    return [e.action for e in reversed(audit.recent(category=AuditCategory.SCAN))]


def make(audit, db, clock=None):
    parser = J1939Parser()
    times = iter(clock or [])
    discovery = EcuDiscovery(parser, audit, db, clock=lambda: next(times, 100.0))
    return parser, discovery


def test_passive_discovery_lists_ecus_with_name_and_dm1(audit, db):
    parser, discovery = make(audit, db)
    parser.on_frame(frame(0x18EEFF00, ENGINE_NAME_BYTES, 0.0))  # engine claims 0x00
    parser.on_frame(frame(0x18EEFF03, TRANSMISSION_NAME_BYTES, 0.0))  # transmission claims 0x03
    for i, (can_id, data) in enumerate(ENGINE_DM1_BAM):
        parser.on_frame(frame(can_id, data, 0.1 + i * 0.05))
    parser.on_frame(frame(0x18FECA0B, "00 FF 00 00 00 00 FF FF", 0.3))  # EBS: no DTC, no claim seen
    discovery.flush()

    ecus = {e.source_address: e for e in discovery.snapshot()}
    assert sorted(ecus) == [0x00, 0x03, 0x0B]
    engine = ecus[0x00]
    assert engine.name.identity_number == 0x0E0001 and engine.preferred.i18n_key == "address.engine_1"
    assert [(d.spn, d.fmi, d.oc) for d in engine.dm1.dtcs] == [(110, 0, 3), (100, 1, 1)]
    assert engine.dm2 is None and engine.identification == {}
    assert ecus[0x03].name.function == 3 and ecus[0x03].dm1 is None
    assert ecus[0x0B].name is None and ecus[0x0B].dm1.dtcs == ()
    assert ecus[0x0B].preferred.i18n_key == "address.brakes_system_controller"

    with db.session() as session:
        rows = {r.source_address: r for r in session.scalars(select(Ecu))}
        assert rows[0x00].name_raw == "10000000000E0001" and rows[0x03].function == 3
        assert rows[0x0B].name_raw is None
        readings = session.scalars(select(DtcReading).order_by(DtcReading.id)).all()
        assert [(r.dm_type, r.spn, r.fmi, r.oc, r.cm, r.raw) for r in readings] == [
            ("DM1", 110, 0, 3, 0, bytes.fromhex("6E 00 00 03")),
            ("DM1", 100, 1, 1, 0, bytes.fromhex("64 00 01 01")),
        ]
        assert readings[0].ecu_id == rows[0x00].id
        assert readings[0].lamp_status["amber_warning"] == {"state": "on", "flash": "not_available"}

    actions = scan_actions(audit)
    assert actions.count("ecu_discovered") == 3 and actions.count("address_claim") == 2
    dm = [e for e in audit.recent(category="scan") if e.action == "dm_received" and e.details["source_address"] == 0]
    assert dm[0].details["dtcs"] == [{"spn": 110, "fmi": 0, "oc": 3, "cm": 0}, {"spn": 100, "fmi": 1, "oc": 1, "cm": 0}]
    assert dm[0].details["lamps_on"] == ["amber_warning"]
    discovery.close()


def test_repeated_dm1_stored_once_changes_stored_again(audit, db):
    parser, discovery = make(audit, db)
    single = "04 FF B1 00 00 02 FF FF"  # SPN 177 = 0xB1, FMI 0, OC 2
    for t in (0.0, 1.0, 2.0):
        parser.on_frame(frame(0x18FECA03, single, t))
    parser.on_frame(frame(0x18FECA03, "04 FF B1 00 00 03 FF FF", 3.0))  # OC went up to 3
    discovery.close()
    with db.session() as session:
        assert [r.oc for r in session.scalars(select(DtcReading).order_by(DtcReading.id))] == [2, 3]
    assert scan_actions(audit).count("dm_received") == 2


def test_overheard_dm2_and_identification(audit, db):
    """Listen-only: DM2 / identification are used when another tool's request makes an ECU send them."""
    parser, discovery = make(audit, db)
    parser.on_frame(frame(0x18FECB0B, "00 FF 15 03 05 01 FF FF", 0.0))  # DM2: SPN 789 = 0x315, FMI 5, OC 1
    # Component ID is 23 bytes -> BAM, 4 packets
    text = b"SIM*EBS-SIM-1*B00000B*1*"
    size = len(text)
    parser.on_frame(frame(0x1CECFF0B, bytes([0x20, size, 0, 4, 0xFF, 0xEB, 0xFE, 0x00]), 0.1))
    padded = text + b"\xff" * (28 - size)
    for seq in range(1, 5):
        parser.on_frame(frame(0x1CEBFF0B, bytes([seq]) + padded[(seq - 1) * 7 : seq * 7], 0.1 + seq * 0.05))
    ebs = discovery.snapshot()[0]
    assert [(d.spn, d.fmi, d.oc) for d in ebs.dm2.dtcs] == [(789, 5, 1)]
    assert ebs.identification["component_id"]["model"] == "EBS-SIM-1"
    discovery.close()
    with db.session() as session:
        row = session.scalars(select(Ecu)).one()
        assert row.identification["component_id"]["serial_number"] == "B00000B"
        assert session.scalars(select(DtcReading)).one().dm_type == "DM2"
    assert "identification_received" in scan_actions(audit)


def test_conflicts_and_cannot_claim_are_audited(audit, db):
    parser, discovery = make(audit, db)
    parser.on_frame(frame(0x18EEFF80, "02 00 00 00 00 00 00 10"))  # identity 2
    parser.on_frame(frame(0x18EEFF80, "01 00 00 00 00 00 00 10"))  # identity 1: lower NAME wins
    parser.on_frame(frame(0x18EEFFFE, "02 00 00 00 00 00 00 10"))  # loser: Cannot Claim from 0xFE
    discovery.close()
    claims = [e.details["outcome"] for e in reversed(audit.recent(category="scan")) if e.action == "address_claim"]
    assert claims == ["claimed", "won_conflict", "cannot_claim"]
    assert [e.source_address for e in discovery.snapshot()] == [0x80]  # 0xFE is not listed as an ECU


def test_frames_per_second_and_close_summary(audit, db):
    parser, discovery = make(audit, db, clock=[0.0, 1.0])
    parser.on_frame(frame(0x18FEEE00, bytes(8), 0.0))
    discovery.snapshot()  # rate base at t = 0
    for i in range(10):
        parser.on_frame(frame(0x18FEEE00, bytes(8), 0.1 * i))
    assert discovery.snapshot()[0].frames_per_second == 10.0  # 10 new frames in 1 s
    discovery.close()
    discovery.close()  # second close is a no-op
    summary = audit.recent(category="scan")[0]
    assert summary.action == "ecu_scan_finished"
    assert summary.details["mode"] == "passive"
    assert summary.details["ecus"] == [{"source_address": 0, "name": None, "dm1_dtcs": None, "dm2_dtcs": None}]


def test_malformed_dm_and_messages_after_close_ignored(audit, db):
    parser, discovery = make(audit, db)
    parser.on_frame(frame(0x18FECA00, "04"))  # one byte: not a valid DM1
    assert discovery.snapshot()[0].dm1 is None
    discovery.close()
    parser.on_frame(frame(0x18FECA00, "04 FF B1 00 00 02 FF FF"))
    assert "dm_received" not in scan_actions(audit)


def test_works_without_database(audit):
    parser = J1939Parser()
    discovery = EcuDiscovery(parser, audit)
    parser.on_frame(frame(0x18EEFF00, ENGINE_NAME_BYTES))
    parser.on_frame(frame(0x18FECA00, "04 FF B1 00 00 02 FF FF"))
    discovery.close()
    assert discovery.snapshot()[0].name is not None
