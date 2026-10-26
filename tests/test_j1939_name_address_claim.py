"""NAME (J1939-81 §4.1.1) and passive address-claim tracking (J1939-81 §4.2)."""

import pytest

from app.protocols.j1939.address_claim import AddressClaimTracker, ClaimOutcome, parse_address_claimed
from app.protocols.j1939.name import J1939Name
from tests.j1939_helpers import msg

# Every field set to a different small value:
#   identity 1 (bits 0-20)               -> 0x0000000000000001
#   manufacturer 2 << 21                  -> 0x0000000000400000
#   ECU instance 3 << 32                  -> 0x0000000300000000
#   function instance 4 << 35 (= 1 << 37) -> 0x0000002000000000
#   function 5 << 40                      -> 0x0000050000000000
#   vehicle system 6 << 49 (= 0xC << 48)  -> 0x000C000000000000
#   vehicle system instance 7 << 56       -> 0x0700000000000000
#   industry group 1 << 60                -> 0x1000000000000000
#   arbitrary address capable 1 << 63     -> 0x8000000000000000
#   sum                                    = 0x970C052300400001
MIXED = J1939Name(
    identity_number=1,
    manufacturer_code=2,
    ecu_instance=3,
    function_instance=4,
    function=5,
    vehicle_system=6,
    vehicle_system_instance=7,
    industry_group=1,
    arbitrary_address_capable=1,
)
MIXED_INT = 0x970C052300400001
MIXED_BYTES = bytes.fromhex("01 00 40 00 23 05 0C 97")  # the same value little-endian (byte 1 = lowest)

# Simulated engine: identity 0x0E0001, industry group 1 -> 0x1000000000000000 + 0x0E0001
ENGINE_NAME_BYTES = bytes.fromhex("01 00 0E 00 00 00 00 10")
# Simulated transmission: same plus function 3 << 40 = 0x0000030000000000
TRANSMISSION_NAME_BYTES = bytes.fromhex("03 00 0E 00 00 03 00 10")


def test_name_fields_to_int_and_bytes():
    assert MIXED.to_int() == MIXED_INT
    assert MIXED.to_bytes() == MIXED_BYTES
    assert MIXED.hex == "970C052300400001"


def test_name_round_trip():
    assert J1939Name.from_bytes(MIXED_BYTES) == MIXED
    assert J1939Name.from_int(MIXED_INT) == MIXED
    all_ones = J1939Name.from_int(0xFFFFFFFFFFFFFFFF)
    assert all_ones.identity_number == 0x1FFFFF and all_ones.manufacturer_code == 0x7FF
    assert all_ones.to_int() == 0xFFFFFFFFFFFFFFFF
    assert J1939Name.from_int(0).to_bytes() == bytes(8)


def test_simulator_names():
    engine = J1939Name.from_bytes(ENGINE_NAME_BYTES)
    assert (engine.identity_number, engine.function, engine.industry_group) == (0x0E0001, 0, 1)
    transmission = J1939Name.from_bytes(TRANSMISSION_NAME_BYTES)
    assert (transmission.identity_number, transmission.function) == (0x0E0003, 3)


def test_name_validation():
    with pytest.raises(ValueError):
        J1939Name(identity_number=1 << 21)
    with pytest.raises(ValueError):
        J1939Name(industry_group=8)
    with pytest.raises(ValueError):
        J1939Name.from_bytes(b"\x00" * 7)
    with pytest.raises(ValueError):
        J1939Name.from_int(1 << 64)


def test_parse_address_claimed():
    # Address Claimed from SA 00: id 0x18EEFF00 (PGN 60928, DA global)
    assert parse_address_claimed(msg(0x18EEFF00, ENGINE_NAME_BYTES)) == J1939Name.from_bytes(ENGINE_NAME_BYTES)
    assert parse_address_claimed(msg(0x18FECA00, ENGINE_NAME_BYTES)) is None  # DM1, not a claim
    assert parse_address_claimed(msg(0x18EEFF00, "01 02 03")) is None  # too short


def test_tracker_claims_and_conflicts():
    tracker = AddressClaimTracker()
    low = J1939Name(identity_number=1, industry_group=1)  # lower NAME value -> higher priority
    high = J1939Name(identity_number=2, industry_group=1)

    event = tracker.feed(msg(0x18EEFF80, high.to_bytes()))
    assert event.outcome is ClaimOutcome.CLAIMED and tracker.name_of(0x80) == high
    assert tracker.feed(msg(0x18EEFF80, high.to_bytes())).outcome is ClaimOutcome.CLAIMED  # same claim again

    event = tracker.feed(msg(0x18EEFF80, low.to_bytes()))
    assert event.outcome is ClaimOutcome.WON_CONFLICT and event.previous == high
    assert tracker.name_of(0x80) == low

    event = tracker.feed(msg(0x18EEFF80, high.to_bytes()))
    assert event.outcome is ClaimOutcome.LOST_CONFLICT and tracker.name_of(0x80) == low

    # The loser gives up: "Cannot Claim Address" = Address Claimed from the null address 0xFE (id 0x18EEFFFE)
    event = tracker.feed(msg(0x18EEFFFE, high.to_bytes()))
    assert event.outcome is ClaimOutcome.CANNOT_CLAIM and tracker.cannot_claim == [high]
    assert tracker.owners == {0x80: low}


def test_tracker_moves_a_name_to_its_new_address():
    tracker = AddressClaimTracker()
    name = J1939Name(identity_number=7, arbitrary_address_capable=1)
    tracker.feed(msg(0x18EEFF80, name.to_bytes()))
    tracker.feed(msg(0x18EEFF81, name.to_bytes()))
    assert tracker.owners == {0x81: name}
    assert tracker.feed(msg(0x18FECA81, bytes(8))) is None
