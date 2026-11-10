"""SocketCAN (Linux only, for later). Listen-only is a system setting (``ip link set can0 type can listen-only
on``), not something the app can enforce, so it is reported as not enforced in hardware."""

from __future__ import annotations

from typing import Any

from app.communication.adapters.base import PythonCanInterface, two_channel_index
from app.communication.interface import DEFAULT_CHANNEL, SECONDARY_CHANNEL


class SocketCanInterface(PythonCanInterface):
    backend = "socketcan"
    product_name = "SocketCAN"
    logical_channels = (DEFAULT_CHANNEL, SECONDARY_CHANNEL)
    hardware_listen_only = False

    def device_channel(self, channel: str) -> Any:
        if self.device is not None and channel == DEFAULT_CHANNEL:
            return self.device
        return f"can{two_channel_index(channel)}"
