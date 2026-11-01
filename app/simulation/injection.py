"""Fault injections for the training simulator (runtime from the Simulator control panel, or scripted in a
scenario timeline).

Two kinds:
* **events** change the ECUs' fault memory once: add a DTC, make an active DTC previously active, increment OC;
* **conditions** stay in force while active: sensor out of range, open circuit, short to ground, short to
  battery, low supply voltage, communication failure, stale PGN, bus errors, bus-off. A condition can be wrapped
  in ``intermittent`` (on/off pattern). Electrical conditions that name a DTC put it in DM1 while active and move
  it to DM2 (previously active) when they end, as an ECU would.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class _Injection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Dtc(_Injection):
    spn: int = Field(ge=0, le=0x7FFFF)
    fmi: int = Field(ge=0, le=31)
    oc: int = Field(default=1, ge=0, le=127)
    cm: int = Field(default=0, ge=0, le=1)


# --- events ---


class AddDtc(_Injection):
    type: Literal["add_dtc"] = "add_dtc"
    ecu: str
    dtc: Dtc
    active: bool = True  # False: add to previously active (DM2)


class ClearToPrevious(_Injection):
    """The fault is no longer present: the ECU moves it from DM1 (active) to DM2 (previously active)."""

    type: Literal["make_previously_active"] = "make_previously_active"
    ecu: str
    spn: int
    fmi: int


class IncrementOc(_Injection):
    type: Literal["increment_oc"] = "increment_oc"
    ecu: str
    spn: int
    fmi: int


# --- conditions ---


class OutOfRange(_Injection):
    type: Literal["out_of_range"] = "out_of_range"
    signal: str
    value: float
    ecu: str | None = None
    dtc: Dtc | None = None


class _Electrical(_Injection):
    signal: str
    ecu: str
    dtc: Dtc | None = None
    reading: Literal["error", "not_available"] | float = "error"


class OpenCircuit(_Electrical):
    type: Literal["open_circuit"] = "open_circuit"


class ShortToGround(_Electrical):
    type: Literal["short_to_ground"] = "short_to_ground"


class ShortToBattery(_Electrical):
    type: Literal["short_to_battery"] = "short_to_battery"


class LowSupplyVoltage(_Injection):
    """Battery potential drops to ``volts``; ECUs whose ``min_voltage_v`` is above it stop sending."""

    type: Literal["low_supply_voltage"] = "low_supply_voltage"
    volts: float = Field(gt=0)


class CommunicationFailure(_Injection):
    type: Literal["communication_failure"] = "communication_failure"
    ecu: str


class StalePgn(_Injection):
    """One PGN stops while the ECU keeps sending everything else."""

    type: Literal["stale_pgn"] = "stale_pgn"
    ecu: str
    pgn: int


class BusErrors(_Injection):
    type: Literal["bus_errors"] = "bus_errors"
    error_frames_per_s: int = Field(default=20, gt=0, le=1000)


class BusOff(_Injection):
    type: Literal["bus_off"] = "bus_off"


Condition = Annotated[
    OutOfRange | OpenCircuit | ShortToGround | ShortToBattery | LowSupplyVoltage | CommunicationFailure | StalePgn
    | BusErrors | BusOff,
    Field(discriminator="type"),
]


class Intermittent(_Injection):
    type: Literal["intermittent"] = "intermittent"
    condition: Condition
    on_s: float = Field(gt=0)
    off_s: float = Field(gt=0)


Injection = Annotated[
    AddDtc | ClearToPrevious | IncrementOc | OutOfRange | OpenCircuit | ShortToGround | ShortToBattery
    | LowSupplyVoltage | CommunicationFailure | StalePgn | BusErrors | BusOff | Intermittent,
    Field(discriminator="type"),
]

EVENT_TYPES = (AddDtc, ClearToPrevious, IncrementOc)
ELECTRICAL_TYPES = (OpenCircuit, ShortToGround, ShortToBattery)


def injection_ecus(injection: BaseModel) -> list[str]:
    """ECU keys an injection refers to (for scenario validation)."""
    if isinstance(injection, Intermittent):
        return injection_ecus(injection.condition)
    ecu = getattr(injection, "ecu", None)
    return [ecu] if ecu else []


def injection_signals(injection: BaseModel) -> list[str]:
    if isinstance(injection, Intermittent):
        return injection_signals(injection.condition)
    signal = getattr(injection, "signal", None)
    return [signal] if signal else []
