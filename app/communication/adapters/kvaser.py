"""Kvaser through CANlib (best-effort: tested when hardware is available). Hardware listen-only: yes (silent
driver mode). Two logical channels: CAN1 = channel 0, CAN2 = channel 1."""

from __future__ import annotations

from typing import Any

from app.communication.adapters.base import PythonCanInterface, two_channel_index
from app.communication.interface import DEFAULT_CHANNEL, SECONDARY_CHANNEL

DRIVER_MODE_SILENT = False  # python-can kvaser: driver_mode=False → canDRIVER_SILENT


class KvaserInterface(PythonCanInterface):
    backend = "kvaser"
    product_name = "Kvaser"
    logical_channels = (DEFAULT_CHANNEL, SECONDARY_CHANNEL)
    hardware_listen_only = True

    def device_channel(self, channel: str) -> Any:
        base = int(self.device) if self.device is not None else 0
        return base + two_channel_index(channel)

    def listen_only_kwargs(self) -> dict[str, Any]:
        return {"driver_mode": DRIVER_MODE_SILENT}
