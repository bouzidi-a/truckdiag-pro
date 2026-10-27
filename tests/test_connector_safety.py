import pytest

from app.communication.connectors.cable import InterfaceSignal, PinMapping
from app.communication.connectors.simulated_connection import (
    BusFault,
    SimulatedConnectionState,
    Wiring,
    VoltageSource,
    bus_state_after,
)
from app.communication.connectors.cable import load_cable_seed
from app.communication.connectors.model import load_connector_seed
from app.communication.connectors.validation import validate_cable
from app.communication.interface import BusState
from app.communication.registry import InterfaceRegistry, InterfaceType
from app.communication.simulated import SimulatedInterface
from app.core.config import VoltageThresholds
from app.services.audit import AuditCategory
from app.services.connection import ConnectionManager, ConnectionSetup, ConnectionStateError
from app.services.connection_safety import ConnectionSafety
from app.services.connector_tests import (
    BusVerdict,
    Cause,
    PresenceStats,
    assess_voltage,
    classify_bus,
    likely_causes,
)
from app.simulation.vehicle import SimulatedVehicleConfig


def test_simulated_physical_faults_change_bus_behaviour():
    base = SimulatedVehicleConfig()
    good = SimulatedConnectionState()
    assert good.vehicle_config(base, "CAN1").ignition_on
    assert bus_state_after(good, 2.0, good.vehicle_config(base, "CAN1"), 250_000)[0] is BusState.ACTIVE

    wrong_bitrate = good.vehicle_config(base, "CAN1")
    assert bus_state_after(good, 2.0, wrong_bitrate, 500_000)[0] is BusState.WARNING
    assert not good.with_changes(ignition_on=False).vehicle_config(base, "CAN1").ignition_on
    assert not good.with_changes(wiring=Wiring.OPEN).vehicle_config(base, "CAN1").ignition_on
    assert good.with_changes(wiring=Wiring.SWAPPED).vehicle_config(base, "CAN1").lines_swapped

    bus_off = good.with_changes(bus_fault=BusFault.BUS_OFF)
    config = bus_off.vehicle_config(base, "CAN1")
    assert bus_state_after(bus_off, 0.1, config, 250_000)[0] is BusState.PASSIVE
    assert bus_state_after(bus_off, 2.0, config, 250_000)[0] is BusState.BUS_OFF


def test_voltage_thresholds_and_deterministic_source():
    thresholds = VoltageThresholds()
    assert assess_voltage([(0.0, 21.9)], thresholds).codes == ("voltage_critical",)
    assert assess_voltage([(0.0, 23.9)], thresholds).codes == ("voltage_low",)
    assert assess_voltage([(0.0, 30.1)], thresholds).codes == ("voltage_high",)
    assert "voltage_unstable" in assess_voltage([(0.0, 24.0), (5.0, 25.1)], thresholds).codes
    source_a = VoltageSource(SimulatedConnectionState(seed=12))
    source_b = VoltageSource(SimulatedConnectionState(seed=12))
    assert [source_a.read() for _ in range(4)] == [source_b.read() for _ in range(4)]


def test_bus_verdicts_and_wrong_bitrate_guidance_order():
    silent = PresenceStats(10.0, 0, 0, 0, 0, ())
    errors = PresenceStats(10.0, 0, 10, 0, 0, ())
    active = PresenceStats(10.0, 100, 0, 5, 3, (0, 3, 11))
    assert classify_bus(silent) is BusVerdict.SILENT
    assert classify_bus(errors) is BusVerdict.ERROR_PRONE
    assert likely_causes(errors, BusVerdict.ERROR_PRONE)[0] is Cause.WRONG_BITRATE
    assert classify_bus(active) is BusVerdict.ACTIVE
    assert classify_bus(active, bus_load_percent=81.0) is BusVerdict.OVERLOADED
    assert classify_bus(active, BusState.BUS_OFF) is BusVerdict.ERROR_PRONE


def test_connection_safety_audits_new_and_cleared_warnings(audit):
    safety = ConnectionSafety(audit)
    warnings = safety.evaluate(bus_state=BusState.BUS_OFF, electrical_fault=True, voltage_codes=("voltage_low",))
    assert {warning.code for warning in warnings} == {"bus_off", "electrical_fault", "voltage_low"}
    assert {warning.code for warning in safety.new_dangers} == {"bus_off", "electrical_fault"}
    safety.evaluate()
    assert safety.active == []


