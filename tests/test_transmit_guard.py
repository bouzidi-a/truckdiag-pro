"""Safety tests: stage 01 is listen-only (owner decision D9). Nothing may ever reach a bus from the app."""

import ast

import pytest

from app.communication.frame import CanFrame
from app.communication.interface import BusState
from app.communication.transmit_guard import TransmitGuard, TransmitLevel, TransmitRefusedError
from app.core.paths import project_root
from app.services.audit import AuditCategory

FRAME = CanFrame(0x18EAFFF9, is_extended=True, data=b"\x00\xee\x00")


def test_default_level_is_listen_only(audit):
    assert TransmitGuard(audit).level is TransmitLevel.LISTEN_ONLY
    assert list(TransmitLevel) == [TransmitLevel.LISTEN_ONLY], "no other levels until D9 is discussed again"


def test_every_transmit_is_refused_and_audited(audit):
    guard = TransmitGuard(audit)
    for _ in range(3):
        with pytest.raises(TransmitRefusedError):
            guard.request_transmit(FRAME, reason="request address claim")
    entries = audit.recent(category=AuditCategory.SAFETY)
    assert len(entries) == 3
    assert entries[0].action == "transmit_refused"
    assert entries[0].details == {
        "level": "listen_only",
        "can_id": "18EAFFF9",
        "data": "00 EE 00",
        "reason": "request address claim",
    }


@pytest.mark.parametrize("state", list(BusState))
def test_bus_states_keep_listen_only(audit, state):
    guard = TransmitGuard(audit)
    guard.on_bus_state(state)
    guard.reset()
    assert guard.level is TransmitLevel.LISTEN_ONLY
    with pytest.raises(TransmitRefusedError):
        guard.request_transmit(FRAME, reason="after bus state change")


def test_no_application_code_puts_frames_on_a_bus():
    """Only the simulated vehicle (app/simulation) may call .send(); it runs on a private virtual bus."""
    root = project_root() / "app"
    offenders = []
    for path in root.rglob("*.py"):
        if path.is_relative_to(root / "simulation"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in {"send", "send_periodic", "_send"}:
                    offenders.append(f"{path.relative_to(root)}:{node.lineno}")
    assert offenders == []


def test_only_simulation_code_opens_python_can_buses():
    """The simulator, and (stage 07) the one real-adapter base class, which opens buses read-only."""
    root = project_root() / "app"
    allowed = {root / "simulation" / "vehicle.py", root / "communication" / "simulated.py",
               root / "communication" / "adapters" / "base.py"}
    offenders = []
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "can.Bus(" in text and path not in allowed:
            offenders.append(str(path.relative_to(root)))
    assert offenders == []


def test_real_adapters_have_no_transmit_method_and_ask_for_listen_only():
    from app.communication.detect import BACKENDS

    for backend in BACKENDS.values():
        interface = backend.interface_class(device="0")
        assert not hasattr(interface, "send"), backend.key
        assert interface.capabilities.supports_listen_only is backend.interface_class.hardware_listen_only
    hardware = {k for k, b in BACKENDS.items() if b.interface_class.hardware_listen_only}
    assert hardware == {"pcan", "kvaser", "vector"}  # slcan / gs_usb / socketcan cannot be checked → guard only
