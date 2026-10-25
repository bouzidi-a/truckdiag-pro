"""DM1 / DM2 decoding (SAE J1939-73 §5.7.1, §5.7.2): lamp status and diagnostic trouble codes.

Payload layout::

    byte 1  lamp status:  bits 8-7 MIL, 6-5 red stop lamp, 4-3 amber warning lamp, 2-1 protect lamp
    byte 2  lamp flash:   same bit positions
    then 4 bytes per DTC:
      byte 3  SPN bits 1-8
      byte 4  SPN bits 9-16
      byte 5  bits 8-6 = SPN bits 17-19, bits 5-1 = FMI
      byte 6  bit 8 = SPN conversion method (CM), bits 7-1 = occurrence count (127 = not available)

Lamp status values: 00 off, 01 on, 10 error, 11 not available. Flash values: 00 slow (1 Hz), 01 fast (2 Hz),
10 reserved, 11 not available / do not flash.

"No DTC": an ECU with no active fault still broadcasts DM1, with the DTC bytes all 0 (SPN 0, FMI 0, OC 0) or all
FF. Such groups are not trouble codes and are skipped.

D16 (owner decision 2026-10-25): every DTC is decoded with the version-4 layout above. A DTC with CM = 1 used an
older SPN layout; it is kept but flagged ``legacy_format`` ("legacy format — requires verification").

This module reports what the ECU sent. Meanings of SPN/FMI come in stage 04; a DTC never proves a part is faulty.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, StrEnum

from app.protocols.j1939.constants import PGN_DM1, PGN_DM2

OC_NOT_AVAILABLE = 127  # J1939-73: occurrence count "not available"
DTC_SIZE = 4
_LAMP_SHIFTS = {"mil": 6, "red_stop": 4, "amber_warning": 2, "protect": 0}


class DmType(StrEnum):
    DM1 = "DM1"  # active
    DM2 = "DM2"  # previously active


DM_TYPE_BY_PGN = {PGN_DM1: DmType.DM1, PGN_DM2: DmType.DM2}


class LampState(IntEnum):
    OFF = 0
    ON = 1
    ERROR = 2
    NOT_AVAILABLE = 3


class LampFlash(IntEnum):
    SLOW = 0
    FAST = 1
    RESERVED = 2
    NOT_AVAILABLE = 3  # also "do not flash"


@dataclass(frozen=True, slots=True)
class Lamp:
    state: LampState
    flash: LampFlash

    def as_dict(self) -> dict[str, str]:
        return {"state": self.state.name.lower(), "flash": self.flash.name.lower()}


@dataclass(frozen=True, slots=True)
class LampStatus:
    mil: Lamp
    red_stop: Lamp
    amber_warning: Lamp
    protect: Lamp
    raw: bytes

    @classmethod
    def from_bytes(cls, status: int, flash: int) -> LampStatus:
        lamps = {
            name: Lamp(LampState((status >> shift) & 0x3), LampFlash((flash >> shift) & 0x3))
            for name, shift in _LAMP_SHIFTS.items()
        }
        return cls(raw=bytes((status, flash)), **lamps)

    def lit(self) -> list[str]:
        """Names of the lamps that are on, in display order."""
        return [name for name in _LAMP_SHIFTS if getattr(self, name).state is LampState.ON]

    def as_dict(self) -> dict[str, dict[str, str]]:
        return {name: getattr(self, name).as_dict() for name in _LAMP_SHIFTS}


@dataclass(frozen=True, slots=True)
class Dtc:
    spn: int
    fmi: int
    oc: int
    cm: int
    raw: bytes  # the 4 bytes as received
    source_address: int

    @classmethod
    def from_bytes(cls, raw: bytes, source_address: int) -> Dtc:
        if len(raw) != DTC_SIZE:
            raise ValueError("A DTC is 4 bytes")
        return cls(
            spn=raw[0] | (raw[1] << 8) | ((raw[2] >> 5) << 16),
            fmi=raw[2] & 0x1F,
            oc=raw[3] & 0x7F,
            cm=raw[3] >> 7,
            raw=bytes(raw),
            source_address=source_address,
        )

    @property
    def oc_available(self) -> bool:
        return self.oc != OC_NOT_AVAILABLE

    @property
    def legacy_format(self) -> bool:
        """D16: CM = 1 means an older SPN layout; the SPN shown requires verification."""
        return self.cm == 1


@dataclass(frozen=True, slots=True)
class DiagnosticMessage:
    dm_type: DmType
    source_address: int
    lamps: LampStatus
    dtcs: tuple[Dtc, ...]
    raw: bytes
    timestamp: float


def _is_no_dtc(raw: bytes) -> bool:
    return raw in (b"\x00\x00\x00\x00", b"\xff\xff\xff\xff")


def decode_dm(data: bytes, dm_type: DmType, source_address: int, timestamp: float = 0.0) -> DiagnosticMessage:
    """Decode a DM1 or DM2 payload (single frame or reassembled multi-packet)."""
    if len(data) < 2:
        raise ValueError("DM1/DM2 payload needs at least the two lamp bytes")
    dtcs = []
    for offset in range(2, len(data) - DTC_SIZE + 1, DTC_SIZE):
        raw = data[offset : offset + DTC_SIZE]
        if not _is_no_dtc(raw):
            dtcs.append(Dtc.from_bytes(raw, source_address))
    return DiagnosticMessage(
        dm_type=dm_type,
        source_address=source_address,
        lamps=LampStatus.from_bytes(data[0], data[1]),
        dtcs=tuple(dtcs),
        raw=bytes(data),
        timestamp=timestamp,
    )


def encode_dm(lamps: tuple[int, int], dtcs: list[tuple[int, int, int, int]]) -> bytes:
    """Build a DM1/DM2 payload from lamp bytes and (spn, fmi, oc, cm) tuples (used by the simulator).

    With no DTCs the result is the 8-byte "no DTC" frame: lamps, 00 00 00 00, FF FF.
    """
    payload = bytearray(lamps)
    if not dtcs:
        return bytes(payload) + b"\x00\x00\x00\x00\xff\xff"
    for spn, fmi, oc, cm in dtcs:
        payload += bytes((spn & 0xFF, (spn >> 8) & 0xFF, ((spn >> 16) & 0x7) << 5 | (fmi & 0x1F), (cm << 7) | (oc & 0x7F)))
    if len(payload) < 8:
        payload += b"\xff" * (8 - len(payload))  # J1939-73: single-frame DM1 is padded to 8 bytes
    return bytes(payload)
