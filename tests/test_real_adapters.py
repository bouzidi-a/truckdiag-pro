"""Stage 07: real adapters with a mocked python-can bus (no hardware needed), detection, safety notice, capture."""

import json
import time
import zipfile
from types import SimpleNamespace

import can
import pytest

from app.communication.adapters import base as adapter_base
from app.communication.adapters.gs_usb import GsUsbInterface
from app.communication.adapters.kvaser import KvaserInterface
from app.communication.adapters.pcan import (
    PCAN_ERROR_BUSHEAVY,
    PCAN_ERROR_BUSOFF,
    PCAN_ERROR_BUSPASSIVE,
    PcanInterface,
    status_to_bus_state,
)
from app.communication.adapters.slcan import SlcanInterface
from app.communication.adapters.socketcan import SocketCanInterface
from app.communication.adapters.vector import VectorInterface
from app.communication.can_frame_listener import CanFrameListener
from app.communication.detect import BACKENDS, BackendStatus, DetectedDevice, Detector, Reason
from app.communication.interface import BusState, InterfaceError, InterfaceLostError
from app.services.capture_bundle import VIN_REDACTED, build_capture_bundle
from app.services.connection_safety import ConnectionSafety

EEC1 = can.Message(arbitration_id=0x0CF00400, is_extended_id=True, data=bytes.fromhex("FFFF8740 1AFFFFFF"),
                   timestamp=1000.0)


class FakeBus:
    """Stands in for ``can.Bus``: remembers how it was opened, replays messages, can be "unplugged"."""

    opened: list[dict] = []
    fail_open = 0
    messages: list = []
    status_code = 0

    def __init__(self, **kwargs):
        if FakeBus.fail_open:
            FakeBus.fail_open -= 1
            raise can.CanError("device not found")
        FakeBus.opened.append(kwargs)
        self.shut = False

    def recv(self, timeout=None):
        if not FakeBus.messages:
            time.sleep(min(timeout or 0.0, 0.05))  # like a real driver: wait for the timeout
            return None
        item = FakeBus.messages.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def status(self):
        return FakeBus.status_code

    def shutdown(self):
        self.shut = True


@pytest.fixture(autouse=True)
def fake_bus(monkeypatch):
    FakeBus.opened, FakeBus.fail_open, FakeBus.messages, FakeBus.status_code = [], 0, [], 0
    monkeypatch.setattr(adapter_base, "open_bus", FakeBus)
    return FakeBus


@pytest.mark.parametrize(("interface", "channel", "expected"), [
    (PcanInterface("PCAN_USBBUS1"), "CAN1", {"interface": "pcan", "channel": "PCAN_USBBUS1", "state": can.BusState.PASSIVE}),
    (KvaserInterface("0"), "CAN2", {"interface": "kvaser", "channel": 1, "driver_mode": False}),
    (VectorInterface("0"), "CAN1", {"interface": "vector", "channel": 0, "listen_only": True}),
    (SlcanInterface("COM5"), "CAN1", {"interface": "slcan", "channel": "COM5", "listen_only": True}),
    (GsUsbInterface("0"), "CAN1", {"interface": "gs_usb", "channel": 0, "index": 0}),
    (SocketCanInterface(None), "CAN2", {"interface": "socketcan", "channel": "can1"}),
])
def test_each_backend_opens_read_only_with_its_listen_only_option(interface, channel, expected):
    interface.connect(250_000, channel)
    try:
        opened = FakeBus.opened[-1]
        assert opened["bitrate"] == 250_000 and opened["receive_own_messages"] is False
        assert expected.items() <= opened.items()
        assert not hasattr(interface, "send")
    finally:
        interface.disconnect()


