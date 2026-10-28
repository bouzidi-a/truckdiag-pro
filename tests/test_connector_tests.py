import time
from dataclasses import replace

import pytest
from sqlalchemy import select

from app.communication.connectors.simulated_connection import BusFault, SimulatedConnectionState, Wiring
from app.communication.connectors.cable import InterfaceSignal, PinMapping, load_cable_seed
from app.communication.connectors.model import load_connector_seed
from app.communication.frame import CanFrame
from app.communication.interface import BusState
from app.communication.registry import SIMULATOR_KEY, InterfaceRegistry, InterfaceType
from app.communication.simulated import SimulatedInterface
from app.communication.transmit_guard import TransmitLevel
from app.models.connection import ConnectionTest
from app.services.connection import ConnectionManager, ConnectionSetup, ConnectionStateError
from app.services.connector_tests import (
    AutoDetectRefusedError,
    BusVerdict,
    Cause,
    CheckItem,
    ConnectionChecks,
    HIGH_LOW_STEPS,
    PathSegment,
    autodetect_bitrate,
    record_high_low_verification,
    summarize_frames,
)
from app.simulation.vehicle import SimulatedVehicleConfig


def _wait_for(condition, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


def _frame(arbitration_id: int, *, extended: bool = True, error: bool = False) -> CanFrame:
    return CanFrame(
        arbitration_id=arbitration_id,
        is_extended=extended,
        data=b"\x00" if not error else b"",
        timestamp=0.0,
        is_error_frame=error,
    )


def _test_rows(db) -> list[ConnectionTest]:
    with db.session() as session:
        return list(session.scalars(select(ConnectionTest).order_by(ConnectionTest.id)))


def test_presence_statistics_are_deterministic():
    frames = [
        _frame(0x18EEFF00),
        _frame(0x18EEFF00),
        _frame(0x18FECA03),
        _frame(0x123, extended=False),
        _frame(0, extended=False, error=True),
        _frame(0x18EEFFFE),  # 0xFE is the reserved/no-source-address value.
    ]

    stats = summarize_frames(frames, duration_s=2.0)

    assert stats.total_frames == 5
    assert stats.error_frames == 1
    assert stats.frames_per_second == 2.5
    assert stats.unique_ids == 4
    assert stats.unique_source_addresses == 2
    assert stats.source_addresses == (0, 3)


@pytest.mark.parametrize("vehicle_bitrate", [250_000, 500_000])
def test_passive_autodetect_finds_simulated_vehicle(context, vehicle_bitrate):
    registry = InterfaceRegistry()
    registry.register(InterfaceType(
        "probe", "Passive probe",
        lambda: SimulatedInterface(SimulatedVehicleConfig(bitrate=vehicle_bitrate)),
        is_simulation=True,
    ))
    manager = ConnectionManager(context.audit, context.db, context.data_dir, registry=registry)

    result = autodetect_bitrate(manager, "probe", "CAN1", listen_s=0.25)

    assert result.bitrate == vehicle_bitrate
    assert result.tried[-1][0] == vehicle_bitrate
    assert result.tried[-1][1] > 0
    assert not manager.is_connected
    rows = _test_rows(context.db)
    assert [(row.test_type, row.result) for row in rows] == [("bitrate_autodetect", "found")]
    assert rows[0].details["bitrate"] == vehicle_bitrate


def test_autodetect_refuses_interface_without_hardware_listen_only(context):
    class UnsafeProbe(SimulatedInterface):
        @property
        def capabilities(self):
            return replace(super().capabilities, supports_listen_only=False)

    registry = InterfaceRegistry()
    registry.register(InterfaceType("unsafe", "Unsafe probe", UnsafeProbe, is_simulation=True))
    manager = ConnectionManager(context.audit, context.db, context.data_dir, registry=registry)

    with pytest.raises(AutoDetectRefusedError, match="no listen-only mode"):
        autodetect_bitrate(manager, "unsafe", "CAN1", listen_s=0.01)

    assert _test_rows(context.db) == []
    assert context.audit.recent(category="safety")[0].action == "bitrate_autodetect_refused"


def test_autodetect_requires_and_accepts_oem_pin_acknowledgement(context):
    connector = load_connector_seed().connectors[0]
    cable = load_cable_seed().cables[0].model_copy(update={"mapping": (
        PinMapping(vehicle_pin="A", interface_pin="3", signal=InterfaceSignal.GROUND),
        PinMapping(vehicle_pin="H", interface_pin="7", signal=InterfaceSignal.CAN_HIGH),
        PinMapping(vehicle_pin="J", interface_pin="2", signal=InterfaceSignal.CAN_LOW),
    )})
    setup = ConnectionSetup(connector, cable)
    manager = ConnectionManager(context.audit, context.db, context.data_dir)

    with pytest.raises(ConnectionStateError, match="OEM pin verification acknowledgement required"):
        autodetect_bitrate(manager, "simulator", "CAN2", setup, listen_s=0.0)
    refusal = context.audit.recent(category="safety")[0]
    assert refusal.action == "bitrate_autodetect_refused"
    assert refusal.details["error"] == "oem_pin_acknowledgement_required"

    result = autodetect_bitrate(
        manager,
        "simulator",
        "CAN2",
        setup.with_oem_pin_acknowledgement(),
        listen_s=0.0,
        order=(250_000,),
    )
    assert result.bitrate is None


def test_high_low_result_is_persisted_with_all_six_steps(manager, db):
    answers = {step: True for step in HIGH_LOW_STEPS}

    assert record_high_low_verification(manager, answers)

    rows = _test_rows(db)
    assert len(rows) == 1
    assert rows[0].test_type == "can_high_low"
    assert rows[0].result == "passed"
    assert rows[0].details == {"steps": answers}


def test_active_connection_checks_find_ecus_dm1_and_persist(manager, db):
    manager.connect(SIMULATOR_KEY, 250_000)
    assert _wait_for(lambda: manager.discovery and len(manager.discovery.snapshot()) >= 3)
    check = ConnectionChecks(manager, duration_s=0.15)
    check.start()
    time.sleep(0.18)

    result = check.finish()

    assert result.verdict is BusVerdict.ACTIVE
    assert result.passed
    assert result.ecu_count >= 3
    assert result.dm1_count >= 1
    assert all(result.checks.values())
    row = _test_rows(db)[0]
    assert (row.test_type, row.result) == ("connection_checks", "passed")
    assert row.details["verdict"] == "active"


@pytest.mark.parametrize(
    ("state", "expected_verdict", "expected_cause", "expected_segment"),
    [
        (SimulatedConnectionState(wiring=Wiring.SWAPPED), BusVerdict.ERROR_PRONE, Cause.WRONG_BITRATE, PathSegment.CABLE),
        (SimulatedConnectionState(ignition_on=False), BusVerdict.SILENT, Cause.IGNITION_OFF, PathSegment.CONNECTOR),
    ],
)
def test_faulted_connection_checks_report_expected_failure(
    context, state, expected_verdict, expected_cause, expected_segment
):
    manager = context.connection
    manager.simulation = state
    manager.connect(SIMULATOR_KEY, 250_000)
    check = ConnectionChecks(manager, duration_s=0.15)
    check.start()
    time.sleep(0.18)

    result = check.finish()

    assert result.verdict is expected_verdict
    assert not result.passed
    assert result.causes[0] is expected_cause
    assert result.broken_segment is expected_segment
    assert not result.checks[CheckItem.TRAFFIC]


def test_bus_off_connection_checks_fail_and_guard_remains_listen_only(context):
    manager = context.connection
    manager.simulation = SimulatedConnectionState(bus_fault=BusFault.BUS_OFF)
    manager.connect(SIMULATOR_KEY, 250_000)
    assert _wait_for(lambda: manager.interface.bus_state() is BusState.BUS_OFF)
    check = ConnectionChecks(manager, duration_s=0.05)
    check.start()
    time.sleep(0.07)

    result = check.finish()

    assert result.verdict is BusVerdict.ERROR_PRONE
    assert not result.passed
    assert result.broken_segment is PathSegment.CABLE
    assert manager.guard.level is TransmitLevel.LISTEN_ONLY
    assert _test_rows(context.db)[0].result == "failed"
