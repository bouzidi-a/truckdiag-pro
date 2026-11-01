"""Simulation interface: behaves like a listen-only CAN adapter connected to the simulated vehicle.

Each connection gets its own private in-process channel, so a simulation can never be bridged to a real
interface or a real truck.

Stage 03: the interface has two channels (CAN1, CAN2), switchable termination, battery-voltage measurement and
electrical-fault reporting, all driven by a ``SimulatedConnectionState`` (truck bitrate, ignition, cable wiring,
voltage, bus faults, CAN2 present).
"""

from __future__ import annotations

import threading
import time
import uuid
from typing import TYPE_CHECKING

import can

from app.communication.connectors.simulated_connection import SimulatedConnectionState, VoltageSource, bus_state_after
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
if TYPE_CHECKING:
    from app.simulation.runner import ScenarioRunner
from app.simulation.vehicle import (
    SIMULATION_BUS_INTERFACE,
    SIMULATION_CHANNEL_PREFIX,
    SimulatedVehicle,
    SimulatedVehicleConfig,
)


class SimulatedInterface(HardwareInterface):
    is_simulation = True

    def __init__(
        self,
        vehicle_config: SimulatedVehicleConfig | None = None,
        connection: SimulatedConnectionState | None = None,
    ) -> None:
        super().__init__()
        self.vehicle_config = vehicle_config or SimulatedVehicleConfig()
        self.connection = connection or SimulatedConnectionState(
            vehicle_bitrate=self.vehicle_config.bitrate, ignition_on=self.vehicle_config.ignition_on
        )
        self._voltage = VoltageSource(self.connection)
        self.scenario: ScenarioRunner | None = None  # stage 05 training scenario (CAN1 only)
        self._opened_at = 0.0
        self._state_override: BusState | None = None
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
        return InterfaceCapabilities(
            channels=(DEFAULT_CHANNEL, SECONDARY_CHANNEL),
            supports_listen_only=True,
            reports_error_counters=True,
            supports_termination=True,
            can_measure_voltage=True,
            reports_electrical_fault=True,
            accepts_24v_supply=False,
        )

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
            config = self.connection.vehicle_config(self.vehicle_config, channel)
            runner = self.scenario if channel == DEFAULT_CHANNEL else None
            self.vehicle = SimulatedVehicle(private_channel, config, bitrate, runner)
            self._lost = False
            self._opened_at = time.monotonic()
            self._state_override = None
        self.vehicle.start()

    def _close(self) -> None:
        with self._lock:
            vehicle, bus = self.vehicle, self._bus
            self.vehicle, self._bus = None, None
            self._state = BusState.UNKNOWN
            self._state_override = None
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
        if self.bus_state() is BusState.BUS_OFF:
            time.sleep(min(timeout, 0.05))  # bus-off: the controller receives nothing
            return None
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
        if self.scenario is not None and self.vehicle is not None and self.scenario.bus_off:
            self._counters = ErrorCounters(256, 128)
            return BusState.BUS_OFF
        if self._state_override is not None or self.vehicle is None:
            return self._state_override or self._state
        state, self._counters = bus_state_after(
            self.connection, time.monotonic() - self._opened_at, self.vehicle.config, self.vehicle.interface_bitrate
        )
        return state

    def error_counters(self) -> ErrorCounters | None:
        return self._counters

    def read_voltage(self) -> float | None:
        if self.scenario is not None:
            value = self.scenario.battery_voltage()
            return None if value is None else round(value, 2)
        return self._voltage.read()

    def electrical_fault(self) -> bool:
        return self.connection.electrical_fault

    # --- simulation controls (tests, and the simulator panel in stage 05) ---

    def set_connection_state(self, connection: SimulatedConnectionState) -> None:
        """Change the simulated truck connection; bitrate, wiring and channel changes apply at the next connect."""
        self.connection = connection
        self._voltage = VoltageSource(connection)

    def set_scenario(self, runner: ScenarioRunner | None) -> None:
        """Attach a training scenario; it takes effect at the next connect (private simulator bus only)."""
        self.scenario = runner

    def set_bus_state(self, state: BusState, counters: ErrorCounters | None = None) -> None:
        self._state = state
        self._state_override = state
        if counters is not None:
            self._counters = counters

    def simulate_link_loss(self, failed_reconnects: int = 0) -> None:
        """Next receive() raises InterfaceLostError; the next ``failed_reconnects`` connects fail."""
        self._failing_connects = failed_reconnects
        self._lost = True