def test_frames_error_frames_and_unplug():
    interface = PcanInterface("PCAN_USBBUS1")
    interface.connect(250_000)
    FakeBus.messages = [EEC1, can.Message(is_error_frame=True, timestamp=1001.0), can.CanError("unplugged")]
    frame = interface.receive(0.1)
    assert frame.arbitration_id == 0x0CF00400 and frame.is_extended and frame.wall_time == 1000.0
    assert interface.receive(0.1).is_error_frame
    with pytest.raises(InterfaceLostError, match="unplugged"):
        interface.receive(0.1)
    interface.disconnect()
    assert interface.bus_state() is BusState.UNKNOWN


def test_open_failure_is_an_interface_error():
    FakeBus.fail_open = 1
    with pytest.raises(InterfaceError, match="device not found"):
        PcanInterface("PCAN_USBBUS1").connect(250_000)
    with pytest.raises(InterfaceError, match="No PEAK PCAN device"):
        PcanInterface(None).connect(250_000)
    with pytest.raises(InterfaceError):
        KvaserInterface("0").connect(250_000, "CAN9")


def test_pcan_status_bits_give_bus_state():
    assert status_to_bus_state(0) is BusState.ACTIVE
    assert status_to_bus_state(PCAN_ERROR_BUSHEAVY) is BusState.WARNING
    assert status_to_bus_state(PCAN_ERROR_BUSPASSIVE) is BusState.PASSIVE
    assert status_to_bus_state(PCAN_ERROR_BUSOFF | PCAN_ERROR_BUSHEAVY) is BusState.BUS_OFF
    interface = PcanInterface("PCAN_USBBUS1")
    interface.connect(250_000)
    FakeBus.status_code = PCAN_ERROR_BUSOFF
    assert interface.bus_state() is BusState.BUS_OFF
    interface.disconnect()


def test_listener_reconnects_after_cable_unplug():
    interface = PcanInterface("PCAN_USBBUS1")
    interface.connect(250_000)
    listener = CanFrameListener(interface, sleep=lambda s: None, reconnect_delays_s=(0.0,), max_reconnect_attempts=3)
    FakeBus.messages = [can.CanError("unplugged")]
    FakeBus.fail_open = 1  # first reopen fails (adapter still unplugged), the second works
    listener.poll_once()
    kinds = [e.kind for e in listener.drain_events()]
    assert {"link_lost", "reconnect_failed", "reconnected"} <= set(kinds)
    FakeBus.messages = [EEC1]
    assert listener.poll_once().arbitration_id == 0x0CF00400
    interface.disconnect()


# --- detection ---

def _detector(dlls=(), packages=(), configs=None, ports=(), platform="win32", bad_bitness=()):
    def load_dll(name):
        if name in bad_bitness:
            error = OSError("bad image")
            error.winerror = 193
            raise error
        if name not in dlls:
            error = OSError("not found")
            error.winerror = 126
            raise error

    def import_module(name):
        if name not in packages:
            raise ImportError(name)

    return Detector(platform=platform, load_dll=load_dll, import_module=import_module,
                    list_configs=lambda backend: (configs or {}).get(backend, []),
                    list_serial_ports=lambda: list(ports))


def test_detection_reasons():
    detector = _detector(dlls={"PCANBasic"}, bad_bitness={"canlib32"},
                         configs={"pcan": [{"interface": "pcan", "channel": "PCAN_USBBUS1"}]},
                         ports=[SimpleNamespace(device="COM5", vid=0x16D0, pid=0x117E),
                                SimpleNamespace(device="COM3", vid=0x1234, pid=0x0001)],
                         packages={"serial"})
    statuses = {s.backend: s for s in detector.all()}
    assert statuses["pcan"].devices == (DetectedDevice("pcan", "PCAN_USBBUS1", "PEAK PCAN · PCAN_USBBUS1"),)
    assert statuses["kvaser"].reason is Reason.BITNESS_MISMATCH and not statuses["kvaser"].usable
    assert statuses["vector"].reason is Reason.DRIVER_MISSING
    assert [d.device for d in statuses["slcan"].devices] == ["COM5"]  # only the CANable VID:PID
    assert statuses["gs_usb"].reason is Reason.PACKAGE_MISSING
    assert statuses["socketcan"].reason is Reason.NOT_THIS_PLATFORM
    empty = _detector(dlls={"PCANBasic"}).status("pcan")
    assert empty.usable and empty.reason is Reason.NO_DEVICE and empty.devices == ()


