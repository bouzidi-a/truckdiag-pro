"""Adapter cables (layer 2 of the data path): which truck-connector pin goes to which interface pin.

DB9 pinouts differ between interfaces, so the mapping is data, not code: presets come from
``databases/seed/adapter_cables.yaml`` (owner decision D18), users create their own in the cable editor.
``supplies_interface_power`` (owner decision D20) is off unless the interface documentation permits 24 V.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.communication.connectors.model import Verification, seed_path

CABLES_SEED_FILE = "adapter_cables.yaml"


class InterfaceConnector(StrEnum):
    DB9 = "db9"
    RJ45 = "rj45"
    OEM_PLUG = "oem_plug"
    BARE_WIRES = "bare_wires"
    OTHER = "other"


class InterfaceSignal(StrEnum):
    """What an interface-side pin is, according to the interface's documentation."""

    CAN_HIGH = "can_high"
    CAN_LOW = "can_low"
    GROUND = "ground"
    POWER_INPUT = "power_input"  # the interface may take its supply from this pin
    SHIELD = "shield"
    OTHER = "other"


class PinMapping(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    vehicle_pin: str = Field(min_length=1, max_length=4)
    interface_pin: str = Field(min_length=1, max_length=8)
    signal: InterfaceSignal


class AdapterCable(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cable_id: str = Field(pattern=r"^[a-z0-9_\-]+$")
    name: str = Field(min_length=1, max_length=120)
    vehicle_connector_id: str
    #: Connectors this cable also plugs into (the 9-pin Type 1 and Type 2 share the pin layout).
    compatible_connector_ids: tuple[str, ...] = ()
    interface_connector: InterfaceConnector
    mapping: tuple[PinMapping, ...]
    supplies_interface_power: bool = False
    notes: str = ""  # free text (user cables)
    notes_key: str | None = None  # translated note (presets)
    source: str
    verification: Verification = Verification.REQUIRES_OEM_VERIFICATION
    user_defined: bool = False

    @model_validator(mode="after")
    def _main_connector_listed(self) -> AdapterCable:
        if self.vehicle_connector_id not in self.compatible_connector_ids:
            object.__setattr__(
                self, "compatible_connector_ids", (self.vehicle_connector_id, *self.compatible_connector_ids)
            )
        return self

    def fits(self, connector_id: str) -> bool:
        return connector_id in self.compatible_connector_ids


class CableSeed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed_version: int = Field(ge=1)
    cables: list[AdapterCable]


def load_cable_seed(path: Path | None = None) -> CableSeed:
    path = path or seed_path(CABLES_SEED_FILE)
    return CableSeed.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
