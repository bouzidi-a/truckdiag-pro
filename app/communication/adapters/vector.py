"""Vector through the XL Driver Library (best-effort). Hardware listen-only: yes (``listen_only=True``).
Two logical channels: CAN1 = channel 0, CAN2 = channel 1 of the application configuration."""

from __future__ import annotations

from typing import Any

from app.communication.adapters.base import PythonCanInterface, two_channel_index
from app.communication.interface import DEFAULT_CHANNEL, SECONDARY_CHANNEL

APP_NAME = "TruckDiagPro"


class VectorInterface(PythonCanInterface):
    backend = "vector"
    product_name = "Vector"
    logical_channels = (DEFAULT_CHANNEL, SECONDARY_CHANNEL)
    hardware_listen_only = True

    def device_channel(self, channel: str) -> Any:
        base = int(self.device) if self.device is not None else 0
        return base + two_channel_index(channel)

    def listen_only_kwargs(self) -> dict[str, Any]:
        return {"listen_only": True, "app_name": APP_NAME}
