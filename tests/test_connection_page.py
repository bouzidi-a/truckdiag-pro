import sys
import time

import pytest

from PySide6.QtCore import QTimer

from app.communication.can_frame_listener import BusWarning
from app.communication.registry import InterfaceRegistry, InterfaceType
from app.communication.simulated import SimulatedInterface
from app.gui.main_window import MainWindow
from app.gui.pages.connection_page import MAX_TABLE_ROWS, ConnectionPage
from app.services.connection import ConnectionManager
from app.simulation.vehicle import SimulatedVehicleConfig


def _window(qtbot, context):
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    tab: ConnectionPage = window.tab_widgets["connection"]
    window.tabs.setCurrentWidget(tab)
    return window, tab


def test_connect_shows_frames_status_and_mode(qtbot, context):
    window, tab = _window(qtbot, context)
    assert window.mode_indicator.text() == "NO BUS CONNECTION"
    assert "does not send anything" in tab.listen_only_note.text()
    assert tab.connect_bus()
    try:
        assert window.mode_indicator.text() == "SIMULATION · LISTEN-ONLY"
        assert window.connection_label.text() == "Connected: TruckDiag simulator · 250 kbit/s · CAN1"
        assert not tab.bitrate_combo.isEnabled()
        qtbot.waitUntil(lambda: tab.model.rowCount() > 20, timeout=3000)
        qtbot.waitUntil(lambda: tab.status_values["bus_state"].text() == "Active", timeout=3000)
        assert int(tab.status_values["total"].text()) > 20
        assert tab.status_values["counters"].text().startswith("TX ")
        assert tab.warnings_label.text() == "No bus warnings."
        window.apply_settings_change({"language": "fr"})
        qtbot.waitUntil(lambda: tab.status_values["counters"].text().startswith("Émission "), timeout=3000)
        window.apply_settings_change({"language": "en"})
    finally:
        tab.disconnect_bus()
    assert window.mode_indicator.text() == "NO BUS CONNECTION"
    assert window.connection_label.text() == "Not connected"
    assert tab.bitrate_combo.isEnabled()


def test_pause_and_filter(qtbot, context):
    _, tab = _window(qtbot, context)
    tab.connect_bus()
    try:
        qtbot.waitUntil(lambda: tab.model.rowCount() > 20, timeout=3000)
        tab.filter_edit.setText("0x18fef1")
        assert tab.model.rowCount() > 0
        assert all(tab.model._rows[i].id_text == "18FEF100" for i in range(tab.model.rowCount()))
        tab.filter_edit.clear()
        tab.pause_check.setChecked(True)
        paused_rows = tab.model.rowCount()
        qtbot.wait(300)
        assert tab.model.rowCount() == paused_rows
        assert tab.model.rowCount() <= MAX_TABLE_ROWS
    finally:
        tab.disconnect_bus()


def test_record_button(qtbot, context):
    _, tab = _window(qtbot, context)
    assert not tab.record_button.isEnabled()
    tab.connect_bus()
    try:
        tab.toggle_recording()
        assert tab.record_button.text() == "Stop recording"
        qtbot.wait(300)
        tab.toggle_recording()
        assert tab.recording_label.text().startswith("Saved ")
        assert tab.record_button.text() == "Record raw log"
        tab.window().apply_settings_change({"language": "fr"})
        assert "trames enregistrées" in tab.recording_label.text()
    finally:
        tab.disconnect_bus()


def test_warnings_shown_in_french(qtbot, context):
    window, tab = _window(qtbot, context)
    window.apply_settings_change({"language": "fr"})
    tab.show_warnings(frozenset({BusWarning.BUS_OFF}))
    assert "BUS OFF" in tab.warnings_label.text()
    assert tab.connect_button.text() == "Connecter…"


def test_closing_window_disconnects(qtbot, context):
    window, tab = _window(qtbot, context)
    tab.connect_bus()
    window.close()
    assert not context.connection.is_connected


@pytest.mark.skipif(sys.gettrace() is not None, reason="timing test: coverage/debug tracing slows Python ~3x")
def test_gui_stays_responsive_at_2000_frames_per_second(qtbot, context, audit):
    registry = InterfaceRegistry()
    registry.register(
        InterfaceType("busy", "Busy sim", lambda: SimulatedInterface(SimulatedVehicleConfig(extra_load_fps=2000)), True)
    )
    context.connection = ConnectionManager(audit, context.db, context.data_dir, registry=registry)
    _, tab = _window(qtbot, context)
    ticks = []
    timer = QTimer()
    timer.setInterval(50)
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    assert tab.connect_bus()
    try:
        timer.start()
        qtbot.wait(5000)
        timer.stop()
        stats = context.connection.listener.statistics()
        assert stats.total_frames > 5 * 1500, stats.total_frames
        assert stats.frames_per_second > 1500
        # GUI timer kept firing: about 100 ticks in 5 s; the longest gap stays well under half a second.
        print(f"ticks={len(ticks)} max_gap={max(b - a for a, b in zip(ticks, ticks[1:], strict=False)):.3f}s frames={stats.total_frames}")
        assert len(ticks) > 50
        assert max(b - a for a, b in zip(ticks, ticks[1:], strict=False)) < 0.5
    finally:
        tab.disconnect_bus()