def test_connection_safety_stops_guard_and_records_acknowledgement(audit):
    class GuardSpy:
        def __init__(self):
            self.states = []

        def on_bus_state(self, state):
            self.states.append(state)

    guard = GuardSpy()
    safety = ConnectionSafety(audit, guard)  # type: ignore[arg-type]
    cable_report = validate_cable(load_cable_seed().cables[0], load_connector_seed().connectors[0])
    warnings = safety.evaluate(cable_report=cable_report, bus_state=BusState.PASSIVE)
    assert guard.states == [BusState.PASSIVE]
    assert any(warning.code == "cable.power_pin_needs_check" for warning in warnings)
    safety.acknowledge("oem_pin_used", {"connector": "deutsch_9_pin_type_1"})
    safety.reset()
    assert safety.active == []
    assert safety.new_dangers == []


def test_connection_manager_rejects_unsafe_cable_before_interface_connect(context, audit):
    class TrackingInterface(SimulatedInterface):
        connect_calls = 0

        def connect(self, bitrate: int, channel: str = "CAN1") -> None:
            type(self).connect_calls += 1
            super().connect(bitrate, channel)

    connector = load_connector_seed().connectors[0]
    cable = load_cable_seed().cables[0]
    swapped_mapping = tuple(
        mapping.model_copy(
            update={
                "signal": (
                    InterfaceSignal.CAN_LOW
                    if mapping.signal is InterfaceSignal.CAN_HIGH
                    else InterfaceSignal.CAN_HIGH
                )
            }
        )
        if mapping.signal in (InterfaceSignal.CAN_HIGH, InterfaceSignal.CAN_LOW)
        else mapping
        for mapping in cable.mapping
    )
    unsafe_cable = cable.model_copy(update={"mapping": swapped_mapping})
    registry = InterfaceRegistry()
    registry.register(InterfaceType("tracking", "Tracking", TrackingInterface, is_simulation=True))
    manager = ConnectionManager(audit, context.db, context.data_dir, registry=registry)

    with pytest.raises(ConnectionStateError, match="Unsafe cable mapping"):
        manager.connect("tracking", 250_000, setup=ConnectionSetup(connector, unsafe_cable))

    assert TrackingInterface.connect_calls == 0
    assert not manager.is_connected
    failure = audit.recent(category=AuditCategory.CONNECTION)[0]
    assert failure.action == "connect_failed"
    assert failure.details["error"] == "unsafe_cable_mapping"
    assert "can_swapped" in failure.details["cable_findings"]


def test_connection_manager_allows_safe_cable_mapping(context, audit):
    connector = load_connector_seed().connectors[0]
    cable = load_cable_seed().cables[0]
    manager = ConnectionManager(audit, context.db, context.data_dir)

    try:
        info = manager.connect(
            "simulator",
            250_000,
            start_thread=False,
            setup=ConnectionSetup(connector, cable),
        )
        assert info.is_simulation
        assert manager.is_connected
        assert manager.cable_report is not None and manager.cable_report.valid
    finally:
        manager.disconnect()


def _oem_can2_cable():
    cable = load_cable_seed().cables[0]
    return cable.model_copy(update={"mapping": (
        PinMapping(vehicle_pin="A", interface_pin="3", signal=InterfaceSignal.GROUND),
        PinMapping(vehicle_pin="H", interface_pin="7", signal=InterfaceSignal.CAN_HIGH),
        PinMapping(vehicle_pin="J", interface_pin="2", signal=InterfaceSignal.CAN_LOW),
    )})


def test_connection_manager_requires_explicit_oem_pin_acknowledgement(context, audit):
    connector = load_connector_seed().connectors[0]
    setup = ConnectionSetup(connector, _oem_can2_cable())
    manager = ConnectionManager(audit, context.db, context.data_dir)

    with pytest.raises(ConnectionStateError, match="OEM pin verification acknowledgement required"):
        manager.connect("simulator", 250_000, channel="CAN2", start_thread=False, setup=setup)

    assert not manager.is_connected
    refusal = audit.recent(category=AuditCategory.SAFETY)[0]
    assert refusal.action == "connect_refused"
    assert refusal.details["error"] == "oem_pin_acknowledgement_required"


def test_connection_manager_accepts_immutable_oem_pin_acknowledgement(context, audit):
    connector = load_connector_seed().connectors[0]
    setup = ConnectionSetup(connector, _oem_can2_cable()).with_oem_pin_acknowledgement()
    manager = ConnectionManager(audit, context.db, context.data_dir)

    try:
        manager.connect("simulator", 250_000, channel="CAN2", start_thread=False, setup=setup)
        assert manager.is_connected
        assert manager.setup is not None and manager.setup.oem_pin_acknowledged
        connected = next(entry for entry in audit.recent(category=AuditCategory.CONNECTION)
                         if entry.action == "connected")
        assert connected.details["oem_pin_acknowledged"] is True
    finally:
        manager.disconnect()
