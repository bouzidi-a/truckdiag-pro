"""Signal encoding for the training simulator: physical values → J1939 PGN payloads.

Since stage 06 the layouts come from the same hand-written table the live decoder uses
(``databases/seed/signals.yaml`` via ``app.protocols.j1939.signals``), so the simulator and the decoder always agree.
Every row keeps its source and stays ``requires_oem_verification`` until checked against a licensed J1939DA.
"""

from __future__ import annotations

from enum import StrEnum

from app.protocols.j1939.signals import SignalCatalog, SignalDefinition, SignalStatus


class SpecialValue(StrEnum):
    NOT_AVAILABLE = "not_available"
    ERROR = "error"


# PGNs used by the simulator (names as commonly used in J1939 documentation).
PGN_EEC1 = 61444
PGN_CCVS = 65265
PGN_ET1 = 65262
PGN_EFLP1 = 65263
PGN_LFE = 65266
PGN_AMB = 65269
PGN_IC1 = 65270
PGN_VEP1 = 65271
PGN_EBC2 = 65215
PGN_AIR1 = 65198

CATALOG = SignalCatalog.from_seed()
ENCODINGS: dict[str, SignalDefinition] = {d.key: d for d in CATALOG.all()}


def signals_for_pgn(pgn: int) -> list[SignalDefinition]:
    return [d for d in ENCODINGS.values() if d.pgn == pgn]


def encode_pgn(pgn: int, values: dict[str, float | SpecialValue]) -> bytes:
    """8-byte payload for ``pgn``: known signals filled in, everything else 0xFF (not available)."""
    data = b"\xff" * 8
    for definition in signals_for_pgn(pgn):
        value = values.get(definition.key, SpecialValue.NOT_AVAILABLE)
        if value is SpecialValue.NOT_AVAILABLE:
            raw = definition.not_available_raw
        elif value is SpecialValue.ERROR:
            raw = definition.error_raw
        else:
            raw = definition.encode_raw(float(value))
        data = definition.insert(data, raw)
    return data


def decode_signal(signal: str, data: bytes) -> float | SpecialValue:
    """Physical value for tests and tools; reserved patterns come back as ``SpecialValue``."""
    decoded = ENCODINGS[signal].decode(data)
    if decoded.status is SignalStatus.NOT_AVAILABLE:
        return SpecialValue.NOT_AVAILABLE
    if decoded.status is SignalStatus.ERROR:
        return SpecialValue.ERROR
    assert decoded.value is not None
    return decoded.value