def test_detection_survives_driver_exceptions():
    detector = Detector(platform="win32", load_dll=lambda name: None, import_module=lambda name: None,
                        list_configs=lambda backend: (_ for _ in ()).throw(RuntimeError("driver crashed")))
    assert detector.status("pcan").reason is Reason.NO_DEVICE


class FakeDetector:
    def __init__(self, statuses):
        self._statuses = {s.backend: s for s in statuses}

    def status(self, key):
        return self._statuses.get(key, BackendStatus(key, False, Reason.DRIVER_MISSING, "x"))

    def all(self):
        return [self.status(key) for key in BACKENDS]


PCAN_FOUND = BackendStatus("pcan", True, None, "", (DetectedDevice("pcan", "PCAN_USBBUS1", "PEAK PCAN · PCAN_USBBUS1"),))


def test_manager_connects_real_adapter_with_first_device(manager, audit):
    manager.detector = FakeDetector([PCAN_FOUND])
    FakeBus.messages = [EEC1] * 5
    manager.connect("pcan", 250_000, start_thread=False)
    try:
        assert manager.info.device == "PCAN_USBBUS1" and not manager.info.is_simulation
        connected = next(e for e in audit.recent(category="connection") if e.action == "connected")
        assert connected.details["device"] == "PCAN_USBBUS1" and connected.details["listen_only_hardware"] is True
        assert FakeBus.opened[-1]["state"] is can.BusState.PASSIVE
    finally:
        manager.disconnect()
    manager.detector = FakeDetector([])
    with pytest.raises(InterfaceError, match="No kvaser device"):
        manager.connect("kvaser", 250_000, start_thread=False)
    assert audit.recent(category="connection")[0].action == "connect_failed"


def test_safety_warns_when_listen_only_is_not_enforced_in_hardware(audit):
    safety = ConnectionSafety(audit)
    codes = [w.code for w in safety.evaluate(hardware_listen_only=False)]
    assert codes == ["no_hardware_listen_only"]
    assert safety.evaluate(hardware_listen_only=True) == [] and safety.evaluate(hardware_listen_only=None) == []


# --- GUI ---

def test_wizard_lists_real_devices_and_reasons(qtbot, context):
    from app.gui.main_window import MainWindow

    context.connection.detector = FakeDetector([PCAN_FOUND, BackendStatus("slcan", True, Reason.NO_DEVICE, "")])
    window = MainWindow(context)
    qtbot.addWidget(window)
    wizard = window.tab_widgets["connection"].create_wizard()
    qtbot.addWidget(wizard)
    page = wizard.interface_page
    texts = [page.list.item(i).text() for i in range(page.list.count())]
    assert any("PCAN_USBBUS1" in t and "hardware listen-only" in t for t in texts)
    assert any(t.startswith("CANable (slcan) — no device found") for t in texts)
    assert any(t.startswith("Kvaser — driver not installed") for t in texts)
    for index in range(page.list.count()):
        if "PCAN_USBBUS1" in page.list.item(index).text():
            page.list.setCurrentRow(index)
    assert "hardware listen-only mode" in page.note.text()
    assert page.validatePage() and (wizard.interface_key, wizard.device) == ("pcan", "PCAN_USBBUS1")


