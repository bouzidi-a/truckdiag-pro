"""J1939 message: one parameter group from one source, single-frame or reassembled from the transport protocol."""

from __future__ import annotations

from dataclasses import dataclass

from app.communication.frame import CanFrame
from app.protocols.j1939.identifier import J1939Id


@dataclass(frozen=True, slots=True)
class J1939Message:
    pgn: int
    priority: int
    sa: int
    da: int
    data: bytes
    timestamp: float  # monotonic seconds of the (last) frame
    multi_packet: bool = False

    @classmethod
    def from_frame(cls, frame: CanFrame) -> J1939Message:
        if not frame.is_extended or frame.is_error_frame:
            raise ValueError("J1939 messages use valid 29-bit frames only")
        ident = J1939Id.parse(frame.arbitration_id)
        return cls(ident.pgn, ident.priority, ident.sa, ident.da, frame.data, frame.timestamp)

    @property
    def data_text(self) -> str:
        return " ".join(f"{b:02X}" for b in self.data)
