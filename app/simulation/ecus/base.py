"""Simulated J1939 ECU: claims its address, broadcasts DM1, answers requests, uses BAM for long messages.

Runs only inside ``SimulatedVehicle`` on its private virtual bus. All identification data is fictional
("SIM…", "TRUCKDIAG SIMULATOR") and every NAME uses manufacturer code 0 as a simulator placeholder — none of it
describes a real manufacturer or product.

Simplifications (documented, simulator only):
* multi-packet answers always use BAM, also for destination-specific requests (a real ECU would use RTS/CTS);
* requests for PGNs the ECU does not support are ignored (a real ECU answers NACK to a specific request).
"""

from __future__ import annotations

import heapq
import itertools
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from app.protocols.j1939.constants import (
    GLOBAL_ADDRESS,
    PGN_ADDRESS_CLAIMED,
    PGN_COMPONENT_ID,
    PGN_DM1,
    PGN_DM2,
    PGN_ECU_ID,
    PGN_SOFTWARE_ID,
    PGN_TP_CM,
    PGN_TP_DT,
    PGN_VEHICLE_ID,
    TP_BAM_PACKET_GAP_S,
    TP_BYTES_PER_PACKET,
    TP_CM_BAM,
    TP_MAX_MESSAGE_SIZE,
)
from app.protocols.j1939.dm import encode_dm
from app.protocols.j1939.identifier import build_id
from app.protocols.j1939.message import J1939Message
from app.protocols.j1939.name import J1939Name
from app.protocols.j1939.requests import parse_request
from app.protocols.j1939.transport import packets_for

SendFn = Callable[[int, bytes], None]  # (29-bit arbitration id, data)

# Priorities: J1939-73 DM1/DM2 default 6; J1939-81 Address Claimed 6; J1939-21 TP.CM/TP.DT 7.
PRIORITY_DEFAULT = 6
PRIORITY_TP = 7
DM1_PERIOD_S = 1.0  # J1939-73: DM1 is broadcast once per second


@dataclass(frozen=True)
class SimulatedDtc:
    spn: int
    fmi: int
    oc: int = 1
    cm: int = 0


@dataclass
class SimulatedEcuConfig:
    key: str
    source_address: int
    name: J1939Name
    dm1: list[SimulatedDtc] = field(default_factory=list)
    dm2: list[SimulatedDtc] = field(default_factory=list)
    dm1_lamps: tuple[int, int] = (0x00, 0xFF)  # status byte, flash byte (FF = do not flash)
    dm2_lamps: tuple[int, int] = (0x00, 0xFF)
    component_id: str = ""
    software_ids: tuple[str, ...] = ()
    ecu_id: str = ""
    vin: str = ""
    dm1_period_s: float = DM1_PERIOD_S


def _dm_payload(lamps: tuple[int, int], dtcs: list[SimulatedDtc]) -> bytes:
    return encode_dm(lamps, [(d.spn, d.fmi, d.oc, d.cm) for d in dtcs])


