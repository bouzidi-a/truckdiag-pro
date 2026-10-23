from collections import deque

import pytest

from app.communication.can_frame_listener import (
    BusWarning,
    CanFrameListener,
    ListenerState,
    frame_bits,
)
from app.communication.frame import CanFrame
from app.communication.interface import (
    BusState,
    HardwareInterface,
    InterfaceCapabilities,
    InterfaceError,
    InterfaceLostError,
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class FakeInterface(HardwareInterface):
    """Scripted interface: returns queued frames / raises queued errors."""

    def __init__(self) -> None:
        super().__init__()
        self.script: deque = deque()
        self.state = BusState.ACTIVE
        self._connected = False
        self.connect_failures = 0
        self.connect_calls = 0

    name = "fake"
    capabilities = InterfaceCapabilities()

    @property
    def is_connected(self) -> bool:
        return self._connected

    def _open(self, bitrate, channel):
        self.connect_calls += 1
        if self.connect_failures:
            self.connect_failures -= 1
            raise InterfaceError("still down")
        self._connected = True

    def _close(self):
        self._connected = False

    def receive(self, timeout):
        if not self.script:
            return None
        item = self.script.popleft()
        if isinstance(item, Exception):
            raise item
        return item

    def bus_state(self):
        return self.state


def frame(i=0x18FEF100, error=False):
    return CanFrame(i, True, data=bytes(8), is_error_frame=error)


@pytest.fixture
def setup():
    interface, clock, sleeps, events = FakeInterface(), FakeClock(), [], []
    interface.connect(250_000)
    listener = CanFrameListener(
        interface, clock=clock, sleep=sleeps.append, offline_timeout_s=2.0, on_event=events.append,
        reconnect_delays_s=(0.5, 1.0, 2.0),
    )
    return interface, clock, sleeps, events, listener


def kinds(events):
    return [e.kind for e in events]


def test_counts_frames_ids_and_rate(setup):
    interface, clock, _, _, listener = setup
    for n in range(50):
        interface.script.append(frame(0x18FEF100 + (n % 5)))
        listener.poll_once()
        clock.now += 0.01
    stats = listener.statistics()
    assert stats.total_frames == 50 and stats.unique_ids == 5 and stats.error_frames == 0
    assert stats.frames_per_second == 50
    expected_load = 100 * 50 * frame_bits(frame()) / 250_000
    assert stats.bus_load_percent == pytest.approx(expected_load)
    assert len(listener.drain_frames()) == 50
    assert listener.drain_frames() == []


def test_offline_warning_after_timeout_and_cleared_by_traffic(setup):
    interface, clock, _, events, listener = setup
    listener.poll_once()
    assert BusWarning.OFFLINE not in listener.statistics().warnings
    clock.now += 2.5
    listener.poll_once()
    assert BusWarning.OFFLINE in listener.statistics().warnings
    interface.script.append(frame())
    listener.poll_once()
    assert BusWarning.OFFLINE not in listener.statistics().warnings
    assert ("warning_raised", {"warning": "offline"}) in [(e.kind, e.details) for e in events]
    assert ("warning_cleared", {"warning": "offline"}) in [(e.kind, e.details) for e in events]


def test_error_frames_counted_and_warned(setup):
    interface, clock, _, _, listener = setup
    interface.script.extend([frame(error=True), frame(error=True)])
    listener.poll_once()
    listener.poll_once()
    stats = listener.statistics()
    assert stats.error_frames == 2 and stats.unique_ids == 0
    assert BusWarning.ERROR_FRAMES in stats.warnings
    clock.now += 1.5
    interface.script.append(frame())
    listener.poll_once()
    assert BusWarning.ERROR_FRAMES not in listener.statistics().warnings


def test_overload_warning(setup):
    interface, clock, _, _, listener = setup
    for _ in range(2000):  # 2000 x ~180 bits in one second on 250 kbit/s > 80 %
        interface.script.append(frame())
        listener.poll_once()
    assert BusWarning.OVERLOAD in listener.statistics().warnings


@pytest.mark.parametrize(
    "state,warning",
    [(BusState.WARNING, BusWarning.ERROR_WARNING), (BusState.PASSIVE, BusWarning.ERROR_PASSIVE),
     (BusState.BUS_OFF, BusWarning.BUS_OFF)],
)
def test_bus_state_changes_propagate(setup, state, warning):
    interface, _, _, events, listener = setup
    interface.state = state
    listener.poll_once()
    assert listener.statistics().bus_state is state
    assert warning in listener.statistics().warnings
    assert events[0].kind == "bus_state_changed" and events[0].details == {"old": "active", "new": state.value}


def test_reconnect_with_backoff(setup):
    interface, _, sleeps, events, listener = setup
    interface.connect_failures = 2
    interface.script.append(InterfaceLostError("cable unplugged"))
    listener.poll_once()
    assert sleeps == [0.5, 1.0, 2.0]
    assert kinds(events) == [
        "warning_raised", "link_lost", "reconnect_failed", "reconnect_failed", "warning_cleared", "reconnected",
    ]
    assert listener.state is ListenerState.RUNNING
    assert interface.is_connected
    assert BusWarning.RECONNECTING not in listener.statistics().warnings


def test_reconnect_gives_up_after_max_attempts():
    interface, sleeps = FakeInterface(), []
    interface.connect(250_000)
    listener = CanFrameListener(interface, sleep=sleeps.append, max_reconnect_attempts=2, reconnect_delays_s=(1.0,))
    interface.connect_failures = 5
    interface.script.append(InterfaceLostError("gone"))
    listener.poll_once()
    assert listener.state is ListenerState.FAILED
    assert sleeps == [1.0, 1.0]
    assert listener.drain_events()[-1].kind == "reconnect_gave_up"


def test_subscribers_get_frames_and_a_failing_one_does_not_stop_others(setup):
    interface, _, _, _, listener = setup
    got = []

    def broken(_frame):
        raise RuntimeError("boom")

    listener.subscribe(broken)
    listener.subscribe(got.append)
    interface.script.append(frame())
    listener.poll_once()
    listener.unsubscribe(got.append)
    interface.script.append(frame())
    listener.poll_once()
    assert len(got) == 1


def test_listener_requires_connected_interface():
    with pytest.raises(InterfaceError):
        CanFrameListener(FakeInterface())


def test_thread_start_stop():
    interface = FakeInterface()
    interface.connect(250_000)
    listener = CanFrameListener(interface)
    listener.start()
    with pytest.raises(RuntimeError):
        listener.start()
    listener.stop()
    assert listener.state is ListenerState.STOPPED
