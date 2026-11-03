"""Scenario engine and runner for the training simulator.

``ScenarioEngine`` is a pure, time-stepped model: ``step(t)`` returns the frames the simulated truck puts on its
bus up to simulation time ``t``. Given the same scenario, seed and sequence of ``t`` it always returns the same
frames (deterministic replay for tests and reproducible training).

``ScenarioRunner`` adds play / pause / speed on top of a wall clock and is what the simulated vehicle calls on
its private bus thread. It is only ever attached to ``SimulatedVehicle`` (a private in-process channel), so a
scenario can never reach a real truck; ``app.services.training`` refuses to start one while a real adapter is
connected.
"""

from __future__ import annotations

import itertools
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from pydantic import TypeAdapter

from app.protocols.j1939.constants import INDUSTRY_GROUP_ON_HIGHWAY
from app.protocols.j1939.identifier import build_id
from app.protocols.j1939.name import J1939Name
from app.simulation.ecus.base import SimulatedDtc, SimulatedEcu, SimulatedEcuConfig
from app.simulation.encoding import SpecialValue, encode_pgn
from app.simulation.injection import (
    ELECTRICAL_TYPES,
    AddDtc,
    BusErrors,
    BusOff,
    ClearToPrevious,
    CommunicationFailure,
    IncrementOc,
    Injection,
    Intermittent,
    LowSupplyVoltage,
    OutOfRange,
    StalePgn,
)
from app.simulation.scenario import Scenario
from app.simulation.signals import SignalSet

PRIORITY_BROADCAST = 6
SPEEDS = (0.5, 1.0, 2.0, 5.0, 10.0)
AMBER_LAMP = (0x04, 0xFF)  # DM lamp bytes: amber warning on, no flashing
NO_LAMP = (0x00, 0xFF)
INJECTION_ADAPTER: TypeAdapter = TypeAdapter(Injection)


@dataclass(frozen=True)
class SimFrame:
    arbitration_id: int | None  # None = error frame
    data: bytes = b""


@dataclass
class ActiveInjection:
    id: int
    injection: object
    started_at: float
    was_active: bool = False

    def is_active(self, t: float) -> bool:
        injection = self.injection
        if isinstance(injection, Intermittent):
            phase = (t - self.started_at) % (injection.on_s + injection.off_s)
            return phase < injection.on_s
        return True

    @property
    def condition(self) -> object:
        return self.injection.condition if isinstance(self.injection, Intermittent) else self.injection


@dataclass
class _EcuRuntime:
    key: str
    ecu: SimulatedEcu
    min_voltage_v: float
    broadcasts: list[tuple[int, float, float]] = field(default_factory=list)  # (pgn, period, next due)
    up: bool = False


