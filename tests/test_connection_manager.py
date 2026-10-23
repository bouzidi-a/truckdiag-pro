import time

import pytest
from sqlalchemy import select

from app.communication.can_frame_listener import ListenerState
from app.communication.interface import BusState, InterfaceError
from app.communication.raw_logger import read_log
from app.communication.registry import SIMULATOR_KEY, InterfaceRegistry, InterfaceType
from app.communication.simulated import SimulatedInterface
from app.communication.transmit_guard import TransmitLevel
from app.models import CanLog
from app.services.audit import AuditCategory
from app.services.connection import ConnectionManager, ConnectionStateError
from app.simulation.vehicle import SimulatedVehicleConfig


def wait_for(condition, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


def actions(audit, category=AuditCategory.CONNECTION):
    return [e.action for e in reversed(audit.recent(category=category))]


def test_connect_disconnect_audited(manager, audit):
    info = manager.connect(SIMULATOR_KEY, 250_000)
    assert info.is_simulation and info.bitrate == 250_000 and info.channel == "CAN1"
    assert manager.guard.level is TransmitLevel.LISTEN_ONLY
    assert wait_for(lambda: manager.listener.statistics().total_frames > 10)
    with pytest.raises(ConnectionStateError):
        manager.connect(SIMULATOR_KEY, 250_000)
    manager.disconnect()
    assert not manager.is_connected
    assert actions(audit) == ["connected", "disconnected"]
    connected = audit.recent(category="connection")[-1]
    assert connected.details["simulation"] is True
    assert connected.details["transmit_level"] == "listen_only"
    assert audit.recent(category="connection")[0].details["frames"] > 10


def test_bitrate_change_audited(manager, audit):
    manager.connect(SIMULATOR_KEY, 250_000)
    info = manager.change_bitrate(500_000)
    assert info.bitrate == 500_000
    assert actions(audit) == ["connected", "bitrate_changed", "disconnected", "connected"]
    change = [e for e in audit.recent(category="connection") if e.action == "bitrate_changed"][0]
    assert change.details == {"interface": SIMULATOR_KEY, "old": 250_000, "new": 500_000}


def test_connect_failure_audited(context, audit):
    class Broken(SimulatedInterface):
        def _open(self, bitrate, channel):
            raise InterfaceError("driver missing")

    registry = InterfaceRegistry()
    registry.register(InterfaceType("broken", "Broken", Broken, is_simulation=True))
    manager = ConnectionManager(audit, context.db, context.data_dir, registry=registry)
    with pytest.raises(InterfaceError):
        manager.connect("broken", 250_000)
    assert not manager.is_connected
    assert actions(audit) == ["connect_failed"]


def test_recording_writes_blf_and_db_row(manager, db, audit):
    manager.connect(SIMULATOR_KEY, 250_000)
    path = manager.start_recording()
    with pytest.raises(ConnectionStateError):
        manager.start_recording()
    assert wait_for(lambda: manager._recorder.frame_count > 50)
    result = manager.stop_recording()
    messages = read_log(path)
    assert result.path == path and path.suffix == ".blf"
    assert len(messages) == result.frame_count > 50
    assert messages[0].is_extended_id
    with db.session() as session:
        row = session.scalars(select(CanLog)).one()
        assert row.frame_count == result.frame_count and row.ended_at is not None
        assert row.bitrate == 250_000 and row.file_path == str(path)
    assert actions(audit, AuditCategory.USER_ACTION) == ["recording_started", "recording_stopped"]


def test_disconnect_stops_recording(manager):
    manager.connect(SIMULATOR_KEY, 250_000)
    manager.start_recording()
    manager.disconnect()
    assert not manager.is_recording


def test_recording_needs_connection(manager):
    with pytest.raises(ConnectionStateError):
        manager.start_recording()
    with pytest.raises(ConnectionStateError):
        manager.stop_recording()
    with pytest.raises(ConnectionStateError):
        manager.change_bitrate(500_000)


def test_link_loss_reconnects_and_is_audited(context, audit):
    manager = ConnectionManager(
        audit, context.db, context.data_dir, listener_options={"reconnect_delays_s": (0.05,)}
    )
    try:
        manager.connect(SIMULATOR_KEY, 250_000)
        manager.interface.simulate_link_loss(failed_reconnects=1)
        assert wait_for(lambda: "bus_reconnected" in actions(audit))
        assert manager.listener.state is ListenerState.RUNNING
        assert manager.guard.level is TransmitLevel.LISTEN_ONLY
        seen = actions(audit)
        assert seen.index("bus_link_lost") < seen.index("bus_reconnect_failed") < seen.index("bus_reconnected")
        before = manager.listener.statistics().total_frames
        assert wait_for(lambda: manager.listener.statistics().total_frames > before + 10)
    finally:
        manager.disconnect()


def test_bus_off_is_audited_and_guard_stays_listen_only(manager, audit):
    manager.connect(SIMULATOR_KEY, 250_000)
    manager.interface.set_bus_state(BusState.BUS_OFF)
    assert wait_for(lambda: "bus_bus_state_changed" in actions(audit))
    change = [e for e in audit.recent(category="connection") if e.action == "bus_bus_state_changed"][0]
    assert change.details == {"old": "active", "new": "bus_off"}
    assert manager.guard.level is TransmitLevel.LISTEN_ONLY


def test_wrong_bitrate_shows_error_frames(context, audit):
    registry = InterfaceRegistry()
    registry.register(
        InterfaceType("sim500", "Sim 500k", lambda: SimulatedInterface(SimulatedVehicleConfig(bitrate=500_000)), True)
    )
    manager = ConnectionManager(audit, context.db, context.data_dir, registry=registry)
    try:
        manager.connect("sim500", 250_000)
        assert wait_for(lambda: manager.listener.statistics().error_frames > 0)
        assert manager.listener.statistics().unique_ids == 0
    finally:
        manager.disconnect()
