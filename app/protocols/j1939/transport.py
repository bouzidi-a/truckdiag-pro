"""J1939-21 transport protocol: reassembles messages of 9..1785 bytes sent as TP.CM + TP.DT frames.

Listen-only (owner decision D9): this module only *receives*. It reassembles

* BAM transfers (broadcast, to address 0xFF), and
* RTS/CTS transfers between two other nodes that it overhears (it follows the receiver's CTS frames).

It never answers RTS with CTS and never sends EndOfMsgAck or Abort.

TP.CM data layout (J1939-21 §5.10.3, 8 bytes, PGN of the carried message in bytes 6..8, little-endian)::

    RTS   16, size lo, size hi, total packets, max packets per CTS, PGN
    CTS   17, packets to send, next packet number, FF, FF, PGN
    EoMA  19, size lo, size hi, total packets, FF, PGN
    BAM   32, size lo, size hi, total packets, FF, PGN
    Abort 255, reason, FF, FF, FF, PGN

TP.DT data (J1939-21 §5.10.4): byte 1 = sequence number 1..255, bytes 2..8 = 7 data bytes (last packet padded FF).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from app.protocols.j1939.constants import (
    GLOBAL_ADDRESS,
    PGN_TP_CM,
    PGN_TP_DT,
    TP_BYTES_PER_PACKET,
    TP_CM_ABORT,
    TP_CM_BAM,
    TP_CM_CTS,
    TP_CM_END_OF_MSG_ACK,
    TP_CM_RTS,
    TP_MAX_MESSAGE_SIZE,
    TP_MIN_MESSAGE_SIZE,
    TP_T1_S,
    TP_T2_S,
    TP_T3_S,
    TP_T4_S,
)
from app.protocols.j1939.message import J1939Message


class AbortReason(StrEnum):
    TIMEOUT = "timeout"  # T1..T4 expired
    BAD_SEQUENCE = "bad_sequence"  # missing, repeated or out-of-order TP.DT packet
    CONNECTION_ABORT = "connection_abort"  # a node sent TP.CM Abort
    REPLACED = "replaced"  # a new BAM/RTS from the same sender started before the old one finished
    INVALID_ANNOUNCE = "invalid_announce"  # size or packet count in BAM/RTS not valid


@dataclass(frozen=True)
class TransportAbort:
    sa: int
    da: int
    pgn: int
    reason: AbortReason
    timestamp: float
    abort_code: int | None = None  # J1939-21 abort reason byte, for CONNECTION_ABORT


TransportResult = J1939Message | TransportAbort


def _pgn_from_cm(data: bytes) -> int:
    return data[5] | (data[6] << 8) | (data[7] << 16)


def packets_for(size: int) -> int:
    return -(-size // TP_BYTES_PER_PACKET)


@dataclass
class _Session:
    sa: int
    da: int
    pgn: int
    priority: int
    size: int
    total_packets: int
    is_bam: bool
    deadline: float
    data: bytearray = field(default_factory=bytearray)
    next_seq: int = 1
    window_end: int = 0  # last packet allowed by the latest CTS (RTS/CTS only); 0 = no CTS yet

    @property
    def key(self) -> tuple[int, int]:
        return (self.sa, self.da)


class TransportReassembler:
    """Feed every J1939 message; TP frames are consumed, finished transfers come back as J1939 messages."""

    def __init__(self) -> None:
        self._sessions: dict[tuple[int, int], _Session] = {}

    @property
    def active_sessions(self) -> int:
        return len(self._sessions)

    @staticmethod
    def is_transport(message: J1939Message) -> bool:
        return message.pgn in (PGN_TP_CM, PGN_TP_DT)

    def feed(self, message: J1939Message) -> list[TransportResult]:
        if len(message.data) < 8:
            return []  # J1939-21: TP frames always carry 8 bytes; ignore malformed ones
        if message.pgn == PGN_TP_CM:
            return self._on_cm(message)
        if message.pgn == PGN_TP_DT:
            return self._on_dt(message)
        return []

    def expire(self, now: float) -> list[TransportAbort]:
        expired = [s for s in self._sessions.values() if s.deadline < now]
        return [self._abort(s, AbortReason.TIMEOUT, now) for s in expired]

    # --- connection management ---

    def _on_cm(self, message: J1939Message) -> list[TransportResult]:
        data, now = message.data, message.timestamp
        control = data[0]
        if control in (TP_CM_BAM, TP_CM_RTS):
            if control == TP_CM_BAM and message.da != GLOBAL_ADDRESS:
                return []
            if control == TP_CM_RTS and message.da == GLOBAL_ADDRESS:
                return []
            return self._announce(message, is_bam=control == TP_CM_BAM)
        # CTS and EndOfMsgAck come from the receiver: the session is keyed (sender = DA, receiver = SA).
        if control == TP_CM_CTS:
            session = self._sessions.get((message.da, message.sa))
            if session is None or session.is_bam:
                return []
            count, next_packet = data[1], data[2]
            if count == 0:  # "hold the connection open"
                session.deadline = now + TP_T4_S
                return []
            if not 1 <= next_packet <= session.next_seq or next_packet > session.total_packets:
                return [self._abort(session, AbortReason.BAD_SEQUENCE, now)]
            # A CTS may ask again for packets already sent (retransmission): drop them and restart there.
            del session.data[(next_packet - 1) * TP_BYTES_PER_PACKET :]
            session.next_seq = next_packet
            session.window_end = min(next_packet + count - 1, session.total_packets)
            session.deadline = now + TP_T2_S
            return []
        if control == TP_CM_END_OF_MSG_ACK:
            self._sessions.pop((message.da, message.sa), None)
            return []
        if control == TP_CM_ABORT:
            session = self._sessions.get((message.sa, message.da)) or self._sessions.get((message.da, message.sa))
            if session is None:
                return []
            return [self._abort(session, AbortReason.CONNECTION_ABORT, now, abort_code=data[1])]
        return []

    def _announce(self, message: J1939Message, *, is_bam: bool) -> list[TransportResult]:
        data, now = message.data, message.timestamp
        size = data[1] | (data[2] << 8)
        total = data[3]
        pgn = _pgn_from_cm(data)
        results: list[TransportResult] = []
        old = self._sessions.get((message.sa, message.da))
        if old is not None:
            results.append(self._abort(old, AbortReason.REPLACED, now))
        if not TP_MIN_MESSAGE_SIZE <= size <= TP_MAX_MESSAGE_SIZE or total != packets_for(size):
            results.append(TransportAbort(message.sa, message.da, pgn, AbortReason.INVALID_ANNOUNCE, now))
            return results
        session = _Session(
            sa=message.sa,
            da=message.da,
            pgn=pgn,
            priority=message.priority,
            size=size,
            total_packets=total,
            is_bam=is_bam,
            deadline=now + (TP_T1_S if is_bam else TP_T3_S),
        )
        self._sessions[session.key] = session
        return results

    # --- data transfer ---

    def _on_dt(self, message: J1939Message) -> list[TransportResult]:
        session = self._sessions.get((message.sa, message.da))
        if session is None:
            return []  # packet of a transfer we did not see start (or already aborted)
        now, seq = message.timestamp, message.data[0]
        if seq != session.next_seq or (not session.is_bam and seq > session.window_end):
            return [self._abort(session, AbortReason.BAD_SEQUENCE, now)]
        session.data += message.data[1:8]
        session.next_seq += 1
        if session.next_seq > session.total_packets:
            del self._sessions[session.key]
            return [
                J1939Message(
                    pgn=session.pgn,
                    priority=session.priority,
                    sa=session.sa,
                    da=session.da,
                    data=bytes(session.data[: session.size]),
                    timestamp=now,
                    multi_packet=True,
                )
            ]
        at_window_end = not session.is_bam and session.next_seq > session.window_end
        session.deadline = now + (TP_T3_S if at_window_end else TP_T1_S)
        return []

    def _abort(
        self, session: _Session, reason: AbortReason, now: float, abort_code: int | None = None
    ) -> TransportAbort:
        self._sessions.pop(session.key, None)
        return TransportAbort(session.sa, session.da, session.pgn, reason, now, abort_code)
