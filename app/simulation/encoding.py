"""Signal encoding table: how a physical value is put into (and, from stage 06, read from) a J1939 PGN payload.

Owner decision (2026-11-01): a small **hand-written** table, no copied SAE tables. Each row records where the
layout came from and is marked ``requires_oem_verification`` until it is checked against a licensed J1939 Digital
Annex (stage 04's importer can bring licensed data into the local database; it never goes into the repository).

J1939 data conventions used here (SAE J1939-71 general rules, reference only): little-endian multi-byte values,
unused bytes 0xFF; for a value field, all bits 1 = "not available" and 0xFE / 0xFExx = "error indicator".
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

SOURCE = "TruckDiag Pro hand-written encoding table (stage 05); verify against a licensed J1939DA"
VERIFICATION = "requires_oem_verification"


class SpecialValue(StrEnum):
    NOT_AVAILABLE = "not_available"
    ERROR = "error"


@dataclass(frozen=True)
class SignalEncoding:
    signal: str  # internal name used by scenarios and (stage 06) live data
    spn: int
    pgn: int
    start_byte: int  # 0-based
    length: int  # bytes (1 or 2)
    resolution: float
    offset: float
    unit: str
    minimum: float
    maximum: float
    source: str = SOURCE
    verification: str = VERIFICATION

    @property
    def raw_max(self) -> int:
        """Largest valid raw value (the top of the range is reserved for error / not available)."""
        return 0xFA if self.length == 1 else 0xFAFF

    def encode(self, value: float | SpecialValue) -> int:
        if value is SpecialValue.NOT_AVAILABLE:
            return 0xFF if self.length == 1 else 0xFFFF
        if value is SpecialValue.ERROR:
            return 0xFE if self.length == 1 else 0xFE00
        raw = round((value - self.offset) / self.resolution)
        return max(0, min(self.raw_max, raw))

    def decode(self, raw: int) -> float | SpecialValue:
        if raw > self.raw_max:
            return SpecialValue.NOT_AVAILABLE if raw == (0xFF if self.length == 1 else 0xFFFF) else SpecialValue.ERROR
        return raw * self.resolution + self.offset


# PGNs used by the simulator (names as commonly used in J1939 documentation; hand-written list).
PGN_EEC1 = 61444  # electronic engine controller 1
PGN_CCVS = 65265  # cruise control / vehicle speed
PGN_ET1 = 65262  # engine temperature 1
PGN_EFLP1 = 65263  # engine fluid level / pressure 1
PGN_LFE = 65266  # fuel economy (liquid)
PGN_AMB = 65269  # ambient conditions
PGN_IC1 = 65270  # inlet / exhaust conditions 1
PGN_VEP1 = 65271  # vehicle electrical power 1
PGN_EBC2 = 65215  # wheel speed information
PGN_AIR1 = 65198  # air supply pressure

ENCODINGS: dict[str, SignalEncoding] = {
    e.signal: e
    for e in (
        SignalEncoding("engine_speed", 190, PGN_EEC1, 3, 2, 0.125, 0.0, "rpm", 0.0, 8031.875),
        SignalEncoding("engine_torque", 513, PGN_EEC1, 2, 1, 1.0, -125.0, "%", -125.0, 125.0),
        SignalEncoding("vehicle_speed", 84, PGN_CCVS, 1, 2, 1 / 256, 0.0, "km/h", 0.0, 250.996),
        SignalEncoding("coolant_temp", 110, PGN_ET1, 0, 1, 1.0, -40.0, "°C", -40.0, 210.0),
        SignalEncoding("oil_pressure", 100, PGN_EFLP1, 3, 1, 4.0, 0.0, "kPa", 0.0, 1000.0),
        SignalEncoding("fuel_rate", 183, PGN_LFE, 0, 2, 0.05, 0.0, "L/h", 0.0, 3212.75),
        SignalEncoding("ambient_temp", 171, PGN_AMB, 3, 2, 0.03125, -273.0, "°C", -273.0, 1734.96875),
        SignalEncoding("intake_manifold_pressure", 102, PGN_IC1, 1, 1, 2.0, 0.0, "kPa", 0.0, 500.0),
        SignalEncoding("exhaust_temp", 173, PGN_IC1, 5, 2, 0.03125, -273.0, "°C", -273.0, 1734.96875),
        SignalEncoding("battery_potential", 168, PGN_VEP1, 4, 2, 0.05, 0.0, "V", 0.0, 3212.75),
        SignalEncoding("wheel_speed", 904, PGN_EBC2, 0, 2, 1 / 256, 0.0, "km/h", 0.0, 250.996),
        SignalEncoding("air_pressure", 1087, PGN_AIR1, 2, 1, 8.0, 0.0, "kPa", 0.0, 2000.0),
    )
}


def signals_for_pgn(pgn: int) -> list[SignalEncoding]:
    return [e for e in ENCODINGS.values() if e.pgn == pgn]


def encode_pgn(pgn: int, values: dict[str, float | SpecialValue]) -> bytes:
    """8-byte payload for ``pgn``: known signals filled in, everything else 0xFF (not available)."""
    data = bytearray(b"\xff" * 8)
    for encoding in signals_for_pgn(pgn):
        value = values.get(encoding.signal, SpecialValue.NOT_AVAILABLE)
        raw = encoding.encode(value)
        data[encoding.start_byte:encoding.start_byte + encoding.length] = raw.to_bytes(encoding.length, "little")
    return bytes(data)


def decode_signal(signal: str, data: bytes) -> float | SpecialValue:
    encoding = ENCODINGS[signal]
    raw = int.from_bytes(data[encoding.start_byte:encoding.start_byte + encoding.length], "little")
    return encoding.decode(raw)
