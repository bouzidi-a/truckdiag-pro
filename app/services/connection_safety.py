"""Connection warning system: one place that turns cable findings, bus states, interface faults and voltage
problems into user warnings (banner, plus a dialog for "danger"), all written to the audit log.

Rules enforced here (CLAUDE.md, spec §11): error-passive or bus-off forces the transmit guard back to listen-only
and the user is told transmissions are stopped; nothing re-arms automatically. An interface electrical fault shows
disconnect guidance (unplug from the truck first, then USB; check cable and pins before reconnecting).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from app.communication.connectors.validation import CableReport, Severity
from app.communication.interface import BusState
from app.communication.transmit_guard import TransmitGuard
from app.services.audit import AuditCategory, AuditService

_BUS_STATE_WARNINGS = {
    BusState.WARNING: ("bus_error_warning", Severity.WARNING, None),
    BusState.PASSIVE: ("bus_error_passive", Severity.DANGER, "guidance.transmissions_stopped"),
    BusState.BUS_OFF: ("bus_off", Severity.DANGER, "guidance.transmissions_stopped"),
}
_VOLTAGE_SEVERITY = {
    "voltage_low": Severity.WARNING,
    "voltage_critical": Severity.DANGER,
    "voltage_high": Severity.WARNING,
    "voltage_unstable": Severity.WARNING,
}


@dataclass(frozen=True)
class SafetyWarning:
    code: str
    severity: Severity
    message_key: str
    params: dict[str, Any] = field(default_factory=dict)
    guidance_key: str | None = None


class ConnectionSafety:
    def __init__(self, audit: AuditService, guard: TransmitGuard | None = None) -> None:
        self._audit = audit
        self._guard = guard
        self._active: dict[str, SafetyWarning] = {}
        self.new_dangers: list[SafetyWarning] = []

    @property
    def active(self) -> list[SafetyWarning]:
        return sorted(self._active.values(), key=lambda w: (-w.severity, w.code))

    def evaluate(
        self,
        *,
        cable_report: CableReport | None = None,
        bus_state: BusState | None = None,
        electrical_fault: bool = False,
        voltage_codes: Iterable[str] = (),
        hardware_listen_only: bool | None = None,
    ) -> list[SafetyWarning]:
        """Current warnings. New ones are audited; new "danger" ones are also put in ``new_dangers``."""
        warnings: list[SafetyWarning] = []
        if cable_report is not None:
            for finding in cable_report.findings:
                if finding.severity >= Severity.WARNING:
                    warnings.append(
                        SafetyWarning(f"cable.{finding.code}", finding.severity, finding.message_key, finding.params)
                    )
        if bus_state in _BUS_STATE_WARNINGS:
            code, severity, guidance = _BUS_STATE_WARNINGS[bus_state]
            warnings.append(SafetyWarning(code, severity, f"safety.{code}", guidance_key=guidance))
            if severity is Severity.DANGER and self._guard is not None:
                self._guard.on_bus_state(bus_state)
        if electrical_fault:
            warnings.append(
                SafetyWarning("electrical_fault", Severity.DANGER, "safety.electrical_fault", guidance_key="guidance.disconnect")
            )
        for code in voltage_codes:
            warnings.append(SafetyWarning(code, _VOLTAGE_SEVERITY[code], f"safety.{code}"))
        if hardware_listen_only is False:  # stage 07: a real adapter that cannot enforce listen-only itself
            warnings.append(SafetyWarning("no_hardware_listen_only", Severity.WARNING, "safety.no_hardware_listen_only"))

        current = {w.code: w for w in warnings}
        self.new_dangers = []
        for code in sorted(current.keys() - self._active.keys()):
            warning = current[code]
            self._audit.record(
                AuditCategory.SAFETY,
                "connection_warning_raised",
                {"code": code, "severity": warning.severity.name.lower(), "params": warning.params},
            )
            if warning.severity is Severity.DANGER:
                self.new_dangers.append(warning)
        for code in sorted(self._active.keys() - current.keys()):
            self._audit.record(AuditCategory.SAFETY, "connection_warning_cleared", {"code": code})
        self._active = current
        return self.active

    def acknowledge(self, code: str, details: dict[str, Any] | None = None) -> None:
        """The user confirmed they read a warning (e.g. "verified with the OEM wiring diagram")."""
        self._audit.record(AuditCategory.USER_ACTION, "warning_acknowledged", {"code": code, **(details or {})})

    def reset(self) -> None:
        """Forget active warnings (new connection). Nothing is audited: the next ``evaluate`` starts afresh."""
        self._active = {}
        self.new_dangers = []
