"""Collect a session into a :class:`ReportModel` (stage 12).

Reads what the session recorded — vehicle, complaint, the original and post-repair scan snapshots, measurements
(circuit and air/brake), repairs and the test plan — and resolves every label in the **report's** language (EN or
FR), independent of the UI language. ECU-reported faults, app suggestions and the technician's own entries are
kept apart so the PDF can label them (CLAUDE.md, spec §10). No database writes happen here.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from app.i18n import tr_lang
from app.reports.model import (
    CompareRow,
    ConnectionInfo,
    FaultRow,
    LiveValue,
    MeasurementRow,
    ReportModel,
    RepairRow,
    VehicleInfo,
    Workshop,
)
from app.services.knowledge_base import KnowledgeBase
from app.services.scan_compare import compare_snapshots
from app.services.scan_snapshots import SavedScanSnapshot, ScanSnapshotService
from app.services.session_service import SessionService


def _address(sa: int) -> str:
    return f"0x{sa:02X}"


class ReportCollector:
    def __init__(self, sessions: SessionService, knowledge: KnowledgeBase, snapshots: ScanSnapshotService) -> None:
        self._sessions = sessions
        self._knowledge = knowledge
        self._snapshots = snapshots

    def collect(self, session_id: int, language: str, *, report_id: str, version: int, workshop: Workshop,
                connection: ConnectionInfo | None = None, live_values: Sequence[LiveValue] = (),
                graph_images: Sequence[str] = (), created_at: datetime | None = None) -> ReportModel:
        data = self._sessions.get_session(session_id)
        vehicle = next((v for v in self._sessions.vehicles() if v.id == data.vehicle_id), None)
        technician = self._sessions.technician_name(data.technician_id)
        original = self._sessions.original_snapshot(session_id)
        post = self._sessions.post_repair_snapshot(session_id)

        return ReportModel(
            report_id=report_id,
            version=version,
            created_at=created_at or datetime.now(),
            language=language,
            is_training=data.is_training,
            workshop=workshop,
            technician_name=technician,
            vehicle=self._vehicle(vehicle),
            date_time=f"{data.started_at:%Y-%m-%d %H:%M}",
            complaint=data.complaint,
            warning_lamps=data.warning_lamps_reported,
            driving_conditions=data.driving_conditions,
            odometer="" if data.odometer_km is None else f"{data.odometer_km} km",
            engine_hours="" if data.engine_hours is None else f"{data.engine_hours:g} h",
            connection=connection or ConnectionInfo(),
            faults=self._faults(original, language),
            comparison=self._comparison(original, post, language),
            live_values=tuple(live_values),
            measurements=self._measurements(session_id),
            notes=self._notes(session_id),
            next_steps=self._next_steps(original, language),
            repairs=self._repairs(session_id),
            graph_images=tuple(graph_images),
        )

    # --- sections ---

    def _vehicle(self, vehicle) -> VehicleInfo:
        if vehicle is None:
            return VehicleInfo()
        return VehicleInfo(
            vin=vehicle.vin or "", make=vehicle.make, model=vehicle.model,
            model_year="" if vehicle.model_year is None else str(vehicle.model_year),
            engine=vehicle.engine, gearbox=vehicle.gearbox, registration=vehicle.registration)

    def _ecu_label(self, payload_ecu: dict, language: str) -> str:
        preferred = payload_ecu.get("preferred")
        name = tr_lang(language, preferred) if preferred else ""
        return f"{_address(payload_ecu['source_address'])} {name}".strip()

    def _fault_rows(self, snapshot: SavedScanSnapshot | None, dm_key: str, group: str, language: str
                    ) -> list[FaultRow]:
        if snapshot is None:
            return []
        rows: list[FaultRow] = []
        for ecu in snapshot.payload.get("ecus", []):
            dm = ecu.get(dm_key)
            if not dm:
                continue
            ecu_label = self._ecu_label(ecu, language)
            for dtc in dm.get("dtcs", []):
                rows.append(self._fault_row(group, dtc, ecu_label, language))
        return rows

    def _fault_row(self, group: str, dtc: dict, ecu_label: str, language: str) -> FaultRow:
        spn, fmi = dtc["spn"], dtc["fmi"]
        spn_def = self._knowledge.spn(spn)
        fmi_def = self._knowledge.fmi(fmi)
        guidance = self._knowledge.guidance(spn, fmi)
        parameter = (spn_def.name_fr if language == "fr" else spn_def.name_en) if spn_def else f"SPN {spn}"
        failure = (fmi_def.description_fr if language == "fr" else fmi_def.description_en) if fmi_def else f"FMI {fmi}"
        severity = guidance.severity if guidance else "informational"
        source = guidance.source if guidance else (spn_def.source if spn_def else "")
        verification = guidance.verification_status if guidance else (
            spn_def.verification_status if spn_def else "")
        return FaultRow(group=group, spn=spn, fmi=fmi,
                        oc="" if dtc.get("oc") is None else str(dtc["oc"]), ecu=ecu_label,
                        description=f"{parameter} — {failure}", severity=severity, source=source or "",
                        verification=verification or "")

    def _faults(self, original: SavedScanSnapshot | None, language: str) -> tuple[FaultRow, ...]:
        rows = self._fault_rows(original, "dm1", "active", language)
        rows += self._fault_rows(original, "dm2", "previously_active", language)
        return tuple(rows)

    def _comparison(self, before: SavedScanSnapshot | None, after: SavedScanSnapshot | None, language: str
                    ) -> tuple[CompareRow, ...]:
        if before is None or after is None:
            return ()
        def names(keys) -> str:
            return ", ".join(f"{_address(k.source_address)} SPN {k.spn}/{k.fmi}" for k in keys) or "—"
        rows = []
        for comparison in compare_snapshots(before, after).values():
            rows.append(CompareRow(dm_type=comparison.dm_type, cleared=names(comparison.cleared),
                                   new=names(comparison.new), still_present=names(comparison.still_present)))
        return tuple(rows)

    def _measurements(self, session_id: int) -> tuple[MeasurementRow, ...]:
        rows = []
        for m in self._sessions.measurements(session_id):
            value = "—" if m.value is None else f"{m.value:g} {m.unit}".strip()
            expected = _range_text(m.expected_min, m.expected_max)
            rows.append(MeasurementRow(name=m.name, value=value, expected=expected, outcome=m.outcome or "",
                                       method=m.method))
        return tuple(rows)

    def _notes(self, session_id: int) -> tuple[str, ...]:
        notes = []
        for step in self._sessions.test_steps(session_id):
            text = step.description
            if step.actual_result:
                text += f" — {step.actual_result}"
            if step.outcome:
                text += f" [{step.outcome}]"
            notes.append(text)
        return tuple(notes)

    def _next_steps(self, original: SavedScanSnapshot | None, language: str) -> tuple[str, ...]:
        """App suggestions: the guidance checks for the active faults (clearly labelled in the PDF)."""
        if original is None:
            return ()
        steps: list[str] = []
        seen = set()
        for ecu in original.payload.get("ecus", []):
            dm1 = ecu.get("dm1")
            if not dm1:
                continue
            for dtc in dm1.get("dtcs", []):
                guidance = self._knowledge.guidance(dtc["spn"], dtc["fmi"])
                if guidance is None:
                    continue
                checks = guidance.checks_fr if language == "fr" else guidance.checks_en
                for check in checks:
                    if check not in seen:
                        seen.add(check)
                        steps.append(check)
        return tuple(steps)

    def _repairs(self, session_id: int) -> tuple[RepairRow, ...]:
        rows = []
        for repair in self._sessions.repairs(session_id):
            parts = ", ".join(p.get("description", "") for p in repair["parts"]) or "—"
            minutes = "" if not repair["minutes"] else f"{repair['minutes']} min"
            rows.append(RepairRow(work=repair["work_performed"], parts=parts, minutes=minutes))
        return tuple(rows)


def _range_text(low: float | None, high: float | None) -> str:
    if low is None and high is None:
        return "—"
    if low is not None and high is not None:
        return f"{low:g} – {high:g}"
    if low is not None:
        return f"≥ {low:g}"
    return f"≤ {high:g}"
