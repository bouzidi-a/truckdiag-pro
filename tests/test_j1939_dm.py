"""DM1/DM2 decoding (J1939-73). Byte vectors are built by hand from the layout in ``app/protocols/j1939/dm.py``:
lamps (2 bytes), then per DTC: SPN bits 1-8, SPN bits 9-16, (SPN bits 17-19 << 5 | FMI), (CM << 7 | OC)."""

import pytest

from app.protocols.j1939.dm import (
    DmType,
    LampFlash,
    LampState,
    decode_dm,
    encode_dm,
)
from app.protocols.j1939.parser import J1939Parser
from tests.j1939_helpers import ENGINE_DM1, ENGINE_DM1_BAM, frame


def test_single_dtc_with_19_bit_spn():
    # 40 00: MIL on (status bits 8-7 = 01), MIL flash bits = 00 -> slow flash
    # SPN 74565 = 0x12345 -> byte 3 = 0x45, byte 4 = 0x23, SPN bits 17-19 = 0x1 -> byte 5 = 0x1 << 5 | FMI 4 = 0x24
    # byte 6 = CM 0 | OC 10 = 0x0A; FF FF = padding to 8 bytes
    dm = decode_dm(bytes.fromhex("40 00 45 23 24 0A FF FF"), DmType.DM1, 0x00, timestamp=2.0)
    assert len(dm.dtcs) == 1
    dtc = dm.dtcs[0]
    assert (dtc.spn, dtc.fmi, dtc.oc, dtc.cm) == (74565, 4, 10, 0)
    assert dtc.raw == bytes.fromhex("45 23 24 0A") and dtc.source_address == 0x00
    assert not dtc.legacy_format and dtc.oc_available
    assert dm.lamps.mil.state is LampState.ON and dm.lamps.mil.flash is LampFlash.SLOW
    assert dm.lamps.lit() == ["mil"]
    assert (dm.dm_type, dm.source_address, dm.timestamp) == (DmType.DM1, 0x00, 2.0)


def test_largest_spn_and_fmi():
    # SPN 524287 = 0x7FFFF (all 19 bits) -> FF FF, byte 5 = 0b111 << 5 | FMI 31 = 0xFF; byte 6 = OC 126 = 0x7E
    dm = decode_dm(bytes.fromhex("00 FF FF FF FF 7E FF FF"), DmType.DM1, 0x03)
    assert [(d.spn, d.fmi, d.oc) for d in dm.dtcs] == [(524287, 31, 126)]


def test_lamp_bits():
    # status E4 = 11 10 01 00: MIL not available, red stop error, amber warning on, protect off
    # flash 1B = 00 01 10 11: MIL slow, red stop fast, amber reserved, protect not available
    lamps = decode_dm(bytes.fromhex("E4 1B 00 00 00 00 FF FF"), DmType.DM1, 0).lamps
    assert [lamps.mil.state, lamps.red_stop.state, lamps.amber_warning.state, lamps.protect.state] == [
        LampState.NOT_AVAILABLE, LampState.ERROR, LampState.ON, LampState.OFF]
    assert [lamps.mil.flash, lamps.red_stop.flash, lamps.amber_warning.flash, lamps.protect.flash] == [
        LampFlash.SLOW, LampFlash.FAST, LampFlash.RESERVED, LampFlash.NOT_AVAILABLE]
    assert lamps.lit() == ["amber_warning"]
    assert lamps.raw == b"\xe4\x1b"
    # 55 = 01 01 01 01: all four lamps on
    assert decode_dm(bytes.fromhex("55 FF 00 00 00 00 FF FF"), DmType.DM1, 0).lamps.lit() == [
        "mil", "red_stop", "amber_warning", "protect"]
    assert decode_dm(bytes.fromhex("04 FF"), DmType.DM1, 0).lamps.as_dict()["amber_warning"] == {
        "state": "on", "flash": "not_available"}


def test_occurrence_count_not_available():
    # SPN 177 = 0xB1 -> B1 00, byte 5 = FMI 0, byte 6 = 0x7F -> OC 127 = not available
    dtc = decode_dm(bytes.fromhex("04 FF B1 00 00 7F FF FF"), DmType.DM1, 3).dtcs[0]
    assert dtc.oc == 127 and not dtc.oc_available


def test_cm_1_is_flagged_legacy():
    # byte 6 = 0x85 = CM 1 (bit 8) | OC 5. D16: decoded with the version-4 layout and flagged.
    dtc = decode_dm(bytes.fromhex("00 FF 0B 02 09 85 FF FF"), DmType.DM2, 3).dtcs[0]
    assert (dtc.spn, dtc.fmi, dtc.cm, dtc.oc) == (523, 9, 1, 5)  # 0x020B = 523
    assert dtc.legacy_format


@pytest.mark.parametrize(
    "payload",
    [
        "00 FF 00 00 00 00 FF FF",  # J1939-73 "no DTC": SPN 0, FMI 0, OC 0
        "00 00 00 00 00 00 00 00",
        "00 FF FF FF FF FF FF FF",  # all-ones variant
        "00 FF",  # lamps only
    ],
)
def test_no_dtc_pattern(payload):
    dm = decode_dm(bytes.fromhex(payload), DmType.DM1, 0x0B)
    assert dm.dtcs == ()


def test_multiple_dtcs():
    # Three DTCs (14 bytes, would be sent with TP):
    #   SPN 110 FMI 0 OC 3  -> 6E 00 00 03
    #   SPN 100 FMI 1 OC 1  -> 64 00 01 01
    #   SPN 636 FMI 2 OC 5  -> 636 = 0x27C -> 7C 02, FMI 2 -> 02, OC 5 -> 05
    dm = decode_dm(bytes.fromhex("04 FF 6E 00 00 03 64 00 01 01 7C 02 02 05"), DmType.DM2, 0)
    assert [(d.spn, d.fmi, d.oc) for d in dm.dtcs] == [(110, 0, 3), (100, 1, 1), (636, 2, 5)]
    assert dm.dm_type is DmType.DM2


def test_trailing_partial_dtc_ignored_and_short_payload_rejected():
    dm = decode_dm(bytes.fromhex("04 FF 6E 00 00 03 64 00"), DmType.DM1, 0)
    assert [d.spn for d in dm.dtcs] == [110]
    with pytest.raises(ValueError):
        decode_dm(b"\x04", DmType.DM1, 0)


def test_multi_packet_dm1_via_bam():
    parser = J1939Parser()
    received = []
    parser.subscribe(received.append)
    for i, (can_id, data) in enumerate(ENGINE_DM1_BAM):
        parser.on_frame(frame(can_id, data, i * 0.05))
    assert len(received) == 1 and received[0].pgn == 65226 and received[0].multi_packet
    dm = decode_dm(received[0].data, DmType.DM1, received[0].sa)
    assert [(d.spn, d.fmi, d.oc, d.cm) for d in dm.dtcs] == [(110, 0, 3, 0), (100, 1, 1, 0)]
    assert dm.lamps.lit() == ["amber_warning"]


def test_encode_matches_hand_built_vectors():
    assert encode_dm((0x04, 0xFF), [(110, 0, 3, 0), (100, 1, 1, 0)]) == ENGINE_DM1
    assert encode_dm((0x00, 0xFF), []) == bytes.fromhex("00 FF 00 00 00 00 FF FF")
    assert encode_dm((0x40, 0x00), [(74565, 4, 10, 0)]) == bytes.fromhex("40 00 45 23 24 0A FF FF")
    assert encode_dm((0, 0xFF), [(523, 9, 127, 1)]) == bytes.fromhex("00 FF 0B 02 09 FF FF FF")
