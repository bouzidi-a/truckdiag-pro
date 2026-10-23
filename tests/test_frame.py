import pytest

from app.communication.frame import MAX_EXTENDED_ID, MAX_STANDARD_ID, CanFrame


def test_standard_and_extended_ids():
    std = CanFrame(0x7FF, is_extended=False, data=b"\x01")
    ext = CanFrame(0x18FEF100, is_extended=True, data=bytes(8))
    assert std.id_text == "7FF" and std.dlc == 1
    assert ext.id_text == "18FEF100" and ext.dlc == 8
    assert ext.data_text == "00 00 00 00 00 00 00 00"


@pytest.mark.parametrize(
    "arbitration_id,extended",
    [(MAX_STANDARD_ID + 1, False), (MAX_EXTENDED_ID + 1, True), (-1, False), (-1, True)],
)
def test_id_out_of_range(arbitration_id, extended):
    with pytest.raises(ValueError):
        CanFrame(arbitration_id, is_extended=extended)


def test_extended_id_accepts_29_bit_maximum():
    assert CanFrame(MAX_EXTENDED_ID, is_extended=True).id_text == "1FFFFFFF"


def test_data_length_limits():
    CanFrame(0x100, False, data=bytes(8))
    with pytest.raises(ValueError):
        CanFrame(0x100, False, data=bytes(9))
    with pytest.raises(ValueError):
        CanFrame(0x100, False, data=bytes(2), dlc=3)


def test_error_frame_skips_id_check_and_is_immutable():
    frame = CanFrame(0, False, is_error_frame=True)
    assert frame.is_error_frame
    with pytest.raises(AttributeError):
        frame.arbitration_id = 5  # type: ignore[misc]


def test_data_is_copied_to_bytes():
    frame = CanFrame(0x100, False, data=bytearray(b"\x01\x02"))
    assert isinstance(frame.data, bytes)
