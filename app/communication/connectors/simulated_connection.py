"""Simulated 9-pin Deutsch connection: the physical side of a simulated truck (stage 03).

``SimulatedConnectionState`` describes what a real connection could look like — the truck's bitrate, ignition,
how the adapter cable is wired, battery voltage, bus faults, whether a second CAN bus exists — and turns it into a
``SimulatedVehicleConfig`` for the simulated vehicle, so wrong set-ups behave like on a real bus: a bitrate
mismatch or crossed CAN lines give error frames and no valid frame, an open circuit or ignition off gives silence.
Stage 05 puts these conditions into scenario files. Everything here stays on the private simulator bus.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from enum import StrEnum

from app.communication.connectors.validation import CableReport
from app.communication.interface import DEFAULT_CHANNEL, SECONDARY_CHANNEL, BusState, ErrorCounters
from app.simulation.vehicle import PeriodicFrame, SimulatedVehicleConfig

# A small fictional second network for "CAN2 present" (no real OEM topology is implied).
CAN2_FRAMES = (PeriodicFrame(0x18FF0021, 0.100), PeriodicFrame(0x18FF0121, 0.500))
DEFAULT_BATTERY_VOLTAGE = 25.4


class Wiring(StrEnum):
    CORRECT = "correct"
    SWAPPED = "swapped"  # CAN High and CAN Low crossed in the cable
    OPEN = "open"  # a CAN line is not connected


class BusFault(StrEnum):
    NONE = "none"
    ERROR_FRAMES = "error_frames"  # frames still arrive, with error frames in between
    BUS_OFF = "bus_off"  # errors, then the interface goes bus-off


def wiring_from_report(report: CableReport) -> Wiring:
    """How a cable with this validation report would behave electrically on the simulated truck."""
    if report.can_swapped:
        return Wiring.SWAPPED
    if report.valid:
        return Wiring.CORRECT
    return Wiring.OPEN


@dataclass(frozen=True)
class SimulatedConnectionState:
    vehicle_bitrate: int = 250_000
    ignition_on: bool = True
    wiring: Wiring = Wiring.CORRECT
    battery_voltage: float = DEFAULT_BATTERY_VOLTAGE
    voltage_noise_v: float = 0.05  # +/- random variation of each reading; above ~0.5 V the value is "unstable"
    bus_fault: BusFault = BusFault.NONE
    error_frames_fps: int = 20
    bus_off_after_s: float = 1.0
    can2_present: bool = False
    electrical_fault: bool = False
    seed: int = 1

    def with_changes(self, **changes: object) -> SimulatedConnectionState:
        return replace(self, **changes)

    def vehicle_config(self, base: SimulatedVehicleConfig, channel: str) -> SimulatedVehicleConfig:
        """Vehicle-side behaviour seen by an interface listening on ``channel``."""
        config = replace(base, bitrate=self.vehicle_bitrate, ignition_on=self.ignition_on)
        if channel == SECONDARY_CHANNEL:
            # CAN2: a separate fictional bus without diagnostic ECUs, or nothing at all.
            config = replace(config, frames=CAN2_FRAMES, ecus=(), extra_load_fps=0, ignition_on=self.ignition_on and self.can2_present)
        elif channel != DEFAULT_CHANNEL:
            config = replace(config, ignition_on=False)  # unknown channel: nothing connected
        if self.wiring is Wiring.OPEN:
            config = replace(config, ignition_on=False)
        if self.wiring is Wiring.SWAPPED:
            config = replace(config, lines_swapped=True)
        if self.bus_fault is not BusFault.NONE:
            config = replace(config, background_error_fps=self.error_frames_fps)
        return config


class VoltageSource:
    """Deterministic noisy battery-voltage readings for the simulated interface."""

    def __init__(self, state: SimulatedConnectionState) -> None:
        self._state = state
        self._random = random.Random(state.seed)

    def read(self) -> float:
        noise = self._random.uniform(-self._state.voltage_noise_v, self._state.voltage_noise_v)
        return round(self._state.battery_voltage + noise, 2)


def bus_state_after(
    state: SimulatedConnectionState, seconds_connected: float, config: SimulatedVehicleConfig, interface_bitrate: int
) -> tuple[BusState, ErrorCounters]:
    """Interface bus state ``seconds_connected`` after opening, for the simulated faults."""
    if not config.ignition_on:
        return BusState.ACTIVE, ErrorCounters(0, 0)  # idle bus: no traffic, no errors
    if state.bus_fault is BusFault.BUS_OFF:
        if seconds_connected >= state.bus_off_after_s:
            return BusState.BUS_OFF, ErrorCounters(256, 128)
        return BusState.PASSIVE, ErrorCounters(128, 128)
    garbled = config.lines_swapped or config.bitrate != interface_bitrate
    if state.bus_fault is BusFault.ERROR_FRAMES or garbled:
        return BusState.WARNING, ErrorCounters(0, 100)
    return BusState.ACTIVE, ErrorCounters(0, 0)
