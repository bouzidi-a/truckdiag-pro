"""CANable and other serial-line (slcan) adapters, e.g. on COM5 (best-effort).

The app asks for listen-only (``L`` command), but whether the firmware honours it cannot be checked, so this
adapter is reported as **not** enforcing listen-only in hardware: the UI warns, bitrate auto-detect is disabled,
and the transmit guard (which refuses everything) is the protection.
"""

from __future__ import annotations

from typing import Any

from app.communication.adapters.base import PythonCanInterface

CANABLE_USB_IDS = ((0x16D0, 0x117E),)  # CANable slcan firmware (USB VID:PID) — used to suggest the right COM port


class SlcanInterface(PythonCanInterface):
    backend = "slcan"
    product_name = "CANable (slcan)"
    hardware_listen_only = False

    def listen_only_kwargs(self) -> dict[str, Any]:
        return {"listen_only": True}  # requested; not verifiable → capability stays False