def test_one_time_real_adapter_notice(qtbot, context):
    from app.gui.main_window import MainWindow

    context.connection.detector = FakeDetector([PCAN_FOUND])
    window = MainWindow(context)
    qtbot.addWidget(window)
    page = window.tab_widgets["connection"]
    page.interface_combo.setCurrentIndex(page.interface_combo.findData("pcan"))
    shown = []
    window.run_notice = lambda box: shown.append(box.text()) or False
    assert not page.connect_bus()  # declined: not connected
    assert not context.connection.is_connected and "only listens" in shown[0]
    window.run_notice = lambda box: shown.append(box.text()) or True
    FakeBus.messages = []
    assert page.connect_bus()
    try:
        assert context.settings.real_adapter_notice_shown
        page.evaluate_safety()
        assert "no_hardware_listen_only" not in [w.code for w in page.safety.active]  # PCAN enforces it
    finally:
        page.disconnect_bus()
    assert page.connect_bus() and len(shown) == 2  # not asked again
    page.disconnect_bus()
    actions = [e.action for e in context.audit.recent(category="safety")]
    assert "real_adapter_notice_declined" in actions and "real_adapter_notice_acknowledged" in actions


def test_capture_bundle_contents_and_vin_redaction(qtbot, context, tmp_path):
    from app.gui.main_window import MainWindow

    window = MainWindow(context)
    qtbot.addWidget(window)
    page = window.tab_widgets["connection"]
    assert page.connect_bus()
    try:
        qtbot.waitUntil(lambda: len(context.connection.discovery.snapshot()) == 3, timeout=5000)
        page.toggle_recording()
        qtbot.wait(300)
        page.toggle_recording()
        discovery = context.connection.discovery
        discovery._on_identification(0x00, "vehicle_id", {"vin": "WMA12345678901234"})
        path = tmp_path / "capture.zip"
        page.ask_capture_path = lambda: path
        build_capture_bundle(path, context.connection, context.data_dir, context.audit)
    finally:
        page.disconnect_bus()
    with zipfile.ZipFile(path) as bundle:
        names = set(bundle.namelist())
        assert {"README.txt", "app_info.json", "ecus.json", "live.json", "audit.json", "can_log.blf"} <= names
        ecus = json.loads(bundle.read("ecus.json"))
        engine = next(e for e in ecus if e["source_address"] == 0)
        assert engine["identification"]["vehicle_id"] == {"vin": VIN_REDACTED}
        assert "WMA12345678901234" not in bundle.read("audit.json").decode("utf-8")
        info = json.loads(bundle.read("app_info.json"))
        assert info["connection"]["simulation"] is True and len(info["adapters"]) == len(BACKENDS)


def test_adapters_without_hardware_listen_only_are_refused_on_real_vehicles(manager, audit):
    """Owner decision 2026-11-10: two independent protections (hardware listen-only + transmit guard), never one."""
    manager.detector = FakeDetector([BackendStatus("slcan", True, None, "", (DetectedDevice("slcan", "COM5", "CANable (slcan) · COM5"),))])
    with pytest.raises(InterfaceError, match="cannot enforce listen-only in hardware"):
        manager.connect("slcan", 250_000, start_thread=False)
    assert not manager.is_connected and FakeBus.opened == []  # the device was never even opened
    refused = audit.recent(category="safety")[0]
    assert refused.action == "connect_refused_no_hardware_listen_only" and refused.details["device"] == "COM5"


def test_wizard_shows_canable_as_not_allowed(qtbot, context):
    from app.gui.main_window import MainWindow

    context.connection.detector = FakeDetector([
        BackendStatus("slcan", True, None, "", (DetectedDevice("slcan", "COM5", "CANable (slcan) · COM5"),))])
    window = MainWindow(context)
    qtbot.addWidget(window)
    wizard = window.tab_widgets["connection"].create_wizard()
    qtbot.addWidget(wizard)
    page = wizard.interface_page
    items = [page.list.item(i) for i in range(page.list.count())]
    canable = next(item for item in items if "COM5" in item.text())
    assert "not allowed on real trucks" in canable.text()
    assert canable.data(256) is None  # not selectable
