"""Vehicle-profile schema (stage 09), validated with Pydantic v2.

A profile tailors the app to a truck family (which ECUs to expect, where the connector is, which live parameters
matter, brand workflows) **without code changes**. The hard rule (CLAUDE.md, spec §17): no invented OEM data.
Every OEM fact is a ``Sourced`` value carrying a ``source`` and a ``verification`` state; a fact without a
verified source is ``requires_oem_verification`` ("verify with OEM wiring diagram") and shown with that badge.

Profiles are **data only**: YAML loaded with the safe loader, no code execution, no plugins.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")

SCHEMA_VERSION = 1


class Verification(StrEnum):
    VERIFIED = "verified"  # a cited, checkable public source (e.g. SAE J1939)
    WORKSHOP_EXPERIENCE = "workshop_experience"  # the owner's own experience, recorded as the source
    REQUIRES_OEM_VERIFICATION = "requires_oem_verification"  # not yet verified: "verify with OEM wiring diagram"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Sourced(_Model, Generic[T]):
    """A fact plus where it comes from and how sure we are of it."""

    value: T
    source: str = Field(min_length=1)
    verification: Verification

    @property
    def needs_verification(self) -> bool:
        return self.verification is Verification.REQUIRES_OEM_VERIFICATION


class EcuEntry(_Model):
    name_en: str
    name_fr: str
    #: Expected J1939 source address. The *preferred* address is SAE-standard; whether a given truck uses it is
    #: OEM-specific, so this is normally ``requires_oem_verification``.
    expected_sa: Sourced[int | None]
    function: str = ""  # free description (e.g. "engine", "aftertreatment")
    optional: bool = False  # not fitted on every variant


class ConnectorSection(_Model):
    """How the truck is physically reached (owner's connector request §6). Mostly OEM-specific → verify."""

    connector_id: Sourced[str | None]  # reference to a stage-03 DiagnosticConnector id
    location: Sourced[str]  # where the socket is on the truck
    primary_channel: Sourced[str]  # e.g. "CAN1 (pins C/D)"
    secondary_channels: Sourced[str]
    typical_bitrate: Sourced[int | None]
    adapter_cable_ids: Sourced[tuple[str, ...]]  # references to stage-03 AdapterCable ids
    ignition_requirement: Sourced[str]
    safety_notes: tuple[str, ...] = ()  # translation keys or free text
    oem_differences: Sourced[str]


class CanTopology(_Model):
    buses: Sourced[str]
    bitrates: Sourced[str]
    gateway_notes: Sourced[str]


class FaultReference(_Model):
    spn: int = Field(ge=0)
    fmi: int | None = Field(default=None, ge=0, le=31)
    note_en: str
    note_fr: str
    source: str = Field(min_length=1)
    verification: Verification


class Workflow(_Model):
    key: str = Field(pattern=r"^[a-z0-9_]+$")
    name_en: str
    name_fr: str
    safety_notes: tuple[str, ...] = ()  # shown before the workflow
    checks_en: tuple[str, ...]
    checks_fr: tuple[str, ...]
    source: str = Field(min_length=1)
    verification: Verification


class Selection(_Model):
    """How a vehicle is matched to this profile."""

    vin_patterns: tuple[str, ...] = ()  # case-insensitive regex on the VIN
    makes: tuple[str, ...] = ()  # case-insensitive make names that match
    model_keywords: tuple[str, ...] = ()  # case-insensitive substrings of the model


class VehicleProfile(_Model):
    schema_version: int = Field(ge=1)
    key: str = Field(pattern=r"^[a-z0-9_]+$")
    brand: str
    model_family: str
    supported_years: str = ""  # free text, e.g. "2006–2013"
    engine_families: tuple[Sourced[str], ...] = ()
    gearbox_families: tuple[Sourced[str], ...] = ()
    selection: Selection = Selection()
    ecus: tuple[EcuEntry, ...] = ()
    connector: ConnectorSection
    can_topology: CanTopology
    live_parameters: tuple[str, ...] = ()  # signal keys from databases/seed/signals.yaml
    fault_references: tuple[FaultReference, ...] = ()
    safety_notes: tuple[str, ...] = ()
    workflows: tuple[Workflow, ...] = ()
    documentation_references: tuple[str, ...] = ()

    def sourced_facts(self) -> list[Sourced]:
        """Every ``Sourced`` fact in the profile (for the "no fact without source/verification" test)."""
        facts: list[Sourced] = [*self.engine_families, *self.gearbox_families]
        facts += [e.expected_sa for e in self.ecus]
        facts += [self.connector.connector_id, self.connector.location, self.connector.primary_channel,
                  self.connector.secondary_channels, self.connector.typical_bitrate,
                  self.connector.adapter_cable_ids, self.connector.ignition_requirement,
                  self.connector.oem_differences]
        facts += [self.can_topology.buses, self.can_topology.bitrates, self.can_topology.gateway_notes]
        return facts

    @property
    def has_unverified_facts(self) -> bool:
        return any(f.needs_verification for f in self.sourced_facts())
