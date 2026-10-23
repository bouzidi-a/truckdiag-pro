"""CAN frame model (layer 4 of the data path). Classic CAN 2.0A/2.0B only: up to 8 data bytes."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

MAX_STANDARD_ID = 0x7FF  # 11-bit, CAN 2.0A
MAX_EXTENDED_ID = 0x1FFFFFFF  # 29-bit, CAN 2.0B (J1939)
MAX_DATA_LENGTH = 8


class Direction(StrEnum):
    RX = "rx"
    TX = "tx"


@dataclass(frozen=True, slots=True)
class CanFrame:
    arbitration_id: int
    is_extended: bool
    data: bytes = b""
    timestamp: float = 0.0  # monotonic seconds, for ordering and rates
    wall_time: float = 0.0  # Unix time (UTC), for logs and reports
    direction: Direction = Direction.RX
    channel: str = "CAN1"
    is_error_frame: bool = False
    dlc: int = field(default=-1)

    def __post_init__(self) -> None:
        data = bytes(self.data)
        object.__setattr__(self, "data", data)
        if self.dlc == -1:
            object.__setattr__(self, "dlc", len(data))
        if len(data) > MAX_DATA_LENGTH:
            raise ValueError(f"CAN 2.0 frames carry at most {MAX_DATA_LENGTH} data bytes, got {len(data)}")
        if self.dlc != len(data):
            raise ValueError(f"DLC {self.dlc} does not match {len(data)} data bytes")
        if self.is_error_frame:
            return
        limit = MAX_EXTENDED_ID if self.is_extended else MAX_STANDARD_ID
        if not 0 <= self.arbitration_id <= limit:
            kind = "29-bit" if self.is_extended else "11-bit"
            raise ValueError(f"Arbitration id 0x{self.arbitration_id:X} out of range for a {kind} identifier")

    @property
    def id_text(self) -> str:
        return f"{self.arbitration_id:08X}" if self.is_extended else f"{self.arbitration_id:03X}"

    @property
    def data_text(self) -> str:
        return " ".join(f"{b:02X}" for b in self.data)
