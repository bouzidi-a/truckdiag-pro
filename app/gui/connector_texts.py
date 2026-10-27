"""User-visible texts and colours for connectors, pins, cables and findings (all through the language files)."""

from __future__ import annotations

from app.communication.connectors.cable import AdapterCable, InterfaceSignal
from app.communication.connectors.model import ConnectorPin, DiagnosticConnector, SignalClass
from app.communication.connectors.validation import Finding, Severity
from app.i18n import tr, tr_or
from app.services.connection_safety import SafetyWarning

SEVERITY_COLORS = {Severity.INFO: "#1f6fc4", Severity.WARNING: "#b54708", Severity.DANGER: "#b42318"}
OK_COLOR = "#067647"

SIGNAL_COLORS = {
    SignalClass.BATTERY_NEGATIVE: "#374151",
    SignalClass.BATTERY_POSITIVE: "#dc2626",
    SignalClass.CAN_HIGH: "#d97706",
    SignalClass.CAN_LOW: "#16a34a",
    SignalClass.SHIELD: "#9ca3af",
    SignalClass.J1708_POS: "#2563eb",
    SignalClass.J1708_NEG: "#60a5fa",
    SignalClass.OEM_DEFINED: "#9333ea",
    SignalClass.UNUSED: "#d1d5db",
}


def connector_name(connector: DiagnosticConnector) -> str:
    return tr_or(f"connector.{connector.connector_id}", connector.connector_name)


def connector_summary(connector: DiagnosticConnector) -> str:
    parts = [tr("connector.standard", standard=connector.connector_standard)]
    if connector.connector_color:
        parts.append(tr("connector.color", color=tr(f"color.{connector.connector_color}")))
    if connector.typical_bitrate:
        parts.append(tr("connector.typical_speed", kbit=connector.typical_bitrate // 1000))
    if connector.number_of_pins:
        parts.append(tr("connector.pins", count=connector.number_of_pins))
    return " · ".join(parts)


def cable_name(cable: AdapterCable) -> str:
    if cable.user_defined:
        return cable.name
    return tr_or(f"cable.{cable.cable_id}", cable.name)


def cable_notes(cable: AdapterCable) -> str:
    if cable.notes_key:
        return tr(cable.notes_key)
    return cable.notes


def pin_function(pin: ConnectorPin) -> str:
    return tr(f"pin_function.{pin.function_key}")


def signal_class_name(signal: SignalClass) -> str:
    return tr(f"signal_class.{signal.value}")


def interface_signal_name(signal: InterfaceSignal) -> str:
    return tr(f"interface_signal.{signal.value}")


def verification_text(pin: ConnectorPin) -> str:
    return tr("verification.requires_oem") if pin.needs_oem_verification else tr("verification.standard")


def finding_text(finding: Finding) -> str:
    return tr(finding.message_key, **finding.params)


def warning_text(warning: SafetyWarning) -> str:
    text = tr(warning.message_key, **warning.params)
    if warning.guidance_key:
        text += " " + tr(warning.guidance_key)
    return text


def severity_name(severity: Severity) -> str:
    return tr(f"severity.{severity.name.lower()}")


def bitrate_text(bitrate: int) -> str:
    return tr("unit.kbit_s", value=bitrate // 1000) if bitrate < 1_000_000 else tr("unit.mbit_s", value=bitrate // 1_000_000)
