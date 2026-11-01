"""Turn ECU-reported DTC facts into cautious, sourced workshop records."""

from __future__ import annotations

from dataclasses import dataclass

from app.protocols.j1939.dm import Dtc, DmType, LampStatus
from app.services.ecu_discovery import EcuInfo
from app.services.knowledge_base import KnowledgeBase
from app.i18n import tr_lang
from app.services.wording import generic_failure_description, legacy_label, validate_safe_text, verification_label


@dataclass(frozen=True)
class ReportedFault:
    spn: int
    fmi: int
    occurrence_count: int | None
    conversion_method: int
    source_address: int
    dm_type: str
    lamps_on: tuple[str, ...]


@dataclass(frozen=True)
class FaultRecord:
    classifications: tuple[str, ...]
    reported: ReportedFault
    parameter_name: str
    failure_description: str
    severity: str
    affected_system: str
    diagnostic_categories: tuple[str, ...]
    suggested_checks: tuple[str, ...]
    required_tools: tuple[str, ...]
    safety_warnings: tuple[str, ...]
    related_spns: tuple[int, ...]
    source: str
    source_reference: str | None
    wiring_diagram_reference: str | None
    service_manual_reference: str | None
    verification_status: str
    verification_warning: str | None
    legacy_warning: str | None
    is_ecu_reported: bool = True
    is_app_suggestion: bool = False


