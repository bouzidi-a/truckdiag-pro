"""Report data model (stage 12): the plain, language-resolved content a PDF is built from.

The collector fills this from a session; the PDF builder only lays it out. Keeping the two apart means the layout
has no database or Qt dependency and the content is easy to test. The model separates **ECU-reported facts**, **app
suggestions** and **technician conclusions** (spec §10, CLAUDE.md) so the PDF can label them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Workshop:
    name: str = ""
    address: str = ""
    phone: str = ""
    logo_path: str = ""


@dataclass(frozen=True)
class VehicleInfo:
    vin: str = ""
    make: str = ""
    model: str = ""
    model_year: str = ""
    engine: str = ""
    gearbox: str = ""
    registration: str = ""


@dataclass(frozen=True)
class ConnectionInfo:
    interface_type: str = ""
    connector_type: str = ""
    adapter_cable: str = ""
    can_channel: str = ""
    bitrate: str = ""
    status: str = ""
    connector_tests: str = ""
    battery_voltage: str = ""


@dataclass(frozen=True)
class FaultRow:
    group: str  # active / previously_active
    spn: int
    fmi: int
    oc: str
    ecu: str
    description: str
    severity: str
    source: str = ""
    verification: str = ""


@dataclass(frozen=True)
class CompareRow:
    dm_type: str
    cleared: str
    new: str
    still_present: str


@dataclass(frozen=True)
class LiveValue:
    name: str
    value: str
    unit: str
    status: str


@dataclass(frozen=True)
class MeasurementRow:
    name: str
    value: str
    expected: str
    outcome: str
    method: str


@dataclass(frozen=True)
class RepairRow:
    work: str
    parts: str
    minutes: str


@dataclass(frozen=True)
class ReportModel:
    report_id: str
    version: int
    created_at: datetime
    language: str  # "en" / "fr"
    is_training: bool
    workshop: Workshop
    technician_name: str
    vehicle: VehicleInfo
    date_time: str
    complaint: str = ""
    warning_lamps: str = ""
    driving_conditions: str = ""
    odometer: str = ""
    engine_hours: str = ""
    connection: ConnectionInfo = field(default_factory=ConnectionInfo)
    faults: tuple[FaultRow, ...] = ()
    comparison: tuple[CompareRow, ...] = ()
    live_values: tuple[LiveValue, ...] = ()
    measurements: tuple[MeasurementRow, ...] = ()
    notes: tuple[str, ...] = ()
    next_steps: tuple[str, ...] = ()
    repairs: tuple[RepairRow, ...] = ()
    graph_images: tuple[str, ...] = ()  # PNG file paths (optional)

    @property
    def active_faults(self) -> list[FaultRow]:
        return [f for f in self.faults if f.group == "active"]

    @property
    def previously_active_faults(self) -> list[FaultRow]:
        return [f for f in self.faults if f.group == "previously_active"]