class ScenarioEngine:
    def __init__(self, scenario: Scenario, seed: int | None = None) -> None:
        self.scenario = scenario
        self.seed = scenario.seed if seed is None else seed
        self.signals = SignalSet(scenario.signals, self.seed)
        self._out: list[SimFrame] = []
        self._timeline = sorted(scenario.timeline, key=lambda e: e.at_s)
        self._ids = itertools.count(1)
        self.injections: dict[int, ActiveInjection] = {}
        self.values: dict[str, float | SpecialValue] = {}
        self.dropped: set[str] = set()
        self.bus_off = False
        self._errors_sent: dict[int, int] = {}
        self.runtimes: list[_EcuRuntime] = []
        for item in scenario.ecus:
            config = SimulatedEcuConfig(
                key=item.key,
                source_address=item.address,
                name=J1939Name(
                    identity_number=item.identity_number,
                    manufacturer_code=0,  # simulator placeholder, not a real manufacturer
                    function=item.function,
                    industry_group=INDUSTRY_GROUP_ON_HIGHWAY,
                ),
                dm1=[SimulatedDtc(d.spn, d.fmi, d.oc, d.cm) for d in item.dm1],
                dm2=[SimulatedDtc(d.spn, d.fmi, d.oc, d.cm) for d in item.dm2],
                dm1_lamps=AMBER_LAMP if item.dm1 else NO_LAMP,
            )
            runtime = _EcuRuntime(item.key, SimulatedEcu(config, self._send), item.min_voltage_v)
            runtime.broadcasts = [(b.pgn, b.period_s, 0.0) for b in item.broadcasts]
            self.runtimes.append(runtime)

    @property
    def ecus(self) -> list[SimulatedEcu]:
        return [r.ecu for r in self.runtimes]

    def _send(self, arbitration_id: int, data: bytes) -> None:
        self._out.append(SimFrame(arbitration_id, data))

    def _runtime(self, key: str) -> _EcuRuntime:
        for runtime in self.runtimes:
            if runtime.key == key:
                return runtime
        raise KeyError(key)

    # --- injections ---

    def inject(self, injection: object, t: float) -> int | None:
        """Apply an event now, or start a condition; returns the condition's id (None for events)."""
        if isinstance(injection, dict):
            injection = INJECTION_ADAPTER.validate_python(injection)
        if isinstance(injection, AddDtc | ClearToPrevious | IncrementOc):
            self._apply_event(injection)
            return None
        entry = ActiveInjection(next(self._ids), injection, t)
        self.injections[entry.id] = entry
        return entry.id

    def remove(self, injection_id: int, t: float) -> None:
        entry = self.injections.pop(injection_id, None)
        if entry is not None and entry.was_active:
            self._on_condition_change(entry.condition, active=False)

    def _apply_event(self, event: object) -> None:
        if isinstance(event, AddDtc):
            self._add_dtc(event.ecu, SimulatedDtc(event.dtc.spn, event.dtc.fmi, event.dtc.oc, event.dtc.cm), event.active)
        elif isinstance(event, ClearToPrevious):
            self._to_previous(event.ecu, event.spn, event.fmi)
        elif isinstance(event, IncrementOc):
            config = self._runtime(event.ecu).ecu.config
            for dtcs in (config.dm1, config.dm2):
                for index, dtc in enumerate(dtcs):
                    if (dtc.spn, dtc.fmi) == (event.spn, event.fmi):
                        dtcs[index] = SimulatedDtc(dtc.spn, dtc.fmi, min(126, dtc.oc + 1), dtc.cm)

    def _add_dtc(self, key: str, dtc: SimulatedDtc, active: bool = True) -> None:
        ecu = self._runtime(key).ecu
        with ecu._lock:
            config = ecu.config
            target = config.dm1 if active else config.dm2
            if active:
                config.dm2[:] = [d for d in config.dm2 if (d.spn, d.fmi) != (dtc.spn, dtc.fmi)]
            for index, existing in enumerate(target):
                if (existing.spn, existing.fmi) == (dtc.spn, dtc.fmi):
                    target[index] = SimulatedDtc(dtc.spn, dtc.fmi, min(126, existing.oc + 1), dtc.cm)
                    break
            else:
                target.append(dtc)
            config.dm1_lamps = AMBER_LAMP if config.dm1 else NO_LAMP

    def _to_previous(self, key: str, spn: int, fmi: int) -> None:
        ecu = self._runtime(key).ecu
        with ecu._lock:
            config = ecu.config
            moved = [d for d in config.dm1 if (d.spn, d.fmi) == (spn, fmi)]
            config.dm1[:] = [d for d in config.dm1 if (d.spn, d.fmi) != (spn, fmi)]
            for dtc in moved:
                config.dm2[:] = [d for d in config.dm2 if (d.spn, d.fmi) != (spn, fmi)] + [dtc]
            config.dm1_lamps = AMBER_LAMP if config.dm1 else NO_LAMP

    def _on_condition_change(self, condition: object, active: bool) -> None:
        dtc = getattr(condition, "dtc", None)
        ecu = getattr(condition, "ecu", None)
        if dtc is None or ecu is None:
            return
        if active:
            self._add_dtc(ecu, SimulatedDtc(dtc.spn, dtc.fmi, dtc.oc, dtc.cm))
        else:
            self._to_previous(ecu, dtc.spn, dtc.fmi)

    # --- one step ---

    def step(self, t: float) -> list[SimFrame]:
        self._out = []
        while self._timeline and self._timeline[0].at_s <= t:
            self.inject(self._timeline.pop(0).injection, t)

        active: list[object] = []
        for entry in self.injections.values():
            now_active = entry.is_active(t)
            if now_active != entry.was_active:
                self._on_condition_change(entry.condition, now_active)
                entry.was_active = now_active
            if now_active:
                active.append(entry.condition)

        values: dict[str, float | SpecialValue] = dict(self.signals.evaluate(t))
        values.setdefault("battery_potential", self.scenario.connection.battery_voltage)
        for condition in active:
            if isinstance(condition, LowSupplyVoltage):
                battery = values["battery_potential"]
                values["battery_potential"] = min(condition.volts, battery) if isinstance(battery, float) else condition.volts
            elif isinstance(condition, OutOfRange):
                values[condition.signal] = condition.value
            elif isinstance(condition, ELECTRICAL_TYPES):
                reading = condition.reading
                values[condition.signal] = SpecialValue(reading) if isinstance(reading, str) else reading
        self.values = values
        battery = values["battery_potential"]
        failed = {c.ecu for c in active if isinstance(c, CommunicationFailure)}
        stale = {(c.ecu, c.pgn) for c in active if isinstance(c, StalePgn)}
        self.bus_off = any(isinstance(c, BusOff) for c in active)

        self.dropped = set()
        for runtime in self.runtimes:
            low = isinstance(battery, float) and battery < runtime.min_voltage_v
            if runtime.key in failed or low or self.bus_off:
                self.dropped.add(runtime.key)
                runtime.up = False
                continue
            if not runtime.up:
                runtime.ecu.start(t)  # power-up / recovery: claims its address again
                runtime.broadcasts = [(pgn, period, t) for pgn, period, _due in runtime.broadcasts]
                runtime.up = True
            runtime.ecu.tick(t)
            schedule = []
            for pgn, period, due in runtime.broadcasts:
                while due <= t:
                    if (runtime.key, pgn) not in stale:
                        arbitration_id = build_id(pgn, runtime.ecu.source_address, priority=PRIORITY_BROADCAST)
                        self._out.append(SimFrame(arbitration_id, encode_pgn(pgn, values)))
                    due += period
                schedule.append((pgn, period, due))
            runtime.broadcasts = schedule

        for entry in self.injections.values():
            condition = entry.condition
            if isinstance(condition, BusErrors) and entry.was_active:
                due = int((t - entry.started_at) * condition.error_frames_per_s)
                sent = self._errors_sent.get(entry.id, 0)
                self._out.extend(SimFrame(None) for _ in range(max(0, due - sent)))
                self._errors_sent[entry.id] = max(sent, due)
        return self._out


