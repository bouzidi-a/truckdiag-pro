"""Hardware-interface layer (layer 3 of the data path).

A ``HardwareInterface`` turns the electrical CAN bus into ``CanFrame`` objects for the PC. Real interfaces
(PCAN, Kvaser, Vector, CANable, SocketCAN) are added in stage 07 behind this same class; the simulator is
``app.communication.simulated.SimulatedInterface``.

Stage 01 is **listen-only** (owner decision D9, 2026-10-21): interfaces have no transmit method at all.
Anything that would send a frame must go through ``app.communication.transmit_guard.TransmitGuard``, which
currently refuses every frame.

Stage 03 adds the capabilities a connection needs to be checked safely: CAN channels (CAN1 / CAN2 / custom names),
the interface's own 120 Ω termination (default **off**: the truck's bus is already terminated), battery-voltage
measurement between connector pins A and B, and electrical-fault reporting. Real interfaces implement them in
stage 07; the simulator implements all of them.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum

from app.communication.frame import CanFrame

SUPPORTED_BITRATES = (125_000, 250_000, 500_000, 1_000_000)
DEFAULT_BITRATE = 250_000  # typical primary J1939 bus
DEFAULT_CHANNEL = "CAN1"
SECONDARY_CHANNEL = "CAN2"  # OEM-defined (9-pin Deutsch pins H/J): verify with OEM wiring diagram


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
    #: The interface can switch its own 120 Ω CAN termination on and off.
    supports_termination: bool = False
    #: The interface measures the vehicle battery voltage between connector pins A and B.
    can_measure_voltage: bool = False
    #: The interface reports electrical faults (short circuit, over-voltage on its inputs …).
    reports_electrical_fault: bool = False
    #: The interface documentation permits a 24 V supply on its power-input pin (owner decision D20).
    accepts_24v_supply: bool = False


class InterfaceError(RuntimeError):
    """The interface could not be opened or used."""


class CapabilityNotSupportedError(InterfaceError):
    """The interface does not have the requested capability."""


class InterfaceLostError(InterfaceError):
    """The interface disappeared while connected (cable unplugged, driver error, ignition off …)."""


class HardwareInterface(ABC):
    """One diagnostic interface (adapter). Not thread-safe: one reader thread at a time."""

    #: Simulation interfaces can never reach a real vehicle; the UI shows SIMULATION for them.
    is_simulation: bool = False

    def __init__(self) -> None:
        self.bitrate: int | None = None
        self.channel: str | None = None
        # The truck's bus is already terminated: the interface's own 120 Ω resistor stays off by default.
        self.termination = False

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

    # --- stage 03 capabilities (optional; check ``capabilities`` first) ---

    def set_termination(self, enabled: bool) -> None:
        """Switch the interface's own 120 Ω termination. Off unless the user knows it is needed."""
        if enabled and not self.capabilities.supports_termination:
            raise CapabilityNotSupportedError(f"{self.name} cannot switch CAN termination")
        self.termination = enabled
        self._apply_termination(enabled)

    def _apply_termination(self, enabled: bool) -> None:  # noqa: B027 (optional hook)
        """Hardware-specific part of ``set_termination`` (stage 07)."""

    def read_voltage(self) -> float | None:
        """Battery voltage between connector pins A and B in volts, or None if not measured."""
        return None

    def electrical_fault(self) -> bool:
        """True while the interface reports an electrical fault (then: disconnect guidance)."""
        return False
