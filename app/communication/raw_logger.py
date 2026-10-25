"""Raw CAN logging to Vector BLF files (compact binary format, readable by python-can and common CAN tools)."""

from __future__ import annotations

import threading
from pathlib import Path

import can

from app.communication.frame import CanFrame


def to_can_message(frame: CanFrame) -> can.Message:
    return can.Message(
        timestamp=frame.wall_time,
        arbitration_id=frame.arbitration_id,
        is_extended_id=frame.is_extended,
        is_error_frame=frame.is_error_frame,
        is_rx=frame.direction == "rx",
        dlc=frame.dlc,
        data=frame.data,
        channel=frame.channel,
    )


class RawCanLogger:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._writer = can.BLFWriter(str(path))
        self._lock = threading.Lock()
        self._closed = False
        self.frame_count = 0

    def write(self, frame: CanFrame) -> None:
        with self._lock:
            if self._closed:
                return
            self._writer.on_message_received(to_can_message(frame))
            self.frame_count += 1

    def close(self) -> int:
        with self._lock:
            if not self._closed:
                self._closed = True
                self._writer.stop()
        return self.frame_count


def read_log(path: Path) -> list[can.Message]:
    return list(can.BLFReader(str(path)))
