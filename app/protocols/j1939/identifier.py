"""29-bit J1939 identifier: priority, EDP, DP, PF, PS, SA (SAE J1939-21 §5.2).

Bit layout, most significant first::

    28..26 priority | 25 EDP | 24 DP | 23..16 PF | 15..8 PS | 7..0 SA

PDU1 (PF < 240): PS is the destination address and the PGN's low byte is 0.
PDU2 (PF >= 240): PS is the group extension, part of the PGN; the message is always broadcast.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.protocols.j1939.constants import GLOBAL_ADDRESS

PDU2_THRESHOLD = 240  # J1939-21 §5.2.4: PF 0..239 = PDU1, 240..255 = PDU2
MAX_PRIORITY = 7
MAX_PGN = 0x3FFFF  # 18 bits: EDP, DP, PF, PS


@dataclass(frozen=True, slots=True)
class J1939Id:
    priority: int
    edp: int
    dp: int
    pf: int
    ps: int
    sa: int

    @classmethod
    def parse(cls, arbitration_id: int) -> J1939Id:
        if not 0 <= arbitration_id <= 0x1FFFFFFF:
            raise ValueError(f"Not a 29-bit identifier: 0x{arbitration_id:X}")
        return cls(
            priority=(arbitration_id >> 26) & 0x7,
            edp=(arbitration_id >> 25) & 0x1,
            dp=(arbitration_id >> 24) & 0x1,
            pf=(arbitration_id >> 16) & 0xFF,
            ps=(arbitration_id >> 8) & 0xFF,
            sa=arbitration_id & 0xFF,
        )

    @property
    def is_pdu1(self) -> bool:
        return self.pf < PDU2_THRESHOLD

    @property
    def pgn(self) -> int:
        low = 0 if self.is_pdu1 else self.ps
        return (self.edp << 17) | (self.dp << 16) | (self.pf << 8) | low

    @property
    def da(self) -> int:
        """Destination address: PS for PDU1, global (0xFF) for PDU2."""
        return self.ps if self.is_pdu1 else GLOBAL_ADDRESS

    @property
    def arbitration_id(self) -> int:
        return (
            (self.priority << 26) | (self.edp << 25) | (self.dp << 24) | (self.pf << 16) | (self.ps << 8) | self.sa
        )


def build_id(pgn: int, sa: int, da: int = GLOBAL_ADDRESS, priority: int = 6) -> int:
    """29-bit identifier for ``pgn`` from ``sa``; ``da`` is used only for PDU1 PGNs."""
    if not 0 <= pgn <= MAX_PGN:
        raise ValueError(f"PGN out of range: {pgn}")
    if not 0 <= priority <= MAX_PRIORITY:
        raise ValueError(f"Priority out of range: {priority}")
    for name, value in (("source", sa), ("destination", da)):
        if not 0 <= value <= 0xFF:
            raise ValueError(f"{name} address out of range: {value}")
    pf = (pgn >> 8) & 0xFF
    if pf < PDU2_THRESHOLD:
        if pgn & 0xFF:
            raise ValueError(f"PDU1 PGN {pgn} must have a zero low byte")
        ps = da
    else:
        ps = pgn & 0xFF
    return J1939Id(priority, (pgn >> 17) & 1, (pgn >> 16) & 1, pf, ps, sa).arbitration_id
