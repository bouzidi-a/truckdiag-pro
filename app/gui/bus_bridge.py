"""Brings listener data into the GUI thread in batches (every 100 ms), so a busy bus never blocks the window."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

from app.communication.can_frame_listener import CanFrameListener

DEFAULT_INTERVAL_MS = 100


class BusBridge(QObject):
    frames_received = Signal(list)  # list[CanFrame]
    statistics_updated = Signal(object)  # BusStatistics
    events_received = Signal(list)  # list[ListenerEvent]

    def __init__(self, interval_ms: int = DEFAULT_INTERVAL_MS, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._listener: CanFrameListener | None = None
        self.ticks = 0
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.tick)

    def attach(self, listener: CanFrameListener) -> None:
        self._listener = listener
        self._timer.start()

    def detach(self) -> None:
        self._timer.stop()
        if self._listener is not None:
            self.tick()  # deliver what is left
        self._listener = None

    def tick(self) -> None:
        self.ticks += 1
        listener = self._listener
        if listener is None:
            return
        frames = listener.drain_frames()
        if frames:
            self.frames_received.emit(frames)
        events = listener.drain_events()
        if events:
            self.events_received.emit(events)
        self.statistics_updated.emit(listener.statistics())
