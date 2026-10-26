"""Request builder whitelist (read-only PGNs) and identification decoding. Listen-only (D9): nothing sends."""

import ast

import pytest

from app.core.paths import project_root
from app.protocols.j1939.constants import PGN_DM1, PGN_DM2
from app.protocols.j1939.identification import decode_identification
from app.protocols.j1939.requests import (
    READ_REQUEST_WHITELIST,
    RequestNotAllowedError,
    build_request,
    parse_request,
)
from tests.j1939_helpers import msg

DM3 = 65228  # J1939-73 DM3 "clear previously active DTCs" (a write) — must never be requestable
DM11 = 65235  # J1939-73 DM11 "clear active DTCs" (a write)


def test_whitelist_is_exactly_the_read_only_set():
    assert READ_REQUEST_WHITELIST == {60928, 65226, 65227, 65259, 65242, 64965, 65260}
    assert DM3 not in READ_REQUEST_WHITELIST and DM11 not in READ_REQUEST_WHITELIST


def test_build_request_for_whitelisted_pgn():
    # Request (PGN 59904 = 0xEA00, PDU1) from F9 to 00: id 0x18EA00F9; data = PGN 65227 = 0x00FECB little-endian
    frame = build_request(PGN_DM2, sa=0xF9, da=0x00)
    assert frame.arbitration_id == 0x18EA00F9 and frame.data == bytes.fromhex("CB FE 00")
    # Global request: DA FF -> 0x18EAFFF9; PGN 65226 -> CA FE 00
    assert build_request(PGN_DM1, sa=0xF9).arbitration_id == 0x18EAFFF9


@pytest.mark.parametrize("pgn", [DM3, DM11, 0xEF00, 61444, 0])
def test_build_request_refuses_other_pgns(pgn):
    with pytest.raises(RequestNotAllowedError):
        build_request(pgn, sa=0xF9)


def test_parse_request():
    assert parse_request(msg(0x18EAFFF9, "CB FE 00")) == PGN_DM2
    assert parse_request(msg(0x18FECA00, "CB FE 00")) is None
    assert parse_request(msg(0x18EAFFF9, "CB")) is None


def test_no_application_code_builds_requests():
    """D9 (2026-10-25): stage 02 is passive. Only the simulator may use the request helpers."""
    root = project_root() / "app"
    offenders = []
    for path in root.rglob("*.py"):
        if path.is_relative_to(root / "simulation") or path == root / "protocols" / "j1939" / "requests.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Name) and node.id == "build_request":
                offenders.append(f"{path.relative_to(root)}:{node.lineno}")
            if isinstance(node, ast.Attribute) and node.attr == "request_transmit":
                offenders.append(f"{path.relative_to(root)}:{node.lineno}")
    assert offenders == []


def test_component_id():
    assert decode_identification(65259, b"SIM*ENGINE-SIM-1*E000001*1*") == (
        "component_id", {"make": "SIM", "model": "ENGINE-SIM-1", "serial_number": "E000001", "unit_number": "1"})


def test_software_id_uses_field_count():
    # byte 1 = 2 fields, then "A1*B2*", then FF padding
    assert decode_identification(65242, b"\x02A1*B2*\xff\xff") == ("software_id", {"software_1": "A1", "software_2": "B2"})
    assert decode_identification(65242, b"\x00A1*") == ("software_id", {"software_1": "A1"})


def test_ecu_id_and_vin():
    kind, fields = decode_identification(64965, b"PN*SN*CAB*ENGINE*MAKER*HW*EXTRA*")
    assert kind == "ecu_id"
    assert fields == {"part_number": "PN", "serial_number": "SN", "location": "CAB", "type": "ENGINE",
                      "manufacturer": "MAKER", "hardware_id": "HW", "field_7": "EXTRA"}
    assert decode_identification(65260, b"TDSIM000000000001*") == ("vehicle_id", {"vin": "TDSIM000000000001"})
    assert decode_identification(65226, b"\x00\xff") is None
