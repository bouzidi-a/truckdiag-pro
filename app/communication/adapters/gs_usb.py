"""CANable / candleLight with gs_usb firmware (best-effort; Windows needs the WinUSB driver via Zadig and
libusb, plus the ``gs_usb`` Python package — see docs/hardware-setup.md).

python-can's gs_usb backend offers no listen-only option, so this adapter is reported as **not** enforcing
listen-only in hardware; the transmit guard is the protection.
"""

from __future__ import annotations

from typing import Any

from app.communication.adapters.base import PythonCanInterface


class GsUsbInterface(PythonCanInterface):
    backend = "gs_usb"
    product_name = "candleLight (gs_usb)"
    hardware_listen_only = False

    def device_channel(self, channel: str) -> Any:
        return int(self.device) if self.device is not None else 0

    def listen_only_kwargs(self) -> dict[str, Any]:
        return {"index": int(self.device) if self.device is not None else 0}
