"""Circuit-template schema (stage 10), validated with Pydantic v2.

A circuit template describes how to test one sensor/actuator electrically: its wires and their roles, a list of
steps (instruction, safety note, ignition state, meter setup and, where a reading is taken, a measurement with an
expected range), and interpretation rules that turn the readings into a cautious summary.

The same hard rules as the rest of the app apply (CLAUDE.md, spec §8/§11):
- **No invented data.** Every numeric expectation is a :class:`Sourced` value with a ``source`` and a
  ``verification`` state; an expectation without a verified source is ``requires_oem_verification`` and shown as
  "verify with OEM wiring diagram". The shipped defaults are typical workshop values, marked for verification.
- **Safe wording.** Every interpretation conclusion and summary is checked against the banned-phrase list
  (``app.services.wording``) — a summary never says a part is defective; it proposes the next verification.
- Templates are data only (safe YAML, no code, no plugins).
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Reuse the profiles' sourcing vocabulary so "no invented data" means the same thing everywhere.
from app.profiles.schema import Sourced, Verification
from app.services.wording import validate_safe_text

SCHEMA_VERSION = 1

__all__ = [
    "SCHEMA_VERSION",
    "Verification",
    "Sourced",
    "WireRole",
    "SignalKind",
    "Category",
    "Quantity",
    "Ignition",
    "Condition",
    "Severity",
    "Wire",
    "ExpectedRange",
    "MeasurementSpec",
    "Step",
    "Rule",
    "CircuitTemplate",
]


class WireRole(StrEnum):
    REFERENCE = "reference"  # sensor supply reference (commonly 5 V)
    SIGNAL = "signal"
    GROUND = "ground"
    SUPPLY = "supply"  # switched/battery supply
    CAN_H = "can_h"
    CAN_L = "can_l"
    RETURN = "return"  # low side / control return of an actuator
    OTHER = "other"


class SignalKind(StrEnum):
    ANALOG_VOLTAGE = "analog_voltage"
    RESISTANCE = "resistance"
    FREQUENCY = "frequency"
    PWM = "pwm"
    DIGITAL = "digital"
    CAN = "can"
    POWER = "power"  # battery / ground circuits


class Category(StrEnum):
    SENSOR = "sensor"
    ACTUATOR = "actuator"
    NETWORK = "network"
    POWER = "power"


class Quantity(StrEnum):
    VOLTAGE = "voltage"
    RESISTANCE = "resistance"
    FREQUENCY = "frequency"
    DUTY = "duty"  # PWM duty cycle %
    CURRENT = "current"
    PRESSURE = "pressure"  # reference reading from a mechanical gauge, to compare
    TIME = "time"


class Ignition(StrEnum):
    OFF = "off"
    ON = "on"  # key on, engine off
    CRANKING = "cranking"
    RUNNING = "running"  # engine running
    ANY = "any"


class Condition(StrEnum):
    BELOW_MIN = "below_min"
    ABOVE_MAX = "above_max"
    OUT_OF_RANGE = "out_of_range"  # below min or above max
    WITHIN_RANGE = "within_range"
    MISSING = "missing"  # the reading was not taken


class Severity(StrEnum):
    INFORMATIONAL = "informational"
    WARNING = "warning"
    CRITICAL = "critical"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Wire(_Model):
    role: WireRole
    label_en: str = Field(min_length=1)
    label_fr: str = Field(min_length=1)
    note_en: str = ""
    note_fr: str = ""


class ExpectedRange(_Model):
    """An expected measurement window. ``min``/``max`` may be open-ended (one side ``None``)."""

    min: float | None = None
    max: float | None = None
    nominal: float | None = None

    @model_validator(mode="after")
    def _ordered(self) -> ExpectedRange:
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("expected range: min is greater than max")
        return self


class MeasurementSpec(_Model):
    key: str = Field(pattern=r"^[a-z0-9_]+$")
    name_en: str = Field(min_length=1)
    name_fr: str = Field(min_length=1)
    quantity: Quantity
    unit: str = Field(min_length=1)
    expected: Sourced[ExpectedRange]
    note_en: str = ""
    note_fr: str = ""


class Step(_Model):
    key: str = Field(pattern=r"^[a-z0-9_]+$")
    instruction_en: str = Field(min_length=1)
    instruction_fr: str = Field(min_length=1)
    safety_en: str = ""
    safety_fr: str = ""
    ignition: Ignition = Ignition.ANY
    meter_setup_en: str = ""
    meter_setup_fr: str = ""
    measurement: MeasurementSpec | None = None


class Rule(_Model):
    """Maps a measurement result to a cautious conclusion (shown only when the condition matches)."""

    key: str = Field(pattern=r"^[a-z0-9_]+$")
    measurement: str = Field(pattern=r"^[a-z0-9_]+$")  # a MeasurementSpec key
    condition: Condition
    conclusion_en: str = Field(min_length=1)
    conclusion_fr: str = Field(min_length=1)
    severity: Severity = Severity.WARNING


class CircuitTemplate(_Model):
    schema_version: int = Field(ge=1)
    key: str = Field(pattern=r"^[a-z0-9_]+$")
    category: Category
    signal_kind: SignalKind
    component_en: str = Field(min_length=1)
    component_fr: str = Field(min_length=1)
    description_en: str = ""
    description_fr: str = ""
    related_spn: int | None = Field(default=None, ge=0)  # live parameter to show beside the test (stage 06)
    related_spns: tuple[int, ...] = ()
    wires: tuple[Wire, ...] = ()
    connector_pinout: Sourced[str]  # user/profile filled; ships as requires_oem_verification
    wiring_diagram_reference: str = ""
    safety_notes: tuple[str, ...] = ()  # i18n keys (e.g. "safety.secure_vehicle") or free text
    steps: tuple[Step, ...]
    rules: tuple[Rule, ...] = ()
    summary_ok_en: str = Field(min_length=1)
    summary_ok_fr: str = Field(min_length=1)
    summary_incomplete_en: str = Field(min_length=1)
    summary_incomplete_fr: str = Field(min_length=1)

    @model_validator(mode="after")
    def _consistent_and_safe(self) -> CircuitTemplate:
        measurement_keys = [m.key for m in self.measurements()]
        if len(set(measurement_keys)) != len(measurement_keys):
            raise ValueError("duplicate measurement key in the template")
        step_keys = [s.key for s in self.steps]
        if len(set(step_keys)) != len(step_keys):
            raise ValueError("duplicate step key in the template")
        rule_keys = [r.key for r in self.rules]
        if len(set(rule_keys)) != len(rule_keys):
            raise ValueError("duplicate rule key in the template")
        known = set(measurement_keys)
        for rule in self.rules:
            if rule.measurement not in known:
                raise ValueError(f"rule {rule.key!r} refers to unknown measurement {rule.measurement!r}")
        validate_safe_text(self.safe_texts())
        return self

    # --- helpers ---

    def measurements(self) -> list[MeasurementSpec]:
        return [step.measurement for step in self.steps if step.measurement is not None]

    def measurement(self, key: str) -> MeasurementSpec | None:
        return next((m for m in self.measurements() if m.key == key), None)

    def rules_by_key(self) -> dict[str, Rule]:
        return {rule.key: rule for rule in self.rules}

    def sourced_facts(self) -> list[Sourced]:
        """Every ``Sourced`` fact (for the "no numeric expectation without source/verification" test)."""
        return [self.connector_pinout, *(m.expected for m in self.measurements())]

    @property
    def has_unverified_facts(self) -> bool:
        return any(f.needs_verification for f in self.sourced_facts())

    def safe_texts(self) -> list[str]:
        """All free wording that must never claim a part is defective."""
        texts: list[str] = [self.summary_ok_en, self.summary_ok_fr,
                            self.summary_incomplete_en, self.summary_incomplete_fr]
        for step in self.steps:
            texts += [step.instruction_en, step.instruction_fr, step.safety_en, step.safety_fr]
        for rule in self.rules:
            texts += [rule.conclusion_en, rule.conclusion_fr]
        return [t for t in texts if t]
