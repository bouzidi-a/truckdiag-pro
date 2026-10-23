"""CAN frame listener (layer 4): reads frames on a background thread, keeps statistics, watches bus health.

It never touches the GUI: the GUI polls ``drain_frames()``, ``drain_events()`` and ``statistics()`` on a timer
(see ``app/gui/bus_bridge.py``), so a busy bus cannot freeze the window.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from app.communication.frame import CanFrame
from app.communication.interface import BusState, ErrorCounters, HardwareInterface, InterfaceError, InterfaceLostError

log = logging.getLogger(__name__)

RATE_WINDOW_S = 1.0
STUFFING_FACTOR = 1.2  # average bit-stuffing overhead used for the bus-load estimate
DEFAULT_RECONNECT_DELAYS_S = (0.5, 1.0, 2.0, 5.0, 10.0)


def frame_bits(frame: CanFrame) -> float:
    """Approximate bits on the wire for one frame (overhead + data, with bit stuffing)."""
    overhead = 67 if frame.is_extended else 47
    return (overhead + 8 * frame.dlc) * STUFFING_FACTOR


class ListenerState(StrEnum):
    STOPPED = "stopped"
    RUNNING = "running"
    RECONNECTING = "reconnecting"
    FAILED = "failed"


class BusWarning(StrEnum):
    OFFLINE = "offline"  # no valid frame for longer than the offline timeout
    OVERLOAD = "overload"  # estimated bus load above the threshold
    ERROR_FRAMES = "error_frames"  # error frames seen in the last second
    ERROR_WARNING = "error_warning"  # interface reports error-warning state
    ERROR_PASSIVE = "error_passive"
    BUS_OFF = "bus_off"
    RECONNECTING = "reconnecting"


@dataclass(frozen=True)
class ListenerEvent:
    kind: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BusStatistics:
    state: ListenerState
    bus_state: BusState
    total_frames: int
    error_frames: int
    frames_per_second: float
    bus_load_percent: float
    unique_ids: int
    last_frame: CanFrame | None
    error_counters: ErrorCounters | None
    warnings: frozenset[BusWarning]


_BUS_STATE_WARNINGS = {
    BusState.WARNING: BusWarning.ERROR_WARNING,
    BusState.PASSIVE: BusWarning.ERROR_PASSIVE,
    BusState.BUS_OFF: BusWarning.BUS_OFF,
}


class CanFrameListener:
    def __init__(
        self,
        interface: HardwareInterface,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Any] | None = None,
        offline_timeout_s: float = 2.0,
        overload_percent: float = 80.0,
        reconnect_delays_s: Sequence[float] = DEFAULT_RECONNECT_DELAYS_S,
        max_reconnect_attempts: int | None = None,
        buffer_size: int = 5000,
        on_event: Callable[[ListenerEvent], None] | None = None,
    ) -> None:
        if interface.bitrate is None or interface.channel is None:
            raise InterfaceError("Connect the interface before starting the listener")
        self.interface = interface
        self.bitrate = interface.bitrate
        self.channel = interface.channel
        self._clock = clock
        self._stop = threading.Event()
        self._sleep = sleep or self._stop.wait
        self.offline_timeout_s = offline_timeout_s
        self.overload_percent = overload_percent
        self._reconnect_delays = tuple(reconnect_delays_s)
        self._max_reconnect_attempts = max_reconnect_attempts
        self._on_event = on_event

        self._lock = threading.Lock()
        self._frames: deque[CanFrame] = deque(maxlen=buffer_size)
        self._events: deque[ListenerEvent] = deque(maxlen=1000)
        self._subscribers: list[Callable[[CanFrame], None]] = []
        self._rate_window: deque[tuple[float, float]] = deque()  # (time, bits) of valid frames
        self._window_bits = 0.0  # running sum of bits in _rate_window (kept incrementally: O(1) per frame)
        self._error_window: deque[float] = deque()
        self._unique_ids: set[tuple[int, bool]] = set()
        self._total = 0
        self._errors = 0
        self._last_frame: CanFrame | None = None
        self._started_at = clock()
        self._last_valid_rx: float | None = None
        self._warnings: frozenset[BusWarning] = frozenset()
        self._bus_state = interface.bus_state()
        self._state = ListenerState.RUNNING
        self._thread: threading.Thread | None = None

    # --- subscribers (called on the listener thread, e.g. the raw logger) ---

    def subscribe(self, callback: Callable[[CanFrame], None]) -> None:
        with self._lock:
            self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[CanFrame], None]) -> None:
        with self._lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)

    # --- thread control ---

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("Listener already started")
        self._thread = threading.Thread(target=self._run, name="can-frame-listener", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=3)
        self._state = ListenerState.STOPPED

    def _run(self) -> None:
        while not self._stop.is_set():
            if self._state is ListenerState.FAILED:
                self._stop.wait(0.1)
                continue
            try:
                self.poll_once()
            except Exception:  # keep listening; never let one bad frame kill the thread
                log.exception("Unexpected error in CAN listener")
                self._stop.wait(0.1)

    # --- one step (the thread loop; tests call it directly) ---

    def poll_once(self, timeout: float = 0.05) -> CanFrame | None:
        try:
            frame = self.interface.receive(timeout)
        except InterfaceLostError as exc:
            self._reconnect(str(exc))
            return None
        now = self._clock()
        if frame is not None:
            self._process(frame, now)
        self._update_health(now)
        return frame

    def _process(self, frame: CanFrame, now: float) -> None:
        with self._lock:
            self._total += 1
            self._last_frame = frame
            self._frames.append(frame)
            if frame.is_error_frame:
                self._errors += 1
                self._error_window.append(now)
            else:
                self._last_valid_rx = now
                bits = frame_bits(frame)
                self._rate_window.append((now, bits))
                self._window_bits += bits
                self._unique_ids.add((frame.arbitration_id, frame.is_extended))
            subscribers = list(self._subscribers)
        for callback in subscribers:
            try:
                callback(frame)
            except Exception:
                log.exception("CAN frame subscriber failed")

    def _update_health(self, now: float) -> None:
        with self._lock:
            while self._rate_window and self._rate_window[0][0] < now - RATE_WINDOW_S:
                self._window_bits -= self._rate_window.popleft()[1]
            if not self._rate_window:
                self._window_bits = 0.0  # avoid float drift
            while self._error_window and self._error_window[0] < now - RATE_WINDOW_S:
                self._error_window.popleft()
            load = 100.0 * self._window_bits / (self.bitrate * RATE_WINDOW_S)
            silent_since = self._last_valid_rx if self._last_valid_rx is not None else self._started_at
            error_window_count = len(self._error_window)

        bus_state = self.interface.bus_state()
        if bus_state is not self._bus_state:
            self._emit("bus_state_changed", old=self._bus_state.value, new=bus_state.value)
            self._bus_state = bus_state

        warnings: set[BusWarning] = set()
        if now - silent_since > self.offline_timeout_s:
            warnings.add(BusWarning.OFFLINE)
        if load > self.overload_percent:
            warnings.add(BusWarning.OVERLOAD)
        if error_window_count:
            warnings.add(BusWarning.ERROR_FRAMES)
        if bus_state in _BUS_STATE_WARNINGS:
            warnings.add(_BUS_STATE_WARNINGS[bus_state])
        self._set_warnings(frozenset(warnings))

    def _set_warnings(self, warnings: frozenset[BusWarning]) -> None:
        old = self._warnings
        self._warnings = warnings
        for warning in sorted(warnings - old):
            self._emit("warning_raised", warning=warning.value)
        for warning in sorted(old - warnings):
            self._emit("warning_cleared", warning=warning.value)

    def _reconnect(self, reason: str) -> None:
        self._state = ListenerState.RECONNECTING
        self._set_warnings(self._warnings | {BusWarning.RECONNECTING})
        self._emit("link_lost", reason=reason)
        attempt = 0
        while not self._stop.is_set():
            if self._max_reconnect_attempts is not None and attempt >= self._max_reconnect_attempts:
                self._state = ListenerState.FAILED
                self._emit("reconnect_gave_up", attempts=attempt)
                return
            delay = self._reconnect_delays[min(attempt, len(self._reconnect_delays) - 1)]
            attempt += 1
            self._sleep(delay)
            if self._stop.is_set():
                return
            try:
                self.interface.disconnect()
                self.interface.connect(self.bitrate, self.channel)
            except InterfaceError as exc:
                self._emit("reconnect_failed", attempt=attempt, error=str(exc))
                continue
            with self._lock:
                self._last_valid_rx = None
                self._started_at = self._clock()
            self._state = ListenerState.RUNNING
            self._set_warnings(self._warnings - {BusWarning.RECONNECTING})
            self._emit("reconnected", attempts=attempt)
            return

    def _emit(self, kind: str, **details: Any) -> None:
        event = ListenerEvent(kind, details)
        with self._lock:
            self._events.append(event)
        if self._on_event is not None:
            try:
                self._on_event(event)
            except Exception:
                log.exception("Listener event handler failed")

    # --- read side (GUI thread) ---

    @property
    def state(self) -> ListenerState:
        return self._state

    def drain_frames(self) -> list[CanFrame]:
        with self._lock:
            frames = list(self._frames)
            self._frames.clear()
        return frames

    def drain_events(self) -> list[ListenerEvent]:
        with self._lock:
            events = list(self._events)
            self._events.clear()
        return events

    def statistics(self) -> BusStatistics:
        with self._lock:
            fps = len(self._rate_window) / RATE_WINDOW_S
            load = 100.0 * self._window_bits / (self.bitrate * RATE_WINDOW_S)
            return BusStatistics(
                state=self._state,
                bus_state=self._bus_state,
                total_frames=self._total,
                error_frames=self._errors,
                frames_per_second=fps,
                bus_load_percent=load,
                unique_ids=len(self._unique_ids),
                last_frame=self._last_frame,
                error_counters=self.interface.error_counters(),
                warnings=self._warnings,
            )