class FaultEngine:
    def __init__(self, knowledge: KnowledgeBase) -> None:
        self._knowledge = knowledge

    def interpret(
        self,
        dtc: Dtc,
        *,
        dm_type: DmType,
        ecu: EcuInfo | None = None,
        lamps: LampStatus | None = None,
        profile: str | None = None,
        language: str = "en",
    ) -> FaultRecord:
        spn = self._knowledge.spn(dtc.spn)
        fmi = self._knowledge.fmi(dtc.fmi)
        guidance = self._knowledge.guidance(dtc.spn, dtc.fmi, profile)
        unknown_name = tr_lang(language, "fault.unknown_spn", spn=dtc.spn)
        parameter_name = (spn.name_fr if language == "fr" else spn.name_en) if spn else unknown_name
        fmi_name = (
            (fmi.name_fr if language == "fr" else fmi.name_en)
            if fmi
            else tr_lang(language, "fault.undefined_fmi", fmi=dtc.fmi)
        )
        status = (
            guidance.verification_status
            if guidance is not None
            else (spn.verification_status if spn else "requires_oem_verification")
        )
        checks = tuple((guidance.checks_fr if language == "fr" else guidance.checks_en) if guidance else [])
        tools = tuple((guidance.tools_fr if language == "fr" else guidance.tools_en) if guidance else [])
        warnings = tuple((guidance.warnings_fr if language == "fr" else guidance.warnings_en) if guidance else [])
        sa = ecu.source_address if ecu is not None else dtc.source_address
        return FaultRecord(
            classifications=(("active" if dm_type is DmType.DM1 else "previously_active"), "ecu_reported"),
            reported=ReportedFault(
                spn=dtc.spn,
                fmi=dtc.fmi,
                occurrence_count=dtc.oc if dtc.oc_available else None,
                conversion_method=dtc.cm,
                source_address=sa,
                dm_type=dm_type.value,
                lamps_on=tuple(lamps.lit()) if lamps else (),
            ),
            parameter_name=parameter_name,
            failure_description=generic_failure_description(fmi_name, language),
            severity=guidance.severity if guidance else "warning",
            affected_system=guidance.affected_system if guidance else (spn.system if spn else "unknown"),
            diagnostic_categories=tuple(guidance.diagnostic_categories if guidance else ()),
            suggested_checks=checks,
            required_tools=tools,
            safety_warnings=warnings,
            related_spns=tuple(guidance.related_spns if guidance else ()),
            source=guidance.source if guidance else (spn.source if spn else "No SPN definition available"),
            source_reference=spn.source_reference if spn else None,
            wiring_diagram_reference=guidance.wiring_diagram_reference if guidance else None,
            service_manual_reference=guidance.service_manual_reference if guidance else None,
            verification_status=status,
            verification_warning=verification_label(status, language),
            legacy_warning=legacy_label(dtc.legacy_format, language),
        )

    def communication_fault(self, source_address: int, reason: str, language: str = "en") -> FaultRecord:
        return self._app_record(
            ("communication", "app_suggestion"),
            source_address,
            tr_lang(language, "fault.communication_name"),
            tr_lang(language, "fault.communication_description", reason=reason),
            "warning",
            language,
        )

    def suggestion(self, source_addresses: list[int], language: str = "en") -> FaultRecord:
        """Rule-based hint, always labelled as an app suggestion (never an ECU report)."""
        return self._app_record(
            ("app_suggestion",),
            source_addresses[0] if len(source_addresses) == 1 else NO_SOURCE,
            tr_lang(language, "fault.suggestion.network_name"),
            tr_lang(language, "fault.suggestion.network_description",
                    addresses=", ".join(f"0x{sa:02X}" for sa in source_addresses)),
            "informational",
            language,
            checks=tuple(tr_lang(language, f"fault.suggestion.network_check_{n}") for n in (1, 2, 3)),
        )

    def _app_record(
        self,
        classifications: tuple[str, ...],
        source_address: int,
        name: str,
        description: str,
        severity: str,
        language: str,
        checks: tuple[str, ...] = (),
    ) -> FaultRecord:
        validate_safe_text([name, description, *checks])
        return FaultRecord(
            classifications=classifications,
            reported=ReportedFault(0, 0, None, 0, source_address, "APP", ()),
            parameter_name=name,
            failure_description=description,
            severity=severity,
            affected_system="communication",
            diagnostic_categories=("communication",),
            suggested_checks=checks,
            required_tools=(),
            safety_warnings=(),
            related_spns=(),
            source="TruckDiag Pro observation rule (no ECU report)",
            source_reference=None,
            wiring_diagram_reference=None,
            service_manual_reference=None,
            verification_status="requires_oem_verification",
            verification_warning=verification_label("requires_oem_verification", language),
            legacy_warning=None,
            is_ecu_reported=False,
            is_app_suggestion=True,
        )

    def collect(
        self,
        ecus: list[EcuInfo],
        *,
        now: float,
        language: str = "en",
        timeout_s: float | None = None,
        profile: str | None = None,
    ) -> list[FaultRecord]:
        """Every fault record for the current ECU list: DM1, DM2, silent ECUs, then app suggestions."""
        records: list[FaultRecord] = []
        for ecu in ecus:
            for dm, dm_type in ((ecu.dm1, DmType.DM1), (ecu.dm2, DmType.DM2)):
                if dm is not None:
                    records.extend(
                        self.interpret(dtc, dm_type=dm_type, ecu=ecu, lamps=dm.lamps, profile=profile, language=language)
                        for dtc in dm.dtcs
                    )
        timeout = COMMUNICATION_TIMEOUT_S if timeout_s is None else timeout_s
        for ecu in silent_ecus(ecus, now, timeout):
            reason = tr_lang(language, "fault.reason_silent", seconds=f"{timeout:.0f}")
            records.append(self.communication_fault(ecu.source_address, reason, language))
        network = sorted({
            r.reported.source_address for r in records
            if "communication" in r.classifications
            or (r.is_ecu_reported and r.reported.fmi in COMMUNICATION_FMIS and r.reported.dm_type == DmType.DM1.value)
        })
        if network:
            records.append(self.suggestion(network, language))
        return records



#: FMIs that point to data arriving late or wrong on the network (abnormal update rate, bad device, network
#: data in error); several of them together suggest checking the shared CAN wiring first.
COMMUNICATION_FMIS = frozenset({9, 12, 19})
NO_SOURCE = 0xFE

#: An ECU that was heard before and is silent for longer than this is shown as a communication item.
COMMUNICATION_TIMEOUT_S = 5.0


def silent_ecus(ecus: list[EcuInfo], now: float, timeout_s: float = COMMUNICATION_TIMEOUT_S) -> list[EcuInfo]:
    """ECUs seen earlier on this connection but not heard for ``timeout_s`` seconds (monotonic clock)."""
    return [ecu for ecu in ecus if ecu.frames > 0 and now - ecu.last_seen > timeout_s]
