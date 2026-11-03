"""Live-data decoder (stage 06): J1939 messages → physical values per signal and source address.

``LiveDecoder`` subscribes to the ``J1939Parser`` (listener thread) and feeds a ``LiveStore``: latest value, a
bounded history for graphs and recent update statistics for the quality indicator. The GUI reads snapshots on a
timer, so a busy bus never blocks the window. ``LiveStore`` is also what playback fills, so the dashboard, table
and graphs show live, simulated and played-back data the same way (and label which one it is).

Read-only: nothing is requested or sent (listen-only, D9). Values are never interpolated or filled in.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from app.protocols.j1939.message import J1939Message
from app.protocols.j1939.parser import J1939Parser
from app.protocols.j1939.signals import SignalCatalog, SignalDefinition, SignalStatus
from app.services.staleness import QUALITY_WINDOW_S, Quality, is_stale, quality, timeout_for

HISTORY_S = 600.0  # graphs keep the last 10 minutes
HISTORY_POINTS = 20_000


@dataclass(frozen=True)
class SignalValue:
    key: str
    spn: int | None
    source_address: int
    value: float | None  # physical value in the definition's unit (kPa for pressures)
    raw: int | None
    timestamp: float  # monotonic (live) or recording time (playback)
    status: SignalStatus


@dataclass(frozen=True)
class LiveSignal:
    definition: SignalDefinition
    source_address: int | None  # None: never received from any ECU
    value: float | None
    status: SignalStatus  # ok / not_available / error / out_of_range / stale / missing
    age_s: float | None
    quality: Quality | None

    @property
    def is_current(self) -> bool:
        return self.status in (SignalStatus.OK, SignalStatus.OUT_OF_RANGE)


class _Track:
    __slots__ = ("last", "history", "times", "bad")

    def __init__(self) -> None:
        self.last: SignalValue | None = None
        self.history: deque[tuple[float, float | None]] = deque(maxlen=HISTORY_POINTS)
        self.times: deque[float] = deque()
        self.bad: deque[bool] = deque()


class LiveStore:
    """Thread-safe latest values, history and statistics, keyed by (signal key, source address)."""

    def __init__(
        self,
        catalog: SignalCatalog,
        stale_timeout_s: Callable[[], float] = lambda: 3.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.catalog = catalog
        self._stale_timeout_s = stale_timeout_s
        self.clock = clock
        self._lock = threading.Lock()
        self._tracks: dict[tuple[str, int], _Track] = {}
        self._subscribers: list[Callable[[SignalValue], None]] = []

    def subscribe(self, callback: Callable[[SignalValue], None]) -> None:
        with self._lock:
            self._subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[SignalValue], None]) -> None:
        with self._lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)

    def feed(self, sample: SignalValue) -> None:
        with self._lock:
            track = self._tracks.get((sample.key, sample.source_address))
            if track is None:
                track = self._tracks[(sample.key, sample.source_address)] = _Track()
            track.last = sample
            plotted = sample.value if sample.status in (SignalStatus.OK, SignalStatus.OUT_OF_RANGE) else None
            track.history.append((sample.timestamp, plotted))
            while track.history and track.history[0][0] < sample.timestamp - HISTORY_S:
                track.history.popleft()
            track.times.append(sample.timestamp)
            track.bad.append(sample.status in (SignalStatus.ERROR, SignalStatus.NOT_AVAILABLE))
            while track.times and track.times[0] < sample.timestamp - QUALITY_WINDOW_S:
                track.times.popleft()
                track.bad.popleft()
            subscribers = list(self._subscribers)
        for callback in subscribers:
            callback(sample)

    def clear(self) -> None:
        with self._lock:
            self._tracks.clear()

    def _live_signal(self, definition: SignalDefinition, sa: int, track: _Track, now: float) -> LiveSignal:
        last = track.last
        assert last is not None
        age = max(0.0, now - last.timestamp)
        timeout = timeout_for(definition.expected_period_s, self._stale_timeout_s())
        status = SignalStatus.STALE if is_stale(last.timestamp, now, timeout) else last.status
        q = quality(list(track.times), list(track.bad), definition.expected_period_s, now)
        return LiveSignal(definition, sa, last.value, status, age, q)

    def snapshot(self, now: float | None = None, include_missing: bool = True) -> list[LiveSignal]:
        now = self.clock() if now is None else now
        result: list[LiveSignal] = []
        with self._lock:
            seen = set()
            for (key, sa), track in sorted(self._tracks.items()):
                if key not in self.catalog:
                    continue
                seen.add(key)
                result.append(self._live_signal(self.catalog.get(key), sa, track, now))
        if include_missing:
            for definition in self.catalog.all():
                if definition.key not in seen:
                    result.append(LiveSignal(definition, None, None, SignalStatus.MISSING, None, None))
        return sorted(result, key=lambda s: (s.definition.name_en.lower(), s.source_address or 0))

    def signal(self, key: str, source_address: int | None = None, now: float | None = None) -> LiveSignal | None:
        """One signal (the lowest source address if ``source_address`` is None); MISSING if never received."""
        if key not in self.catalog:
            return None
        now = self.clock() if now is None else now
        definition = self.catalog.get(key)
        with self._lock:
            candidates = sorted(
                (sa, track) for (k, sa), track in self._tracks.items()
                if k == key and (source_address is None or sa == source_address)
            )
            if candidates:
                sa, track = candidates[0]
                return self._live_signal(definition, sa, track, now)
        return LiveSignal(definition, source_address, None, SignalStatus.MISSING, None, None)

    def history(self, key: str, source_address: int) -> list[tuple[float, float | None]]:
        with self._lock:
            track = self._tracks.get((key, source_address))
            return list(track.history) if track else []

    def sources(self, key: str) -> list[int]:
        with self._lock:
            return sorted(sa for (k, sa) in self._tracks if k == key)


def decode_message(catalog: SignalCatalog, message: J1939Message) -> list[SignalValue]:
    return [
        SignalValue(d.key, d.spn, message.sa, decoded.value, decoded.raw, message.timestamp, decoded.status)
        for d in catalog.for_pgn(message.pgn)
        for decoded in (d.decode(message.data),)
    ]


class LiveDecoder:
    def __init__(
        self,
        parser: J1939Parser,
        catalog: SignalCatalog,
        stale_timeout_s: Callable[[], float] = lambda: 3.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._parser = parser
        self.catalog = catalog
        self.store = LiveStore(catalog, stale_timeout_s, clock)
        self.messages = 0
        parser.subscribe(self.on_message)

    def on_message(self, message: J1939Message) -> None:
        if message.pgn not in self.catalog.pgns:
            return
        self.messages += 1
        for sample in decode_message(self.catalog, message):
            self.store.feed(sample)

    def close(self) -> None:
        self._parser.unsubscribe(self.on_message)


class DataMode(StrEnum):
    NONE = "none"
    LIVE = "live"
    SIMULATION = "simulation"
    PLAYBACK = "playback"


class LiveDataHub:
    """What the dashboard, live table and graphs show: the connection's decoder, or a playback."""

    def __init__(self, manager: object) -> None:
        self.manager = manager
        self.playback: object | None = None  # app.services.playback.Playback while playing
        self.selected: set[tuple[str, int]] = set()  # (signal key, source address) chosen for graphs

    @property
    def store(self) -> LiveStore | None:
        if self.playback is not None:
            return self.playback.store  # type: ignore[attr-defined]
        live = getattr(self.manager, "live", None)
        return live.store if live is not None else None

    @property
    def mode(self) -> DataMode:
        if self.playback is not None:
            return DataMode.PLAYBACK
        info = getattr(self.manager, "info", None)
        if info is None:
            return DataMode.NONE
        return DataMode.SIMULATION if info.is_simulation else DataMode.LIVE
