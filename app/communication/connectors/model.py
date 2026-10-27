"""Diagnostic connector definitions (layer 1 of the data path): the truck-side socket and its pins.

The connector is the *socket* through which CAN frames enter and leave the truck, not the protocol. Definitions
are seed data (``databases/seed/connectors.yaml``) validated here with Pydantic and stored in the
``diagnostic_connectors`` table.

Rules (CLAUDE.md): every definition and every pin carries a ``source`` and a ``verification`` state. Pins whose use
depends on the vehicle maker (``oem_defined``) are always ``requires_oem_verification`` ("verify with OEM wiring
diagram"). Definitions that are ``not_supported_yet`` (owner decision D17: the 16-pin socket and OEM-specific
connectors) are shown but none of their pins is used by the application.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.paths import project_root

SEED_DIR = Path("databases") / "seed"
CONNECTORS_SEED_FILE = "connectors.yaml"


class SignalClass(StrEnum):
    BATTERY_NEGATIVE = "battery_negative"
    BATTERY_POSITIVE = "battery_positive"
    CAN_HIGH = "can_high"
    CAN_LOW = "can_low"
    SHIELD = "shield"
    J1708_POS = "j1708_pos"
    J1708_NEG = "j1708_neg"
    OEM_DEFINED = "oem_defined"
    UNUSED = "unused"


CAN_SIGNALS = (SignalClass.CAN_HIGH, SignalClass.CAN_LOW)
BATTERY_SIGNALS = (SignalClass.BATTERY_NEGATIVE, SignalClass.BATTERY_POSITIVE)


class Verification(StrEnum):
    #: Pin function as given by the cited public standard (reference only; the standard text is not copied).
    STANDARD = "standard"
    #: "Verify with OEM wiring diagram": no verified source recorded.
    REQUIRES_OEM_VERIFICATION = "requires_oem_verification"


class SupportLevel(StrEnum):
    FULL = "full"
    NOT_SUPPORTED_YET = "not_supported_yet"


class Gender(StrEnum):
    FEMALE = "female"  # socket on the vehicle side
    MALE = "male"
    UNKNOWN = "unknown"


class ConnectorPin(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    pin: str = Field(min_length=1, max_length=4)
    #: Translation key of the pin's name and function (``pin_function.<function_key>``).
    function_key: str
    signal_class: SignalClass
    channel: str | None = None  # "CAN1", "CAN2" or None
    #: For ``oem_defined`` pins that *may* carry a CAN line: which one (never used without OEM verification).
    possible_signal: SignalClass | None = None
    verification: Verification
    source: str

    @model_validator(mode="after")
    def _oem_pins_unverified(self) -> ConnectorPin:
        if self.signal_class is SignalClass.OEM_DEFINED and self.verification is not Verification.REQUIRES_OEM_VERIFICATION:
            raise ValueError(f"pin {self.pin}: OEM-defined pins must be 'requires_oem_verification'")
        return self

    @property
    def needs_oem_verification(self) -> bool:
        return self.verification is Verification.REQUIRES_OEM_VERIFICATION

    @property
    def can_signal(self) -> SignalClass | None:
        """CAN High/Low carried by this pin (also the *possible* signal of an OEM-defined pin)."""
        if self.signal_class in CAN_SIGNALS:
            return self.signal_class
        if self.possible_signal in CAN_SIGNALS:
            return self.possible_signal
        return None


class DiagnosticConnector(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    connector_id: str = Field(pattern=r"^[a-z0-9_]+$")
    connector_name: str  # English reference name; the UI shows ``connector.<connector_id>``
    connector_standard: str
    manufacturer_style: str
    gender: Gender
    number_of_pins: int | None = Field(default=None, ge=1)
    connector_color: str | None = None  # translation key suffix (``color.<value>``), e.g. "black"
    supported_bus_speeds: tuple[int, ...] = ()
    typical_bitrate: int | None = None
    supported_protocols: tuple[str, ...] = ()
    pin_map: tuple[ConnectorPin, ...] = ()
    vehicle_profiles: tuple[str, ...] = ()  # linked in stage 09
    safety_notes: tuple[str, ...] = ()  # translation keys
    documentation_reference: str
    source: str
    verification: Verification
    support_level: SupportLevel = SupportLevel.FULL

    @model_validator(mode="after")
    def _check_pins(self) -> DiagnosticConnector:
        letters = [p.pin for p in self.pin_map]
        if len(set(letters)) != len(letters):
            raise ValueError(f"{self.connector_id}: duplicate pin identifiers")
        if self.support_level is SupportLevel.FULL and self.number_of_pins != len(self.pin_map):
            raise ValueError(f"{self.connector_id}: number_of_pins does not match the pin map")
        if self.support_level is SupportLevel.NOT_SUPPORTED_YET and any(
            not p.needs_oem_verification for p in self.pin_map
        ):
            raise ValueError(f"{self.connector_id}: pins of a not-yet-supported connector must be unverified")
        return self

    @property
    def is_supported(self) -> bool:
        return self.support_level is SupportLevel.FULL

    def pin(self, pin: str) -> ConnectorPin | None:
        for item in self.pin_map:
            if item.pin == pin:
                return item
        return None

    def can_pins(self, channel: str) -> dict[SignalClass, ConnectorPin]:
        """CAN High / CAN Low pins of ``channel`` (including OEM-defined pins that may carry it)."""
        return {p.can_signal: p for p in self.pin_map if p.channel == channel and p.can_signal is not None}

    def channels(self) -> list[str]:
        return sorted({p.channel for p in self.pin_map if p.channel})


class ConnectorSeed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed_version: int = Field(ge=1)
    connectors: list[DiagnosticConnector]


def seed_path(file_name: str) -> Path:
    return project_root() / SEED_DIR / file_name


def load_connector_seed(path: Path | None = None) -> ConnectorSeed:
    """Read and validate the connector seed file (safe YAML loader)."""
    path = path or seed_path(CONNECTORS_SEED_FILE)
    return ConnectorSeed.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
