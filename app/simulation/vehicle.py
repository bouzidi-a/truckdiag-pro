"""Minimal simulated truck network: a few periodic 29-bit frames on a private python-can virtual bus.

This is the *vehicle side* of the simulation, so it is the one place allowed to put frames on a bus. It always
creates its own ``virtual`` bus (in-process memory, no hardware) and therefore can never reach a real truck.
Stage 05: with a ``ScenarioRunner`` the vehicle's ECUs, signals and faults come from a training scenario instead
of the fixed set below (the connection conditions — bitrate, ignition, wiring — still apply first).
Stage 02 adds simulated J1939 ECUs (engine 0x00, transmission 0x03, brakes/EBS 0x0B, see ``app/simulation/ecus``):
they claim their addresses at start, broadcast DM1 and answer requests. Scenarios and fault injection: stage 05.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import can

from app.communication.frame import CanFrame
from app.protocols.j1939.message import J1939Message
from app.simulation.ecus import SimulatedEcu, SimulatedEcuConfig, default_ecu_configs

if TYPE_CHECKING:
    from app.simulation.runner import ScenarioRunner

log = logging.getLogger(__name__)

SIMULATION_BUS_INTERFACE = "virtual"
SIMULATION_CHANNEL_PREFIX = "truckdiag-sim-"


@dataclass(frozen=True)
class PeriodicFrame:
    arbitration_id: int
    period_s: float
    length: int = 8


# Identifiers shaped like J1939 broadcasts from the engine (source address 0x00); payload is a rolling counter
# (live-data decoding comes in stage 06).
DEFAULT_FRAMES = (
    PeriodicFrame(0x0CF00400, 0.010),
    PeriodicFrame(0x18FEF100, 0.100),
    PeriodicFrame(0x18FEEE00, 1.000),
    PeriodicFrame(0x18FEF700, 1.000),
)


@dataclass
class SimulatedVehicleConfig:
    bitrate: int = 250_000
    frames: tuple[PeriodicFrame, ...] = DEFAULT_FRAMES
    extra_load_fps: int = 0  # additional frames per second, for load tests
    tick_s: float = 0.005
    error_frames_on_bitrate_mismatch_fps: int = 10
    ignition_on: bool = True
    lines_swapped: bool = False  # CAN High/Low crossed in the cable: only errors, like a wrong bitrate (stage 03)
    background_error_fps: int = 0  # error frames between valid frames (simulated bus fault, stage 03)
    ecus: tuple[SimulatedEcuConfig, ...] = field(default_factory=default_ecu_configs)
    extra: dict[str, object] = field(default_factory=dict)


class SimulatedVehicle:
    def __init__(
        self, channel: str, config: SimulatedVehicleConfig, interface_bitrate: int, runner: ScenarioRunner | None = None
    ) -> None:
        if not channel.startswith(SIMULATION_CHANNEL_PREFIX):
            raise ValueError("The simulated vehicle only runs on a private simulation channel")
        self.channel = channel
        self.config = config
        self.interface_bitrate = interface_bitrate
        self._bus = can.Bus(interface=SIMULATION_BUS_INTERFACE, channel=channel, receive_own_messages=False)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="sim-vehicle", daemon=True)
        self._counter = 0
        self._pending_error_frames = 0
        self._lock = threading.Lock()
        self.frames_sent = 0
        self.runner = runner
        if runner is not None:
            runner.resync()
            self.ecus = runner.engine.ecus
        else:
            self.ecus = [SimulatedEcu(config, self._send_frame) for config in config.ecus]
        self.requests_received = 0

    @property
    def bitrate_matches(self) -> bool:
        return self.config.bitrate == self.interface_bitrate

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2)
        self._bus.shutdown()

    def inject_error_frames(self, count: int) -> None:
        with self._lock:
            self._pending_error_frames += count

    def set_ignition(self, on: bool) -> None:
        self.config.ignition_on = on

    def clear_dm2(self, source_address: int) -> tuple[tuple[object, ...], tuple[object, ...]]:
        """Simulator-only training action for one selected ECU; never touches a real CAN bus."""
        for ecu in self.ecus:
            if ecu.source_address == source_address:
                return ecu.clear_dm2(time.monotonic())
        raise KeyError(source_address)

    def _send(self, message: can.Message) -> None:
        try:
            self._bus.send(message)
            self.frames_sent += 1
        except can.CanError as exc:  # pragma: no cover - virtual bus does not fail
            log.debug("Simulated send failed: %s", exc)

    def _send_frame(self, arbitration_id: int, data: bytes) -> None:
        self._send(can.Message(arbitration_id=arbitration_id, is_extended_id=True, data=data))

    def _receive_requests(self, now: float) -> None:
        """Frames put on the private bus by someone else (only tests do this: the application never sends)."""
        while (message := self._bus.recv(0)) is not None:
            if message.is_error_frame or not message.is_extended_id:
                continue
            frame = CanFrame(message.arbitration_id, True, bytes(message.data), timestamp=now)
            j1939 = J1939Message.from_frame(frame)
            self.requests_received += 1
            for ecu in self.ecus:
                ecu.handle(j1939, now)

    def _payload(self, length: int) -> bytes:
        self._counter = (self._counter + 1) % 256
        return bytes((self._counter + i) % 256 for i in range(length))

    def _run(self) -> None:
        start = time.monotonic()
        next_due = [start for _ in self.config.frames]
        extra_sent = 0
        error_sent = 0
        ecus_started = False
        while not self._stop.is_set():
            now = time.monotonic()
            with self._lock:
                pending_errors, self._pending_error_frames = self._pending_error_frames, 0
            for _ in range(pending_errors):
                self._send(can.Message(is_error_frame=True))

            if self.config.ignition_on and (not self.bitrate_matches or self.config.lines_swapped):
                # Wrong bitrate or crossed CAN lines on a real bus: the interface sees only errors, never valid frames.
                due = int((now - start) * self.config.error_frames_on_bitrate_mismatch_fps)
                while error_sent < due:
                    self._send(can.Message(is_error_frame=True))
                    error_sent += 1
            elif self.config.ignition_on and self.runner is not None:
                self._receive_requests(self.runner.sim_time)
                for frame in self.runner.frames_due():
                    if frame.arbitration_id is None:
                        self._send(can.Message(is_error_frame=True))
                    else:
                        self._send_frame(frame.arbitration_id, frame.data)
            elif self.config.ignition_on:
                if not ecus_started:
                    for ecu in self.ecus:
                        ecu.start(now)
                    ecus_started = True
                self._receive_requests(now)
                for ecu in self.ecus:
                    ecu.tick(now)
                for index, spec in enumerate(self.config.frames):
                    while next_due[index] <= now:
                        self._send(
                            can.Message(
                                arbitration_id=spec.arbitration_id,
                                is_extended_id=True,
                                data=self._payload(spec.length),
                            )
                        )
                        next_due[index] += spec.period_s
                due = int((now - start) * self.config.background_error_fps)
                while error_sent < due:
                    self._send(can.Message(is_error_frame=True))
                    error_sent += 1
                due = int((now - start) * self.config.extra_load_fps)
                while extra_sent < due:
                    self._send(
                        can.Message(
                            arbitration_id=0x18FF0000 | ((extra_sent % 0x100) << 8),  # proprietary-B PGNs from SA 0x00
                            is_extended_id=True,
                            data=self._payload(8),
                        )
                    )
                    extra_sent += 1
            self._stop.wait(self.config.tick_s)
