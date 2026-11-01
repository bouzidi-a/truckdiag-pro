"""Training scenario files (``app/simulation/scenarios/*.yaml``), validated with Pydantic (owner decision D6).

A scenario describes a fictional truck: how it is reached (stage-03 simulated connection: connector, bitrate,
ignition, cable wiring, voltage, CAN2), its ECUs (address, fault memory, broadcast PGNs, minimum supply
voltage), signal models, a timeline of injections, and the training content (objectives, expected findings,
hints) in English and French. Everything is simulation data: no real OEM data is implied; addresses that are not
J1939 preferred addresses carry ``address_source`` "requires OEM verification".
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.communication.connectors.simulated_connection import BusFault, SimulatedConnectionState, Wiring
from app.simulation.encoding import ENCODINGS, signals_for_pgn
from app.simulation.injection import Dtc, Injection, injection_ecus, injection_signals
from app.simulation.signals import Follow, SignalModel, SignalSet

SCENARIO_DIR = Path(__file__).resolve().parent / "scenarios"


class ScenarioError(ValueError):
    """A scenario file is invalid; the message names the file and the problem."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Bilingual(_Model):
    en: str = Field(min_length=1)
    fr: str = Field(min_length=1)

    def text(self, language: str) -> str:
        return self.fr if language == "fr" else self.en


class Broadcast(_Model):
    pgn: int
    period_s: float = Field(gt=0)


class ScenarioConnection(_Model):
    connector_id: str = "deutsch_9_pin_type_1"
    vehicle_bitrate: int = 250_000
    ignition_on: bool = True
    wiring: Wiring = Wiring.CORRECT
    battery_voltage: float = 25.4
    bus_fault: BusFault = BusFault.NONE
    can2_present: bool = False

    def state(self, seed: int) -> SimulatedConnectionState:
        return SimulatedConnectionState(
            vehicle_bitrate=self.vehicle_bitrate,
            ignition_on=self.ignition_on,
            wiring=self.wiring,
            battery_voltage=self.battery_voltage,
            bus_fault=self.bus_fault,
            can2_present=self.can2_present,
            seed=seed,
        )


class ScenarioEcu(_Model):
    key: str = Field(pattern=r"^[a-z0-9_]+$")
    address: int = Field(ge=0, le=0xFD)
    address_source: str
    function: int = Field(ge=0, le=255)
    identity_number: int = Field(ge=0, le=0x1FFFFF)
    min_voltage_v: float = Field(default=16.0, gt=0)
    dm1: tuple[Dtc, ...] = ()
    dm2: tuple[Dtc, ...] = ()
    broadcasts: tuple[Broadcast, ...] = ()


class TimelineEvent(_Model):
    at_s: float = Field(ge=0)
    injection: Injection


class Scenario(_Model):
    scenario_id: str = Field(pattern=r"^[a-z0-9_]+$")
    version: int = Field(ge=1)
    seed: int = 0
    title: Bilingual
    description: Bilingual
    truck: Bilingual
    connection: ScenarioConnection = ScenarioConnection()
    ecus: tuple[ScenarioEcu, ...] = Field(min_length=1)
    signals: dict[str, SignalModel] = {}
    timeline: tuple[TimelineEvent, ...] = ()
    objectives: tuple[Bilingual, ...] = Field(min_length=1)
    expected_findings: tuple[Bilingual, ...] = Field(min_length=1)
    hints: tuple[Bilingual, ...] = ()
    source: str = "TruckDiag Pro training scenario (fictional truck, simulation only)"

    @model_validator(mode="after")
    def _consistent(self) -> Scenario:
        keys = [e.key for e in self.ecus]
        if len(set(keys)) != len(keys):
            raise ValueError("ECU keys must be unique")
        addresses = [e.address for e in self.ecus]
        if len(set(addresses)) != len(addresses):
            raise ValueError("ECU addresses must be unique")
        for ecu in self.ecus:
            for broadcast in ecu.broadcasts:
                if not signals_for_pgn(broadcast.pgn):
                    raise ValueError(f"ECU {ecu.key!r} broadcasts PGN {broadcast.pgn}, which has no encoding")
        for name, model in self.signals.items():
            if isinstance(model, Follow) and model.source not in self.signals:
                raise ValueError(f"Signal {name!r} follows unknown signal {model.source!r}")
        SignalSet(self.signals)  # raises on cycles
        for event in self.timeline:
            for ecu in injection_ecus(event.injection):
                if ecu not in keys:
                    raise ValueError(f"Timeline at {event.at_s} s refers to unknown ECU {ecu!r}")
            for signal in injection_signals(event.injection):
                if signal not in ENCODINGS:
                    raise ValueError(f"Timeline at {event.at_s} s refers to unknown signal {signal!r}")
        return self

    def ecu(self, key: str) -> ScenarioEcu:
        for ecu in self.ecus:
            if ecu.key == key:
                return ecu
        raise KeyError(key)


def load_scenario(path: Path) -> Scenario:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return Scenario.model_validate(data)
    except (yaml.YAMLError, ValidationError) as exc:
        raise ScenarioError(f"{path.name}: {exc}") from exc


def load_scenarios(directory: Path = SCENARIO_DIR) -> list[Scenario]:
    scenarios = [load_scenario(path) for path in sorted(directory.glob("*.yaml"))]
    ids = [s.scenario_id for s in scenarios]
    if len(set(ids)) != len(ids):
        raise ScenarioError("Two scenario files use the same scenario_id")
    return scenarios
