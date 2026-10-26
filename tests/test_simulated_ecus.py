"""Simulated engine / transmission / EBS ECUs, and the passive integration test on the simulated bus."""

import time

import can
import pytest

from app.communication.registry import SIMULATOR_KEY
from app.protocols.j1939.constants import PGN_COMPONENT_ID, PGN_DM2, PGN_SOFTWARE_ID, PGN_VEHICLE_ID
from app.protocols.j1939.dm import DmType, decode_dm
from app.protocols.j1939.identifier import build_id
from app.protocols.j1939.parser import J1939Parser
from app.protocols.j1939.requests import build_request
from app.services.audit import AuditCategory
from app.simulation.ecus import SimulatedDtc, SimulatedEcu, default_ecu_configs, engine_config
from tests.j1939_helpers import ENGINE_DM1, frame, msg
from tests.test_connection_manager import wait_for
from tests.test_j1939_name_address_claim import ENGINE_NAME_BYTES

OTHER_TOOL = 0xFA  # "off-board diagnostic tool #2": stands for another tool on the bus in these tests


def run_ecu(config, until=1.0, requests=()):
    """Run one simulated ECU in virtual time; return the frames it sent and what a parser made of them."""
    sent = []
    ecu = SimulatedEcu(config, lambda can_id, data: sent.append((can_id, data)))
    ecu.start(0.0)
    for request_time, request in requests:
        ecu.handle(request, request_time)
    t = 0.0
    while t <= until:
        ecu.tick(t)
        t = round(t + 0.01, 2)
    parser = J1939Parser()
    received = []
    parser.subscribe(received.append)
    for i, (can_id, data) in enumerate(sent):
        parser.on_frame(frame(can_id, data, i * 0.01))
    return sent, received


def test_engine_claims_address_then_broadcasts_dm1_with_bam():
    sent, received = run_ecu(engine_config(), until=0.5)
    assert sent[0] == (0x18EEFF00, ENGINE_NAME_BYTES)  # Address Claimed first
    assert sent[1] == (0x1CECFF00, bytes.fromhex("20 0A 00 02 FF CA FE 00"))  # BAM for the 10-byte DM1
    assert [m.pgn for m in received] == [60928, 65226]
    assert received[1].data == ENGINE_DM1


def test_dm1_repeats_every_second():
    _sent, received = run_ecu(engine_config(), until=2.5)
    assert [m.pgn for m in received].count(65226) == 3  # t = 0, 1, 2


def test_ebs_sends_single_frame_no_dtc_dm1():
    config = default_ecu_configs()[2]
    sent, received = run_ecu(config, until=0.1)
    assert sent[1] == (0x18FECA0B, bytes.fromhex("00 FF 00 00 00 00 FF FF"))
    assert decode_dm(received[1].data, DmType.DM1, 0x0B).dtcs == ()


def test_answers_whitelisted_requests_and_ignores_others():
    requests = [
        (0.2, msg(0x18EA00FA, "CB FE 00")),  # DM2 request to the engine (00) from FA
        (0.2, msg(0x18EAFFFA, bytes.fromhex("EB FE 00"))),  # global Component ID request
        (0.2, msg(0x18EA03FA, "CB FE 00")),  # DM2 request for SA 03: not for the engine
        (0.2, msg(0x18EA00FA, "CC FE 00")),  # DM3 (65228): not supported -> ignored
        (0.2, msg(0x18FECAFA, "CB FE 00")),  # not a request
    ]
    _sent, received = run_ecu(engine_config(), until=1.5, requests=requests)
    pgns = [m.pgn for m in received]
    assert pgns.count(PGN_DM2) == 1 and pgns.count(PGN_COMPONENT_ID) == 1 and 65228 not in pgns
    dm2 = next(m for m in received if m.pgn == PGN_DM2)
    assert [(d.spn, d.fmi, d.oc) for d in decode_dm(dm2.data, DmType.DM2, 0).dtcs] == [(636, 2, 5)]


def test_payloads_for_identification():
    ecu = SimulatedEcu(engine_config(), lambda *_: None)
    assert ecu.payload(PGN_SOFTWARE_ID) == b"\x01SIM-ENG-SW-1.0*"
    assert ecu.payload(PGN_VEHICLE_ID) == b"TDSIM000000000001*"
    assert SimulatedEcu(default_ecu_configs()[1], lambda *_: None).payload(PGN_VEHICLE_ID) is None
    with pytest.raises(ValueError):
        ecu.queue(65259, bytes(1786), 0.0)


