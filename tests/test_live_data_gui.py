"""Stage 06 GUI: dashboard, live data and graphs tabs with a running scenario; stale display; record → export →
playback; EN/FR."""

import csv

from app.gui.main_window import MainWindow
from app.gui.tabs.dashboard_tab import DashboardTab
from app.gui.tabs.graphs_tab import GraphsTab
from app.gui.tabs.live_data_tab import LiveDataTab
from app.protocols.j1939.signals import SignalStatus
from app.simulation.encoding import PGN_EEC1


def _window(qtbot, context):
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    return (window, window.tab_widgets["dashboard"], window.tab_widgets["live_data"], window.tab_widgets["graphs"],
            window.tab_widgets["connection"])


def _row(tab: LiveDataTab, key: str):
    for index, row in enumerate(tab.model.rows):
        if row.definition.key == key:
            return index, row
    raise AssertionError(key)


def test_tabs_show_scenario_values_and_stale(qtbot, context):
    window, dashboard, live, graphs, page = _window(qtbot, context)
    assert isinstance(dashboard, DashboardTab) and isinstance(live, LiveDataTab) and isinstance(graphs, GraphsTab)
    dashboard.refresh()
    assert dashboard.mode_label.text().startswith("NO DATA")
    assert dashboard.signal_tiles["engine_speed"].value.text() == "—"

    context.training.start("s01_healthy_truck")
    context.connection.stale_timeout_s = 0.5
    assert page.connect_bus()
    try:
        qtbot.waitUntil(lambda: dashboard.refresh() or dashboard.signal_tiles["oil_pressure"].value.text() != "—",
                        timeout=5000)
        assert dashboard.mode_label.text().startswith("SIMULATION")
        assert dashboard.signal_tiles["oil_pressure"].unit.text() == "bar"
        assert dashboard.signal_tiles["battery_potential"].unit.text() == "V"
        assert dashboard.unverified_tiles["egr"].status.text() == "Verify with OEM wiring diagram"
        assert dashboard.faults_tile.value.text() == "0"

        live.refresh()
        index, row = _row(live, "engine_speed")
        assert row.status is SignalStatus.OK and row.source_address == 0x00
        assert live.model.data(live.model.index(index, 2)) == "0x00"

        # Stale message: EEC1 stops while the engine keeps sending everything else.
        context.training.runner.inject({"type": "stale_pgn", "ecu": "engine", "pgn": PGN_EEC1})
        qtbot.waitUntil(lambda: live.refresh() or _row(live, "engine_speed")[1].status is SignalStatus.STALE,
                        timeout=4000)
        index, row = _row(live, "engine_speed")
        assert live.model.data(live.model.index(index, 6)).startswith("STALE — last value")
        dashboard.refresh()
        assert "STALE" in dashboard.signal_tiles["engine_speed"].status.text()
        assert _row(live, "coolant_temp")[1].status is SignalStatus.OK  # other PGNs keep coming

        # Graph a signal ticked in the live table.
        index, _ = _row(live, "oil_pressure")
        from PySide6.QtCore import Qt

        assert live.model.setData(live.model.index(index, 0), Qt.CheckState.Checked.value, Qt.ItemDataRole.CheckStateRole)
        graphs.refresh()
        assert list(graphs.plots) == [("oil_pressure", 0x00)]
        xs, ys = graphs.series(("oil_pressure", 0x00))
        assert xs and all(x <= 0 for x in xs) and 2.0 < ys[-1] < 6.0  # bar
        png = context.data_dir / "graph.png"
        graphs.ask_path = lambda title, default: png
        assert graphs.export_png() == png and png.stat().st_size > 1000

        window.apply_settings_change({"language": "fr"})
        dashboard.refresh()
        assert dashboard.mode_label.text().startswith("SIMULATION — camion de formation")
        assert live.model.headerData(3, Qt.Orientation.Horizontal) == "Valeur"
    finally:
        page.disconnect_bus()
        context.training.stop()


def test_record_export_and_play_back(qtbot, context, tmp_path):
    window, dashboard, live, graphs, page = _window(qtbot, context)
    assert page.connect_bus()
    try:
        qtbot.waitUntil(lambda: bool(context.connection.discovery.snapshot()), timeout=5000)
        recording_id = live.toggle_recording()
        assert recording_id is not None and context.connection.is_recording  # raw CAN log alongside
        live.ask_text = lambda title, prompt: "idle check"
        assert live.add_marker() is not None
        # Wait for real samples rather than a fixed time (coverage runs are several times slower).
        qtbot.waitUntil(lambda: live.recorder.written + len(live.recorder._queue) > 50, timeout=15000)
        assert live.toggle_recording() == recording_id
        assert not context.connection.is_recording
    finally:
        page.disconnect_bus()
    live.refresh_recordings()
    live.recording_combo.setCurrentIndex(live.recording_combo.findData(recording_id))
    out = tmp_path / "rec.csv"
    live.ask_path = lambda title, default, file_filter, save: out
    assert live.export("csv") == out
    rows = list(csv.DictReader(out.open(encoding="utf-8-sig")))
    assert rows and rows[0]["status"] in ("ok", "not_available")

    playback = live.toggle_playback()
    assert playback is not None and live.hub.mode.value == "playback"
    dashboard.refresh()
    assert dashboard.mode_label.text().startswith("PLAYBACK")
    qtbot.waitUntil(lambda: live.refresh() or playback.finished, timeout=15000)
    assert live.toggle_playback() is None and live.hub.playback is None
    actions = {e.action for e in context.audit.recent(200, category="user_action")}
    assert {"live_recording_started", "live_recording_marker", "live_recording_stopped",
            "live_recording_exported", "live_playback_started", "live_playback_stopped"} <= actions
