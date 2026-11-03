"""Playback of a recording (stage 06): stored samples, or a raw CAN log decoded again, replayed at 0.5×–4× into
a ``LiveStore`` so the dashboard, live table and graphs show it exactly like live data — always labelled PLAYBACK.
Playback never touches a bus.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

import can

from app.communication.frame import CanFrame
from app.protocols.j1939.message import J1939Message
from app.protocols.j1939.signals import SignalCatalog, SignalStatus
from app.services.db import Database
from app.services.export import load_recording
from app.services.live_decoder import LiveStore, SignalValue, decode_message

SPEEDS = (0.5, 1.0, 2.0, 4.0)


def samples_from_recording(db: Database, recording_id: int) -> list[SignalValue]:
    data = load_recording(db, recording_id)
    return [SignalValue(s.signal, s.spn, s.sa, s.value, None, s.ts, SignalStatus(s.status)) for s in data.samples]


def samples_from_can_log(path: Path, catalog: SignalCatalog) -> list[SignalValue]:
    """Decode a raw BLF log again with the current definitions (times relative to the first frame)."""
    samples: list[SignalValue] = []
    start: float | None = None
    with can.BLFReader(str(path)) as reader:
        for message in reader:
            if message.is_error_frame or not message.is_extended_id:
                continue
            start = message.timestamp if start is None else start
            frame = CanFrame(message.arbitration_id, True, bytes(message.data), timestamp=message.timestamp - start)
            samples.extend(decode_message(catalog, J1939Message.from_frame(frame)))
    return samples


class Playback:
    def __init__(
        self,
        samples: list[SignalValue],
        catalog: SignalCatalog,
        *,
        title: str = "",
        speed: float = 1.0,
        stale_timeout_s: Callable[[], float] = lambda: 3.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._samples = sorted(samples, key=lambda s: s.timestamp)
        self.title = title
        self._clock = clock
        self._index = 0
        self.start_time = self._samples[0].timestamp if self._samples else 0.0
        self.end_time = self._samples[-1].timestamp if self._samples else 0.0
        self._position = self.start_time
        self._last: float | None = None
        self.paused = False
        self.speed = 1.0
        self.set_speed(speed)
        self.store = LiveStore(catalog, stale_timeout_s, clock=lambda: self._position)

    @property
    def position(self) -> float:
        return self._position

    @property
    def finished(self) -> bool:
        return self._index >= len(self._samples)

    def set_speed(self, speed: float) -> None:
        if speed not in SPEEDS:
            raise ValueError(f"Speed must be one of {SPEEDS}")
        self.speed = speed

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        self.paused = False
        self._last = self._clock()

    def tick(self) -> int:
        """Advance with the wall clock and feed every sample now due. Returns how many were fed."""
        now = self._clock()
        if self._last is not None and not self.paused:
            self._position += (now - self._last) * self.speed
        self._last = now
        fed = 0
        while self._index < len(self._samples) and self._samples[self._index].timestamp <= self._position:
            self.store.feed(self._samples[self._index])
            self._index += 1
            fed += 1
        return fed