class ScenarioRunner:
    """Play / pause / speed around a ``ScenarioEngine`` (thread-safe: GUI injects, the bus thread steps)."""

    def __init__(self, scenario: Scenario, seed: int | None = None, clock: Callable[[], float] = time.monotonic):
        self.scenario = scenario
        self.engine = ScenarioEngine(scenario, seed)
        self._clock = clock
        self._lock = threading.RLock()
        self._sim_t = 0.0
        self._last: float | None = None
        self.paused = False
        self.speed = 1.0

    @property
    def sim_time(self) -> float:
        with self._lock:
            return self._sim_t

    def resync(self) -> None:
        """Called when a connection opens: time does not jump over the period with no connection."""
        with self._lock:
            self._last = None

    def frames_due(self) -> list[SimFrame]:
        with self._lock:
            now = self._clock()
            if self._last is not None and not self.paused:
                self._sim_t += (now - self._last) * self.speed
            self._last = now
            return self.engine.step(self._sim_t)

    def pause(self) -> None:
        with self._lock:
            self.paused = True

    def resume(self) -> None:
        with self._lock:
            self.paused = False
            self._last = self._clock()

    def set_speed(self, speed: float) -> None:
        if speed not in SPEEDS:
            raise ValueError(f"Speed must be one of {SPEEDS}")
        with self._lock:
            self.speed = speed

    def inject(self, injection: object) -> int | None:
        with self._lock:
            return self.engine.inject(injection, self._sim_t)

    def remove(self, injection_id: int) -> None:
        with self._lock:
            self.engine.remove(injection_id, self._sim_t)

    def active_injections(self) -> list[ActiveInjection]:
        with self._lock:
            return list(self.engine.injections.values())

    def battery_voltage(self) -> float | None:
        with self._lock:
            value = self.engine.values.get("battery_potential", self.scenario.connection.battery_voltage)
            return value if isinstance(value, float | int) else None

    @property
    def bus_off(self) -> bool:
        with self._lock:
            return self.engine.bus_off
