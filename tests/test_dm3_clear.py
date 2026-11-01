"""DM3 (clear previously active faults) — simulator-only safety path (owner decision D9, 2026-10-30)."""

from dataclasses import replace

import pytest

from app.communication.connectors.simulated_connection import SimulatedConnectionState
from app.communication.interface import BusState
from app.communication.registry import InterfaceRegistry, InterfaceType
from app.communication.simulated import SimulatedInterface
from app.communication.transmit_guard import TransmitLevel
from app.core.config import Language, VoltageThresholds
from app.services.connection import ConnectionManager
from app.services.dm3_clear import CONFIRMATIONS, Dm3ClearService, Dm3RefusedError
from app.services.ecu_discovery import EcuInfo
from app.services.scan_snapshots import ScanSnapshotService

ENGINE = 0x00
WORD = CONFIRMATIONS[Language.EN]


def _ecu(address: int) -> EcuInfo:
    return EcuInfo(address, None, None, {}, 1, 0.0, 0.0, None, None)


@pytest.fixture
def snapshots(db, audit):
    return ScanSnapshotService(db, audit)


@pytest.fixture
def service(manager, snapshots, audit):
    return Dm3ClearService(manager, snapshots, audit, VoltageThresholds())


def _connect(manager, state=None):
    manager.simulation = state
    manager.connect("simulator", 250_000, start_thread=False)
    return manager.info.connection_id


def _snapshot(snapshots, connection_id, addresses=(ENGINE, 0x03, 0x0B)):
    return snapshots.save([_ecu(a) for a in addresses], connection_id=connection_id)


def _refused(audit):
    return [e.details["reason"] for e in audit.recent(category="safety") if e.action == "dm3_refused"]


def _token(service, snapshot, address=ENGINE, **kwargs):
    options = {"language": Language.EN, "confirmation": WORD} | kwargs
    return service.issue_token(snapshot_id=snapshot.id, source_address=address, **options)


def test_refused_when_not_connected(service, audit):
    with pytest.raises(Dm3RefusedError, match="not_connected"):
        service.issue_token(snapshot_id=1, source_address=ENGINE, language="en", confirmation=WORD)
    assert _refused(audit) == ["not_connected"]


def test_refused_on_a_real_interface(db, audit, data_dir, snapshots):
    class RealLike(SimulatedInterface):
        is_simulation = False

    registry = InterfaceRegistry()
    registry.register(InterfaceType("real", "Real-like", RealLike))
    manager = ConnectionManager(audit, db, data_dir, registry=registry)
    manager.connect("real", 250_000, start_thread=False)
    try:
        snapshot = _snapshot(snapshots, manager.info.connection_id)
        service = Dm3ClearService(manager, snapshots, audit, VoltageThresholds())
        with pytest.raises(Dm3RefusedError, match="simulation_only"):
            _token(service, snapshot)
    finally:
        manager.disconnect()


def test_refused_without_snapshot_of_this_connection(manager, service, snapshots, audit):
    other = _snapshot(snapshots, "another-connection")
    _connect(manager)
    with pytest.raises(Dm3RefusedError, match="current_connection_snapshot_required"):
        _token(service, other)
    with pytest.raises(Dm3RefusedError, match="current_connection_snapshot_required"):
        service.issue_token(snapshot_id=999, source_address=ENGINE, language="en", confirmation=WORD)
    assert _refused(audit) == ["current_connection_snapshot_required"] * 2


def test_refused_for_ecu_not_in_snapshot(manager, service, snapshots):
    snapshot = _snapshot(snapshots, _connect(manager))
    with pytest.raises(Dm3RefusedError, match="selected_ecu_not_in_snapshot"):
        _token(service, snapshot, address=0x77)


def test_refused_when_bus_not_stable(manager, service, snapshots):
    snapshot = _snapshot(snapshots, _connect(manager))
    manager.interface.set_bus_state(BusState.WARNING)
    with pytest.raises(Dm3RefusedError, match="bus_not_active"):
        _token(service, snapshot)


