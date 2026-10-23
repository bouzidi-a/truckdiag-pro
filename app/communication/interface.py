"""Hardware-interface layer (layer 3 of the data path).

A ``HardwareInterface`` turns the electrical CAN bus into ``CanFrame`` objects for the PC. Real interfaces
(PCAN, Kvaser, Vector, CANable, SocketCAN) are added in stage 07 behind this same class; the simulator is
``app.communication.simulated.SimulatedInterface``.

Stage 01 is **listen-only** (owner decision D9, 2026-10-21): interfaces have no transmit method at all.
Anything that would send a frame must go through ``app.communication.transmit_guard.TransmitGuard``, which
currently refuses every frame.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum

from app.communication.frame import CanFrame

SUPPORTED_BITRATES = (125_000, 250_000, 500_000, 1_000_000)
DEFAULT_BITRATE = 250_000  # typical primary J1939 bus
DEFAULT_CHANNEL = "CAN1"


class BusState(StrEnum):
    UNKNOWN = "unknown"
    ACTIVE = "active"
    WARNING = "warning"  # error counters above 96
    PASSIVE = "passive"  # error-passive: counters above 127
    BUS_OFF = "bus_off"


@dataclass(frozen=True)
class ErrorCounters:
    tx: int
    rx: int


@dataclass(frozen=True)
class InterfaceCapabilities:
    bitrates: tuple[int, ...] = SUPPORTED_BITRATES
    channels: tuple[str, ...] = (DEFAULT_CHANNEL,)
    supports_listen_only: bool = False
    supports_11bit: bool = True
    supports_29bit: bool = True
    reports_error_counters: bool = False
    # Filled in by stage 03 / 07 (termination, voltage measurement, electrical-fault reporting).
    extra: dict[str, bool] = field(default_factory=dict)


class InterfaceError(RuntimeError):
    """The interface could not be opened or used."""


class InterfaceLostError(InterfaceError):
    """The interface disappeared while connected (cable unplugged, driver error, ignition off …)."""


class HardwareInterface(ABC):
    """One diagnostic interface (adapter). Not thread-safe: one reader thread at a time."""

    #: Simulation interfaces can never reach a real vehicle; the UI shows SIMULATION for them.
    is_simulation: bool = False

    def __init__(self) -> None:
        self.bitrate: int | None = None
        self.channel: str | None = None

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable interface name (not translated: product names)."""

    @property
    @abstractmethod
    def capabilities(self) -> InterfaceCapabilities: ...

    @property
    @abstractmethod
    def is_connected(self) -> bool: ...

    def connect(self, bitrate: int = DEFAULT_BITRATE, channel: str = DEFAULT_CHANNEL) -> None:
        if bitrate not in self.capabilities.bitrates:
            raise InterfaceError(f"Bitrate {bitrate} not supported by {self.name}")
        if channel not in self.capabilities.channels:
            raise InterfaceError(f"Channel {channel} not available on {self.name}")
        if self.is_connected:
            raise InterfaceError(f"{self.name} is already connected")
        self._open(bitrate, channel)
        self.bitrate, self.channel = bitrate, channel

    def disconnect(self) -> None:
        if self.is_connected:
            self._close()

    @abstractmethod
    def _open(self, bitrate: int, channel: str) -> None:
        """Open the device in listen-only mode where the hardware supports it."""

    @abstractmethod
    def _close(self) -> None: ...

    @abstractmethod
    def receive(self, timeout: float) -> CanFrame | None:
        """Next received frame, or None after ``timeout`` seconds. Raises InterfaceLostError on link loss."""

    @abstractmethod
    def bus_state(self) -> BusState: ...

    def error_counters(self) -> ErrorCounters | None:
        return None