def test_configurable_dtcs():
    config = engine_config()
    config.dm1 = [SimulatedDtc(spn=1, fmi=2, oc=3), SimulatedDtc(spn=4, fmi=5), SimulatedDtc(spn=6, fmi=7, cm=1)]
    _sent, received = run_ecu(config, until=0.5)
    dm1 = decode_dm(received[1].data, DmType.DM1, 0)
    assert [(d.spn, d.fmi, d.oc, d.cm) for d in dm1.dtcs] == [(1, 2, 3, 0), (4, 5, 1, 0), (6, 7, 1, 1)]


# --- integration on the simulated bus ---


def test_listen_only_discovers_the_three_ecus_and_dm1(manager, audit):
    manager.connect(SIMULATOR_KEY, 250_000)

    def complete():
        ecus = manager.discovery.snapshot()
        return len(ecus) == 3 and all(e.name is not None and e.dm1 is not None for e in ecus)

    assert wait_for(complete, timeout=5)
    ecus = {e.source_address: e for e in manager.discovery.snapshot()}
    assert sorted(ecus) == [0x00, 0x03, 0x0B]
    assert [e.name.function for e in ecus.values()] == [0, 3, 9]
    assert [(d.spn, d.fmi, d.oc, d.cm) for d in ecus[0x00].dm1.dtcs] == [(110, 0, 3, 0), (100, 1, 1, 0)]
    assert [(d.spn, d.fmi, d.oc, d.cm) for d in ecus[0x03].dm1.dtcs] == [(177, 0, 2, 0), (523, 9, 127, 1)]
    assert ecus[0x03].dm1.dtcs[1].legacy_format
    assert ecus[0x0B].dm1.dtcs == ()
    # Passive only: no DM2 and no identification (nobody asked), and nothing was ever offered for transmission.
    assert all(e.dm2 is None and e.identification == {} for e in ecus.values())
    assert manager.parser.statistics().transport_aborts == {}
    vehicle = manager.interface.vehicle
    assert vehicle.requests_received == 0
    manager.disconnect()
    assert audit.recent(category=AuditCategory.SAFETY) == []
    actions = [e.action for e in audit.recent(category=AuditCategory.SCAN)]
    assert actions[0] == "ecu_scan_finished"
    assert actions.count("ecu_discovered") == 3 and actions.count("dm_received") == 3


def test_dm2_and_identification_overheard_from_another_tool(manager):
    """A second tool (simulated here by the test) asks for DM2 and IDs; the app decodes the answers passively."""
    manager.connect(SIMULATOR_KEY, 250_000)
    vehicle = manager.interface.vehicle
    assert wait_for(lambda: len(manager.discovery.snapshot()) == 3, timeout=5)
    other_tool = can.Bus(interface="virtual", channel=vehicle.channel, receive_own_messages=False)
    try:
        for pgn in (PGN_DM2, PGN_COMPONENT_ID):
            request = build_request(pgn, sa=OTHER_TOOL)
            other_tool.send(can.Message(arbitration_id=request.arbitration_id, data=request.data, is_extended_id=True))
            time.sleep(0.3)  # one BAM at a time per ECU

        def answered():
            ecus = [e for e in manager.discovery.snapshot() if e.source_address in (0x00, 0x03, 0x0B)]
            return all(e.dm2 is not None and "component_id" in e.identification for e in ecus)

        assert wait_for(answered, timeout=5)
    finally:
        other_tool.shutdown()
    ecus = {e.source_address: e for e in manager.discovery.snapshot()}
    assert [(d.spn, d.fmi) for d in ecus[0x00].dm2.dtcs] == [(636, 2)]
    assert ecus[0x03].dm2.dtcs == ()
    assert [(d.spn, d.fmi) for d in ecus[0x0B].dm2.dtcs] == [(789, 5)]
    assert ecus[0x0B].identification["component_id"]["model"] == "EBS-SIM-1"
    assert ecus[OTHER_TOOL].preferred.i18n_key == "address.offboard_tool_2"  # the other tool is a bus node too
    assert build_id(59904, OTHER_TOOL, 0xFF) == 0x18EAFFFA
