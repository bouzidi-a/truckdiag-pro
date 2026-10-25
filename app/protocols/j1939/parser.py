"""``J1939Parser`` service — layer 5 of the data path (docs/01-connector-module-request.md §3).

It subscribes to the ``CanFrameListener`` (layer 4), turns 29-bit frames into ``J1939Message`` objects,
reassembles transport-protocol transfers and publishes finished messages to the application layer. It never
touches the hardware interface and never sends anything (listen-only, D9).

Subscribers are called on the listener thread; keep them short.
"""

from __future__ import annotations

import logging
import threading
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass

from app.communication.can_frame_listener import CanFrameListener
from app.communication.frame import CanFrame
from app.protocols.j1939.message import J1939Message
from app.protocols.j1939.transport import TransportAbort, TransportReassembler

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SourceActivity:
    frames: int
    first_seen: float
    last_seen: float


@dataclass(frozen=True)
class ParserStatistics:
    messages: int  # published messages (single-frame + reassembled)
    multi_packet: int  # reassembled transfers
    transport_aborts: dict[str, int]  # by AbortReason value
    ignored_frames: int  # 11-bit and error frames
    active_transfers: int


class J1939Parser:
    def __init__(self, listener: CanFrameListener | None = None) -> None:
        self._lock = threading.Lock()
        self._transport = TransportReassembler()
        self._subscribers: list[Callable[[J1939Message], None]] = []
        self._source_subscribers: list[Callable[[int, float], None]] = []
        self._sources: dict[int, SourceActivity] = {}
        self._messages = 0
        self._multi_packet = 0
        self._ignored = 0
        self._aborts: Counter[str] = Counter()
        self.recent_aborts: deque[TransportAbort] = deque(maxlen=100)
        self._listener = listener
        if listener is not None:
            listener.subscribe(self.on_frame)

    def close(self) -> None:
        if self._listener is not None:
            self._listener.unsubscribe(self.on_frame)
            self._listener = None

    def subscribe(self, callback: Callable[[J1939Message], None]) -> None:
        with self._lock:
            self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[J1939Message], None]) -> None:
        with self._lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)

    def subscribe_new_sources(self, callback: Callable[[int, float], None]) -> None:
        """``callback(source_address, timestamp)`` the first time any frame (TP included) comes from an address."""
        with self._lock:
            self._source_subscribers.append(callback)

    def on_frame(self, frame: CanFrame) -> None:
        """Listener callback (one frame). Also usable directly in tests and for log playback."""
        if frame.is_error_frame or not frame.is_extended:
            with self._lock:
                self._ignored += 1
            return
        message = J1939Message.from_frame(frame)
        with self._lock:
            activity = self._sources.get(message.sa)
            new_source = activity is None
            self._sources[message.sa] = SourceActivity(
                frames=(activity.frames if activity else 0) + 1,
                first_seen=activity.first_seen if activity else message.timestamp,
                last_seen=message.timestamp,
            )
            results: list[J1939Message | TransportAbort] = list(self._transport.expire(message.timestamp))
            if TransportReassembler.is_transport(message):
                results += self._transport.feed(message)
            else:
                results.append(message)
            publish = []
            for result in results:
                if isinstance(result, TransportAbort):
                    self._aborts[result.reason.value] += 1
                    self.recent_aborts.append(result)
                    log.debug("TP transfer aborted: %s", result)
                else:
                    self._messages += 1
                    self._multi_packet += result.multi_packet
                    publish.append(result)
            subscribers = list(self._subscribers)
            source_subscribers = list(self._source_subscribers) if new_source else []
        for source_callback in source_subscribers:
            try:
                source_callback(message.sa, message.timestamp)
            except Exception:
                log.exception("J1939 source subscriber failed")
        for result in publish:
            for callback in subscribers:
                try:
                    callback(result)
                except Exception:
                    log.exception("J1939 subscriber failed")

    def expire(self, now: float) -> list[TransportAbort]:
        """Time out stalled transfers when no frame arrives (frames call this automatically)."""
        with self._lock:
            aborts = self._transport.expire(now)
            for abort in aborts:
                self._aborts[abort.reason.value] += 1
                self.recent_aborts.append(abort)
            return aborts

    def sources(self) -> dict[int, SourceActivity]:
        with self._lock:
            return dict(self._sources)

    def statistics(self) -> ParserStatistics:
        with self._lock:
            return ParserStatistics(
                messages=self._messages,
                multi_packet=self._multi_packet,
                transport_aborts=dict(self._aborts),
                ignored_frames=self._ignored,
                active_transfers=self._transport.active_sessions,
            )
