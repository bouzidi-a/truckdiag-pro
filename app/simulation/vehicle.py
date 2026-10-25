"""Minimal simulated truck network: a few periodic 29-bit frames on a private python-can virtual bus.

This is the *vehicle side* of the simulation, so it is the one place allowed to put frames on a bus. It always
creates its own ``virtual`` bus (in-process memory, no hardware) and therefore can never reach a real truck.
Simulated J1939 ECUs arrive in stage 02, scenarios and fault injection in stage 05.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

import can

log = logging.getLogger(__name__)

SIMULATION_BUS_INTERFACE = "virtual"
SIMULATION_CHANNEL_PREFIX = "truckdiag-sim-"


@dataclass(frozen=True)
class PeriodicFrame:
    arbitration_id: int
    period_s: float
    length: int = 8


# Identifiers shaped like J1939 broadcasts (priority/PGN/source address 0x00); payload is a rolling counter.
DEFAULT_FRAMES = (
    PeriodicFrame(0x0CF00400, 0.010),
    PeriodicFrame(0x18FEF100, 0.100),
    PeriodicFrame(0x18FEEE00, 1.000),
    PeriodicFrame(0x18FEF717, 1.000),
)


@dataclass
class SimulatedVehicleConfig:
    bitrate: int = 250_000
    frames: tuple[PeriodicFrame, ...] = DEFAULT_FRAMES
    extra_load_fps: int = 0  # additional frames per second, for load tests
    tick_s: float = 0.005
    error_frames_on_bitrate_mismatch_fps: int = 10
    ignition_on: bool = True
    extra: dict[str, object] = field(default_factory=dict)


class SimulatedVehicle:
    def __init__(self, channel: str, config: SimulatedVehicleConfig, interface_bitrate: int) -> None:
        if not channel.startswith(SIMULATION_CHANNEL_PREFIX):
            raise ValueError("The simulated vehicle only runs on a private simulation channel")
        self.config = config
        self.interface_bitrate = interface_bitrate
        self._bus = can.Bus(interface=SIMULATION_BUS_INTERFACE, channel=channel, receive_own_messages=False)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="sim-vehicle", daemon=True)
        self._counter = 0
        self._pending_error_frames = 0
        self._lock = threading.Lock()
        self.frames_sent = 0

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

    def _send(self, message: can.Message) -> None:
        try:
            self._bus.send(message)
            self.frames_sent += 1
        except can.CanError as exc:  # pragma: no cover - virtual bus does not fail
            log.debug("Simulated send failed: %s", exc)

    def _payload(self, length: int) -> bytes:
        self._counter = (self._counter + 1) % 256
        return bytes((self._counter + i) % 256 for i in range(length))

    def _run(self) -> None:
        start = time.monotonic()
        next_due = [start for _ in self.config.frames]
        extra_sent = 0
        error_sent = 0
        while not self._stop.is_set():
            now = time.monotonic()
            with self._lock:
                pending_errors, self._pending_error_frames = self._pending_error_frames, 0
            for _ in range(pending_errors):
                self._send(can.Message(is_error_frame=True))

            if self.config.ignition_on and not self.bitrate_matches:
                # Wrong bitrate on a real bus: the interface sees only errors, never valid frames.
                due = int((now - start) * self.config.error_frames_on_bitrate_mismatch_fps)
                while error_sent < due:
                    self._send(can.Message(is_error_frame=True))
                    error_sent += 1
            elif self.config.ignition_on:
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
                due = int((now - start) * self.config.extra_load_fps)
                while extra_sent < due:
                    self._send(
                        can.Message(
                            arbitration_id=0x18FF0000 | (extra_sent % 0x100),
                            is_extended_id=True,
                            data=self._payload(8),
                        )
                    )
                    extra_sent += 1
            self._stop.wait(self.config.tick_s)
