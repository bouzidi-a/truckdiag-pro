"""Shared helpers for the J1939 tests: hand-built frames and messages."""

from app.communication.frame import CanFrame
from app.protocols.j1939.message import J1939Message


def frame(arbitration_id: int, data: bytes | str, t: float = 0.0) -> CanFrame:
    """29-bit frame; ``data`` may be a hex string such as "20 0A 00 02 FF CA FE 00"."""
    if isinstance(data, str):
        data = bytes.fromhex(data)
    return CanFrame(arbitration_id, True, data, timestamp=t)


def msg(arbitration_id: int, data: bytes | str, t: float = 0.0) -> J1939Message:
    return J1939Message.from_frame(frame(arbitration_id, data, t))


# DM1 of the simulated engine (SA 0x00), 10 bytes, sent with BAM. Derivation (J1939-73 layout):
#   04 FF        lamps: amber warning lamp on (status bits 4-3 = 01 -> 0x04), flash byte FF = do not flash
#   6E 00 00 03  SPN 110 = 0x00006E -> 6E 00, byte 5 = (SPN bits 17-19 = 0) << 5 | FMI 0 = 00, byte 6 = CM 0 | OC 3
#   64 00 01 01  SPN 100 = 0x64 -> 64 00, byte 5 = FMI 1, byte 6 = CM 0 | OC 1
ENGINE_DM1 = bytes.fromhex("04 FF 6E 00 00 03 64 00 01 01")
# TP.CM BAM from SA 0x00 to global: id 0x1CECFF00 = priority 7, PGN 0xEC00 (60416), DA FF, SA 00.
#   20 = BAM, 0A 00 = 10 bytes, 02 = packets, FF reserved, CA FE 00 = PGN 65226 (0x00FECA) little-endian
ENGINE_DM1_BAM = [
    (0x1CECFF00, "20 0A 00 02 FF CA FE 00"),
    # TP.DT id 0x1CEBFF00 = priority 7, PGN 0xEB00 (60160), DA FF, SA 00; byte 1 = sequence number
    (0x1CEBFF00, "01 04 FF 6E 00 00 03 64"),
    (0x1CEBFF00, "02 00 01 01 FF FF FF FF"),  # last 3 data bytes, padded with FF
]
