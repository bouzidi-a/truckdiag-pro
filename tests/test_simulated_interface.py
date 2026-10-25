import time

import pytest

from app.communication.interface import SUPPORTED_BITRATES, BusState, InterfaceError, InterfaceLostError
from app.communication.registry import SIMULATOR_KEY, InterfaceRegistry, InterfaceType, default_registry
from app.communication.simulated import SimulatedInterface
from app.simulation.vehicle import SimulatedVehicle, SimulatedVehicleConfig


def _collect(interface, seconds=0.3):
    frames, end = [], time.monotonic() + seconds
    while time.monotonic() < end:
        frame = interface.receive(0.05)
        if frame is not None:
            frames.append(frame)
    return frames


@pytest.mark.parametrize("bitrate", SUPPORTED_BITRATES)
def test_connect_at_each_bitrate_receives_frames(bitrate):
    interface = SimulatedInterface(SimulatedVehicleConfig(bitrate=bitrate))
    interface.connect(bitrate)
    try:
        assert interface.is_connected and interface.bitrate == bitrate
        assert interface.bus_state() is BusState.ACTIVE
        frames = _collect(interface)
        assert frames and all(f.is_extended and not f.is_error_frame for f in frames)
        assert {f.arbitration_id for f in frames} >= {0x0CF00400, 0x18FEF100}
    finally:
        interface.disconnect()
    assert not interface.is_connected


def test_simulation_flags_and_listen_only_capability():
    interface = SimulatedInterface()
    assert interface.is_simulation
    assert interface.capabilities.supports_listen_only
    assert not hasattr(interface, "send"), "listen-only stage: interfaces have no transmit method"


def test_invalid_bitrate_channel_and_double_connect():
    interface = SimulatedInterface()
    with pytest.raises(InterfaceError):
        interface.connect(333_000)
    with pytest.raises(InterfaceError):
        interface.connect(250_000, "CAN9")
    interface.connect(250_000)
    try:
        with pytest.raises(InterfaceError):
            interface.connect(250_000)
    finally:
        interface.disconnect()


def test_bitrate_mismatch_gives_only_error_frames():
    interface = SimulatedInterface(SimulatedVehicleConfig(bitrate=500_000))
    interface.connect(250_000)
    try:
        frames = _collect(interface, 0.4)
        assert frames and all(f.is_error_frame for f in frames)
        assert interface.bus_state() is BusState.WARNING
    finally:
        interface.disconnect()


def test_ignition_off_gives_no_traffic():
    interface = SimulatedInterface(SimulatedVehicleConfig(ignition_on=False))
    interface.connect(250_000)
    try:
        assert _collect(interface, 0.2) == []
    finally:
        interface.disconnect()


def test_link_loss_and_failing_reconnect():
    interface = SimulatedInterface()
    interface.connect(250_000)
    interface.simulate_link_loss(failed_reconnects=1)
    with pytest.raises(InterfaceLostError):
        interface.receive(0.01)
    interface.disconnect()
    with pytest.raises(InterfaceError):
        interface.connect(250_000)
    interface.connect(250_000)
    try:
        assert _collect(interface, 0.2)
    finally:
        interface.disconnect()


def test_two_simulations_are_isolated():
    a, b = SimulatedInterface(), SimulatedInterface(SimulatedVehicleConfig(ignition_on=False))
    a.connect(250_000)
    b.connect(250_000)
    try:
        assert _collect(a, 0.2)
        assert _collect(b, 0.2) == [], "each simulation has its own private channel"
    finally:
        a.disconnect()
        b.disconnect()


def test_vehicle_refuses_non_simulation_channel():
    with pytest.raises(ValueError):
        SimulatedVehicle("PCAN_USBBUS1", SimulatedVehicleConfig(), 250_000)


def test_registry_lists_simulator_first_and_rejects_duplicates():
    registry = default_registry()
    assert registry.available()[0].key == SIMULATOR_KEY
    assert isinstance(registry.create(SIMULATOR_KEY), SimulatedInterface)
    with pytest.raises(ValueError):
        registry.register(InterfaceType(SIMULATOR_KEY, "again", SimulatedInterface))
    with pytest.raises(KeyError):
        InterfaceRegistry().get("pcan")