class SimulatedEcu:
    def __init__(self, config: SimulatedEcuConfig, send: SendFn) -> None:
        self.config = config
        self._send = send
        self._outbox: list[tuple[float, int, int, bytes]] = []  # heap of (due, order, id, data)
        self._order = itertools.count()
        self._bam_free_at = 0.0
        self._next_dm1: float | None = None
        self._lock = threading.RLock()

    @property
    def source_address(self) -> int:
        return self.config.source_address

    def start(self, now: float) -> None:
        """Power-up: claim the address (J1939-81), then start the periodic DM1."""
        self.queue(PGN_ADDRESS_CLAIMED, self.config.name.to_bytes(), now)
        self._next_dm1 = now

    def tick(self, now: float) -> None:
        with self._lock:
            if self._next_dm1 is not None:
                while self._next_dm1 <= now:
                    self.queue(PGN_DM1, self.payload(PGN_DM1) or b"", self._next_dm1)
                    self._next_dm1 += self.config.dm1_period_s
            while self._outbox and self._outbox[0][0] <= now:
                _due, _order, arbitration_id, data = heapq.heappop(self._outbox)
                self._send(arbitration_id, data)

    def handle(self, message: J1939Message, now: float) -> None:
        """Answer a Request (PGN 59904) addressed to this ECU or to everyone."""
        if message.da not in (self.source_address, GLOBAL_ADDRESS) or message.sa == self.source_address:
            return
        pgn = parse_request(message)
        if pgn is None:
            return
        payload = self.payload(pgn)
        if payload is not None:
            self.queue(pgn, payload, now)

    def payload(self, pgn: int) -> bytes | None:
        with self._lock:
            config = self.config
            if pgn == PGN_ADDRESS_CLAIMED:
                return config.name.to_bytes()
            if pgn == PGN_DM1:
                return _dm_payload(config.dm1_lamps, config.dm1)
            if pgn == PGN_DM2:
                return _dm_payload(config.dm2_lamps, config.dm2)
            if pgn == PGN_COMPONENT_ID and config.component_id:
                return config.component_id.encode("ascii")
            if pgn == PGN_SOFTWARE_ID and config.software_ids:
                return bytes([len(config.software_ids)]) + "".join(f"{s}*" for s in config.software_ids).encode("ascii")
            if pgn == PGN_ECU_ID and config.ecu_id:
                return config.ecu_id.encode("ascii")
            if pgn == PGN_VEHICLE_ID and config.vin:
                return f"{config.vin}*".encode("ascii")
            return None

    def clear_dm2(self, now: float) -> tuple[tuple[SimulatedDtc, ...], tuple[SimulatedDtc, ...]]:
        """Clear this simulated ECU's previous faults and publish the new DM2 state."""
        with self._lock:
            before = tuple(self.config.dm2)
            self.config.dm2.clear()
            after = tuple(self.config.dm2)
            self.queue(PGN_DM2, _dm_payload(self.config.dm2_lamps, self.config.dm2), now)
            return before, after

    def queue(self, pgn: int, data: bytes, now: float) -> None:
        """Schedule ``data``: one frame if it fits in 8 bytes, otherwise a BAM transfer (one at a time)."""
        if len(data) > TP_MAX_MESSAGE_SIZE:
            raise ValueError("Message too long for the transport protocol")
        if len(data) <= 8:
            frame = data + b"\xff" * (8 - len(data))  # J1939: unused bytes are FF
            self._push(now, build_id(pgn, self.source_address, GLOBAL_ADDRESS, PRIORITY_DEFAULT), frame)
            return
        start = max(now, self._bam_free_at)
        packets = packets_for(len(data))
        announce = bytes(
            (TP_CM_BAM, len(data) & 0xFF, len(data) >> 8, packets, 0xFF, pgn & 0xFF, (pgn >> 8) & 0xFF, pgn >> 16)
        )
        self._push(start, build_id(PGN_TP_CM, self.source_address, GLOBAL_ADDRESS, PRIORITY_TP), announce)
        padded = data + b"\xff" * (packets * TP_BYTES_PER_PACKET - len(data))
        dt_id = build_id(PGN_TP_DT, self.source_address, GLOBAL_ADDRESS, PRIORITY_TP)
        for seq in range(1, packets + 1):
            chunk = padded[(seq - 1) * TP_BYTES_PER_PACKET : seq * TP_BYTES_PER_PACKET]
            self._push(start + seq * TP_BAM_PACKET_GAP_S, dt_id, bytes([seq]) + chunk)
        self._bam_free_at = start + (packets + 1) * TP_BAM_PACKET_GAP_S

    def _push(self, due: float, arbitration_id: int, data: bytes) -> None:
        heapq.heappush(self._outbox, (due, next(self._order), arbitration_id, data))
