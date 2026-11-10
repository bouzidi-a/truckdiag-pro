"""Real CAN adapters (stage 07) on top of python-can, behind the stage-01 ``HardwareInterface``.

Listen-only (owner decision D9, confirmed 2026-11-03): every adapter is opened in its **hardware listen-only
mode** when the driver offers one (``hardware_listen_only`` capability), and there is no transmit method at all —
the transmit guard is the only way to send, and it refuses everything. Adapters that cannot enforce listen-only
in hardware are reported as such (``supports_listen_only = False``) so the UI can warn and bitrate auto-detect is
disabled for them. Capabilities a device lacks (termination, voltage, electrical faults) are "not supported",
never faked.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import can

from app.communication.frame import CanFrame
from app.communication.interface import (
    DEFAULT_CHANNEL,
    SECONDARY_CHANNEL,
    BusState,
    ErrorCounters,
    HardwareInterface,
    InterfaceCapabilities,
    InterfaceError,
    InterfaceLostError,
)

log = logging.getLogger(__name__)


def open_bus(**kwargs: Any) -> can.BusABC:
    """The one place real adapter buses are opened (tests replace it with a fake bus)."""
    return can.Bus(**kwargs)


class PythonCanInterface(HardwareInterface):
    """A python-can bus opened read-only. Subclasses set the backend, capabilities and listen-only options."""

    backend: str = ""
    product_name: str = ""
    #: Logical channels offered (CAN1 / CAN2 map to the device's first / second CAN channel).
    logical_channels: tuple[str, ...] = (DEFAULT_CHANNEL,)
    hardware_listen_only: bool = False

    def __init__(self, device: str | None = None) -> None:
        super().__init__()
        self.device = device  # backend channel name, e.g. "PCAN_USBBUS1", "0", "COM5", "can0"
        self._bus: can.BusABC | None = None
        self._last_rx = 0.0

    @property
    def name(self) -> str:
        return f"{self.product_name} ({self.device})" if self.device else self.product_name

    @property
    def capabilities(self) -> InterfaceCapabilities:
        return InterfaceCapabilities(
            channels=self.logical_channels,
            supports_listen_only=self.hardware_listen_only,
            reports_error_counters=False,
        )

    @property
    def is_connected(self) -> bool:
        return self._bus is not None

    # --- backend specifics (subclasses) ---

    def device_channel(self, channel: str) -> Any:
        """python-can ``channel`` argument for a logical channel."""
        if self.device is None:
            raise InterfaceError(f"No {self.product_name} device selected")
        return self.device

    def listen_only_kwargs(self) -> dict[str, Any]:
        """Extra ``can.Bus`` arguments that put the device in listen-only mode."""
        return {}

    def read_status(self) -> BusState:
        return BusState.ACTIVE

    # --- HardwareInterface ---

    def _open(self, bitrate: int, channel: str) -> None:
        kwargs = {"interface": self.backend, "channel": self.device_channel(channel), "bitrate": bitrate,
                  "receive_own_messages": False, **self.listen_only_kwargs()}
        try:
            self._bus = open_bus(**kwargs)
        except (can.CanError, OSError, ImportError, ValueError) as exc:
            raise InterfaceError(f"{self.product_name}: {exc}") from exc
        log.info("Opened %s on %s at %d bit/s (hardware listen-only: %s)", self.backend, kwargs["channel"], bitrate,
                 self.hardware_listen_only)

    def _close(self) -> None:
        bus, self._bus = self._bus, None
        if bus is not None:
            try:
                bus.shutdown()
            except (can.CanError, OSError) as exc:  # the device may already be gone
                log.warning("Closing %s: %s", self.backend, exc)

    def receive(self, timeout: float) -> CanFrame | None:
        bus = self._bus
        if bus is None:
            raise InterfaceLostError(f"{self.product_name} is not connected")
        try:
            message = bus.recv(timeout)
        except (can.CanError, OSError) as exc:  # cable unplugged, driver error …
            raise InterfaceLostError(f"{self.product_name}: {exc}") from exc
        if message is None:
            return None
        self._last_rx = time.monotonic()
        channel = self.channel or DEFAULT_CHANNEL
        if message.is_error_frame:
            return CanFrame(0, False, timestamp=self._last_rx, wall_time=message.timestamp, channel=channel,
                            is_error_frame=True)
        return CanFrame(message.arbitration_id, message.is_extended_id, bytes(message.data)[:8],
                        timestamp=self._last_rx, wall_time=message.timestamp, channel=channel)

    def bus_state(self) -> BusState:
        if self._bus is None:
            return BusState.UNKNOWN
        try:
            return self.read_status()
        except (can.CanError, OSError):
            return BusState.UNKNOWN

    def error_counters(self) -> ErrorCounters | None:
        return None


def two_channel_index(channel: str) -> int:
    """CAN1 → 0, CAN2 → 1 (multi-channel interfaces such as Kvaser and Vector)."""
    if channel == DEFAULT_CHANNEL:
        return 0
    if channel == SECONDARY_CHANNEL:
        return 1
    raise InterfaceError(f"Channel {channel} is not available")
