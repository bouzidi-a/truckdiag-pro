"""Adapter-cable mapping validation: pure functions, no I/O.

A cable is *valid for J1939 on a channel* only if the channel's CAN High goes to an interface CAN High, its
CAN Low to an interface CAN Low, ground (pin A on the 9-pin) is mapped, and no "danger" finding exists.
Every finding has a severity and a translation key (``finding.<code>``) with parameters; the GUI and
``app.services.connection_safety`` turn them into plain-language messages.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from app.communication.connectors.cable import AdapterCable, InterfaceSignal
from app.communication.connectors.model import (
    BATTERY_SIGNALS,
    CAN_SIGNALS,
    DiagnosticConnector,
    SignalClass,
)

_CAN_TO_INTERFACE = {SignalClass.CAN_HIGH: InterfaceSignal.CAN_HIGH, SignalClass.CAN_LOW: InterfaceSignal.CAN_LOW}
_INTERFACE_CAN = (InterfaceSignal.CAN_HIGH, InterfaceSignal.CAN_LOW)
_INTERFACE_SUPPLY = (InterfaceSignal.GROUND, InterfaceSignal.POWER_INPUT)


class Severity(IntEnum):
    INFO = 0
    WARNING = 1
    DANGER = 2


@dataclass(frozen=True)
class Finding:
    code: str
    severity: Severity
    params: dict[str, Any] = field(default_factory=dict)
    pins: tuple[str, ...] = ()  # vehicle pins concerned (for the per-row badges)
    #: The user must tick "I have verified this with the OEM wiring diagram" before using the cable.
    requires_acknowledgement: bool = False

    @property
    def message_key(self) -> str:
        return f"finding.{self.code}"


@dataclass(frozen=True)
class CableReport:
    channel: str
    findings: tuple[Finding, ...]
    valid: bool
    #: True if the channel's CAN High and CAN Low arrive crossed at the interface (simulation uses this).
    can_swapped: bool

    @property
    def has_danger(self) -> bool:
        return any(f.severity is Severity.DANGER for f in self.findings)

    @property
    def requires_acknowledgement(self) -> bool:
        return any(f.requires_acknowledgement for f in self.findings)

    def severity_for_pin(self, pin: str) -> Severity | None:
        levels = [f.severity for f in self.findings if pin in f.pins]
        return max(levels) if levels else None


def validate_cable(
    cable: AdapterCable,
    connector: DiagnosticConnector,
    channel: str = "CAN1",
    *,
    interface_accepts_24v: bool = False,
) -> CableReport:
    """Check ``cable`` on ``connector`` for J1939 on ``channel``."""
    findings: list[Finding] = []
    add = findings.append

    if not connector.is_supported:
        add(Finding("connector_not_supported", Severity.DANGER, {"connector": connector.connector_id}))
    if not cable.fits(connector.connector_id):
        add(Finding("cable_not_for_connector", Severity.WARNING, {"connector": connector.connector_id}))

    vehicle_counts = Counter(m.vehicle_pin for m in cable.mapping)
    interface_counts = Counter(m.interface_pin for m in cable.mapping)
    for pin, count in sorted(vehicle_counts.items()):
        if count > 1:
            add(Finding("duplicate_vehicle_pin", Severity.DANGER, {"pin": pin}, (pin,)))
    for interface_pin, count in sorted(interface_counts.items()):
        if count > 1:
            pins = tuple(sorted(m.vehicle_pin for m in cable.mapping if m.interface_pin == interface_pin))
            add(Finding("duplicate_interface_pin", Severity.DANGER, {"interface_pin": interface_pin}, pins))

    ground_mapped = False
    power_pin_mapped = False
    swapped_signals: set[SignalClass] = set()
    for m in cable.mapping:
        pin = connector.pin(m.vehicle_pin)
        params = {"pin": m.vehicle_pin, "interface_pin": m.interface_pin}
        if pin is None:
            add(Finding("unknown_vehicle_pin", Severity.DANGER, params, (m.vehicle_pin,)))
            continue
        if pin.needs_oem_verification:
            add(Finding("oem_pin_used", Severity.WARNING, params, (pin.pin,), requires_acknowledgement=True))
        cls, signal = pin.signal_class, m.signal
        can = pin.can_signal
        if cls in BATTERY_SIGNALS and signal in _INTERFACE_CAN:
            add(Finding("can_on_battery_pin", Severity.DANGER, params, (pin.pin,)))
        elif can is not None and signal in _INTERFACE_SUPPLY:
            add(Finding("can_on_battery_pin", Severity.DANGER, params, (pin.pin,)))
        elif can is not None and signal in _INTERFACE_CAN and signal is not _CAN_TO_INTERFACE[can]:
            add(Finding("can_swapped", Severity.DANGER, params, (pin.pin,)))
            if pin.channel == channel:
                swapped_signals.add(can)
        elif cls is SignalClass.BATTERY_POSITIVE and signal is not InterfaceSignal.POWER_INPUT:
            add(Finding("battery_positive_misrouted", Severity.DANGER, params, (pin.pin,)))
        elif cls is SignalClass.BATTERY_NEGATIVE and signal not in (InterfaceSignal.GROUND, InterfaceSignal.SHIELD):
            add(Finding("battery_negative_misrouted", Severity.DANGER, params, (pin.pin,)))
        elif cls is SignalClass.SHIELD and signal in (*_INTERFACE_CAN, InterfaceSignal.POWER_INPUT):
            add(Finding("shield_on_signal", Severity.WARNING, params, (pin.pin,)))
        elif can is not None and signal is InterfaceSignal.SHIELD:
            add(Finding("shield_on_signal", Severity.WARNING, params, (pin.pin,)))
        elif cls in (SignalClass.J1708_POS, SignalClass.J1708_NEG):
            add(Finding("j1708_not_used", Severity.INFO, params, (pin.pin,)))

        if cls is SignalClass.BATTERY_NEGATIVE and signal is InterfaceSignal.GROUND:
            ground_mapped = True
        if cls is SignalClass.BATTERY_POSITIVE and signal is InterfaceSignal.POWER_INPUT:
            power_pin_mapped = True
            if not cable.supplies_interface_power:
                add(Finding("power_pin_needs_check", Severity.WARNING, params, (pin.pin,)))

    # D20: powering the interface from the truck's battery pin.
    if cable.supplies_interface_power:
        if not power_pin_mapped:
            add(Finding("power_flag_without_pin", Severity.WARNING))
        elif interface_accepts_24v:
            add(Finding("power_permitted", Severity.INFO))
        else:
            add(Finding("power_not_permitted", Severity.DANGER))

    if not ground_mapped:
        add(Finding("missing_ground", Severity.WARNING))

    can_pins = connector.can_pins(channel)
    correct = 0
    for can_signal in CAN_SIGNALS:
        pin = can_pins.get(can_signal)
        if pin is None:
            add(Finding("channel_not_on_connector", Severity.WARNING, {"channel": channel}))
            continue
        if pin.needs_oem_verification and pin.channel == channel and can_signal is SignalClass.CAN_HIGH:
            add(Finding("channel_oem_defined", Severity.WARNING, {"channel": channel}, requires_acknowledgement=True))
        mapped = [m for m in cable.mapping if m.vehicle_pin == pin.pin]
        if any(m.signal is _CAN_TO_INTERFACE[can_signal] for m in mapped):
            correct += 1
        elif can_signal not in swapped_signals:
            add(Finding("can_missing", Severity.WARNING, {"pin": pin.pin, "channel": channel}, (pin.pin,)))

    findings = _unique(findings)
    has_danger = any(f.severity is Severity.DANGER for f in findings)
    valid = correct == len(CAN_SIGNALS) and ground_mapped and not has_danger
    return CableReport(channel, tuple(findings), valid, can_swapped=swapped_signals == set(CAN_SIGNALS))


def _unique(findings: list[Finding]) -> list[Finding]:
    seen: set[tuple[str, tuple[str, ...]]] = set()
    result = []
    for finding in findings:
        key = (finding.code, finding.pins)
        if key not in seen:
            seen.add(key)
            result.append(finding)
    return result