def test_refused_with_unknown_or_low_voltage(manager, service, snapshots, monkeypatch):
    snapshot = _snapshot(snapshots, _connect(manager))
    monkeypatch.setattr(manager.interface, "read_voltage", lambda: None)
    with pytest.raises(Dm3RefusedError, match="voltage_unknown"):
        _token(service, snapshot)
    manager.disconnect()
    snapshot = _snapshot(snapshots, _connect(manager, SimulatedConnectionState(battery_voltage=20.0)))
    with pytest.raises(Dm3RefusedError, match="voltage_critical"):
        _token(service, snapshot)


def test_refused_without_exact_confirmation(manager, service, snapshots):
    snapshot = _snapshot(snapshots, _connect(manager))
    with pytest.raises(Dm3RefusedError, match="confirmation_mismatch"):
        _token(service, snapshot, confirmation="clear previous faults")
    with pytest.raises(Dm3RefusedError, match="confirmation_mismatch"):
        _token(service, snapshot, language=Language.FR, confirmation=WORD)  # French needs the French word
    with pytest.raises(Dm3RefusedError, match="unsupported_language"):
        _token(service, snapshot, language="de")


def test_success_clears_dm2_once_and_is_audited(manager, service, snapshots, audit):
    snapshot = _snapshot(snapshots, _connect(manager))
    token = _token(service, snapshot)
    outcome = service.clear(token.value)
    assert outcome.source_address == ENGINE
    assert outcome.before == ((636, 2, 5, 0),)  # the simulated engine's previously active code
    assert outcome.after == ()
    assert manager.guard.level is TransmitLevel.LISTEN_ONLY  # nothing armed for real buses
    with pytest.raises(Dm3RefusedError, match="invalid_or_used_token"):
        service.clear(token.value)  # single use
    commands = {e.action: e.details for e in audit.recent(category="command")}
    assert commands["dm3_token_issued"]["snapshot_id"] == snapshot.id
    done = commands["dm3_simulated_clear_completed"]
    assert done["before"] == [[636, 2, 5, 0]] and done["after"] == []
    assert done["connection_id"] == manager.info.connection_id
    assert WORD not in str(audit.recent(category="command"))  # the confirmation word is never stored


def test_french_confirmation_word(manager, service, snapshots):
    snapshot = _snapshot(snapshots, _connect(manager))
    token = _token(service, snapshot, language="fr", confirmation=CONFIRMATIONS[Language.FR])
    assert service.clear(token.value).before


def test_clear_rechecks_connection_bus_and_voltage(manager, service, snapshots, monkeypatch):
    connection_id = _connect(manager)
    snapshot = _snapshot(snapshots, connection_id, (ENGINE, 0x55))

    token = _token(service, snapshot)
    manager.disconnect()
    _connect(manager)
    with pytest.raises(Dm3RefusedError, match="connection_changed"):
        service.clear(token.value)

    snapshot = _snapshot(snapshots, manager.info.connection_id, (ENGINE, 0x55))
    token = _token(service, snapshot)
    real_info = manager.info
    manager.info = replace(real_info, is_simulation=False)
    with pytest.raises(Dm3RefusedError, match="simulation_only"):
        service.clear(token.value)
    manager.info = real_info

    token = _token(service, snapshot)
    manager.interface.set_bus_state(BusState.BUS_OFF)
    with pytest.raises(Dm3RefusedError, match="bus_not_active"):
        service.clear(token.value)
    manager.interface.set_bus_state(BusState.ACTIVE)

    token = _token(service, snapshot)
    monkeypatch.setattr(manager.interface, "read_voltage", lambda: 12.0)
    with pytest.raises(Dm3RefusedError, match="voltage_not_safe"):
        service.clear(token.value)
    monkeypatch.undo()

    token = _token(service, snapshot, address=0x55)  # in the scan, but no such simulated ECU
    with pytest.raises(Dm3RefusedError, match="selected_ecu_not_found"):
        service.clear(token.value)


def test_no_global_clear(manager, service, snapshots):
    snapshot = _snapshot(snapshots, _connect(manager))
    with pytest.raises(Dm3RefusedError, match="selected_ecu_not_in_snapshot"):
        _token(service, snapshot, address=0xFF)
