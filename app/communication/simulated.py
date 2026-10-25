"""Simulation interface: behaves like a listen-only CAN adapter connected to the simulated vehicle.

Each connection gets its own private in-process channel, so a simulation can never be bridged to a real
interface or a real truck.
"""

from __future__ import annotations

import threading
import time
import uuid

import can

from app.communication.frame import CanFrame
from app.communication.interface import (
    BusState,
    ErrorCounters,
    HardwareInterface,
    InterfaceCapabilities,
    InterfaceError,
    InterfaceLostError,
)
from app.simulation.vehicle import (
    SIMULATION_BUS_INTERFACE,
    SIMULATION_CHANNEL_PREFIX,
    SimulatedVehicle,
    SimulatedVehicleConfig,
)


class SimulatedInterface(HardwareInterface):
    is_simulation = True

    def __init__(self, vehicle_config: SimulatedVehicleConfig | None = None) -> None:
        super().__init__()
        self.vehicle_config = vehicle_config or SimulatedVehicleConfig()
        self.vehicle: SimulatedVehicle | None = None
        self._bus: can.BusABC | None = None
        self._lock = threading.Lock()
        self._state = BusState.UNKNOWN
        self._counters = ErrorCounters(0, 0)
        self._lost = False
        self._failing_connects = 0

    @property
    def name(self) -> str:
        return "TruckDiag simulator"

    @property
    def capabilities(self) -> InterfaceCapabilities:
        return InterfaceCapabilities(supports_listen_only=True, reports_error_counters=True)

    @property
    def is_connected(self) -> bool:
        return self._bus is not None

    def _open(self, bitrate: int, channel: str) -> None:
        with self._lock:
            if self._failing_connects > 0:
                self._failing_connects -= 1
                raise InterfaceError("Simulated interface not reachable")
            private_channel = f"{SIMULATION_CHANNEL_PREFIX}{uuid.uuid4().hex}"
            self._bus = can.Bus(interface=SIMULATION_BUS_INTERFACE, channel=private_channel, receive_own_messages=False)
            self.vehicle = SimulatedVehicle(private_channel, self.vehicle_config, bitrate)
            self._lost = False
            self._state = BusState.ACTIVE if self.vehicle.bitrate_matches else BusState.WARNING
        self.vehicle.start()

    def _close(self) -> None:
        with self._lock:
            vehicle, bus = self.vehicle, self._bus
            self.vehicle, self._bus = None, None
            self._state = BusState.UNKNOWN
        if vehicle is not None:
            vehicle.stop()
        if bus is not None:
            bus.shutdown()

    def receive(self, timeout: float) -> CanFrame | None:
        if self._lost:
            raise InterfaceLostError("Simulated link lost")
        bus = self._bus
        if bus is None:
            raise InterfaceLostError("Simulated interface is not connected")
        message = bus.recv(timeout)
        if message is None:
            return None
        if message.is_error_frame:
            return CanFrame(
                arbitration_id=0,
                is_extended=False,
                timestamp=time.monotonic(),
                wall_time=message.timestamp,
                channel=self.channel or "CAN1",
                is_error_frame=True,
            )
        return CanFrame(
            arbitration_id=message.arbitration_id,
            is_extended=message.is_extended_id,
            data=bytes(message.data),
            timestamp=time.monotonic(),
            wall_time=message.timestamp,
            channel=self.channel or "CAN1",
        )

    def bus_state(self) -> BusState:
        return self._state

    def error_counters(self) -> ErrorCounters | None:
        return self._counters

    # --- simulation controls (tests, and the simulator panel in stage 05) ---

    def set_bus_state(self, state: BusState, counters: ErrorCounters | None = None) -> None:
        self._state = state
        if counters is not None:
            self._counters = counters

    def simulate_link_loss(self, failed_reconnects: int = 0) -> None:
        """Next receive() raises InterfaceLostError; the next ``failed_reconnects`` connects fail."""
        self._failing_connects = failed_reconnects
        self._lost = True
