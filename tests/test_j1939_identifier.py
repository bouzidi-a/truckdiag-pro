"""29-bit identifier parsing and building (J1939-21 §5.2). Each row is decoded by hand from the bit layout
priority(3) | EDP(1) | DP(1) | PF(8) | PS(8) | SA(8)."""

import pytest

from app.communication.frame import CanFrame
from app.protocols.j1939.identifier import J1939Id, build_id
from app.protocols.j1939.message import J1939Message

# (id, priority, edp, dp, pf, ps, sa, pdu1, pgn, da)
CASES = [
    # 0x0CF00400: 0x0C = 0b011_0_0 -> priority 3; PF F0 >= 240 -> PDU2, PGN 0xF004 = 61444 (EEC1), broadcast
    (0x0CF00400, 3, 0, 0, 0xF0, 0x04, 0x00, False, 61444, 0xFF),
    # 0x18FECA00: priority 6, PF FE PS CA -> PGN 0xFECA = 65226 (DM1) from SA 00
    (0x18FECA00, 6, 0, 0, 0xFE, 0xCA, 0x00, False, 65226, 0xFF),
    # 0x18EAFFF9: PF EA = 234 < 240 -> PDU1, PS FF = destination global, PGN 0xEA00 = 59904 (Request), SA F9
    (0x18EAFFF9, 6, 0, 0, 0xEA, 0xFF, 0xF9, True, 59904, 0xFF),
    # 0x18EA00F9: the same request sent to SA 00 only (DA 00); PGN low byte stays 0
    (0x18EA00F9, 6, 0, 0, 0xEA, 0x00, 0xF9, True, 59904, 0x00),
    # 0x1CECFF0B: 0x1C = 0b111_0_0 -> priority 7; TP.CM (PGN 60416) from 0B to global
    (0x1CECFF0B, 7, 0, 0, 0xEC, 0xFF, 0x0B, True, 60416, 0xFF),
    # 0x18EEFF03: Address Claimed (PGN 60928 = 0xEE00) from 03
    (0x18EEFF03, 6, 0, 0, 0xEE, 0xFF, 0x03, True, 60928, 0xFF),
    # 0x19FEF100: 0x19 = 0b110_0_1 -> priority 6, EDP 0, DP 1 -> PGN 0x1FEF1 = 130801
    (0x19FEF100, 6, 0, 1, 0xFE, 0xF1, 0x00, False, 130801, 0xFF),
    # 0x1BFEF100: 0x1B = 0b110_1_1 -> EDP 1, DP 1 -> PGN 0x3FEF1 = 261873
    (0x1BFEF100, 6, 1, 1, 0xFE, 0xF1, 0x00, False, 261873, 0xFF),
    # 0x00EF2A17: priority 0, PF EF = 239 (last PDU1 value), DA 2A, SA 17 -> PGN 0xEF00 = 61184
    (0x00EF2A17, 0, 0, 0, 0xEF, 0x2A, 0x17, True, 61184, 0x2A),
]


@pytest.mark.parametrize("case", CASES, ids=[f"{c[0]:08X}" for c in CASES])
def test_parse(case):
    can_id, priority, edp, dp, pf, ps, sa, pdu1, pgn, da = case
    ident = J1939Id.parse(can_id)
    assert (ident.priority, ident.edp, ident.dp, ident.pf, ident.ps, ident.sa) == (priority, edp, dp, pf, ps, sa)
    assert ident.is_pdu1 is pdu1
    assert ident.pgn == pgn
    assert ident.da == da
    assert ident.arbitration_id == can_id


@pytest.mark.parametrize("case", CASES, ids=[f"{c[0]:08X}" for c in CASES])
def test_build_round_trip(case):
    can_id, priority, _edp, _dp, _pf, _ps, sa, _pdu1, pgn, da = case
    assert build_id(pgn, sa, da, priority) == can_id


@pytest.mark.parametrize("priority", range(8))
def test_all_priorities(priority):
    can_id = build_id(65226, 0x00, priority=priority)
    assert J1939Id.parse(can_id).priority == priority
    assert can_id == (priority << 26) | 0x00FECA00


def test_pdu2_ignores_destination():
    assert build_id(65226, 0x00, da=0x17) == 0x18FECA00


def test_build_rejects_bad_values():
    with pytest.raises(ValueError):
        build_id(0xEA01, 0xF9)  # PDU1 PGN with a non-zero low byte
    with pytest.raises(ValueError):
        build_id(0x40000, 0)
    with pytest.raises(ValueError):
        build_id(65226, 0, priority=8)
    with pytest.raises(ValueError):
        build_id(65226, 256)
    with pytest.raises(ValueError):
        J1939Id.parse(0x20000000)


def test_message_from_frame():
    m = J1939Message.from_frame(CanFrame(0x18EA00F9, True, b"\xcb\xfe\x00", timestamp=1.5))
    assert (m.pgn, m.priority, m.sa, m.da, m.data, m.timestamp) == (59904, 6, 0xF9, 0x00, b"\xcb\xfe\x00", 1.5)
    assert m.data_text == "CB FE 00"
    with pytest.raises(ValueError):
        J1939Message.from_frame(CanFrame(0x123, False, b""))
