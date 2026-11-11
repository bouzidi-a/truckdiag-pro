"""Stage 11 GUI: the safety gate blocks procedures until confirmed; records land in the session; live pressure."""

from app.gui.main_window import MainWindow
from app.gui.tabs.air_brake_tab import AirBrakeTab


def _open_session(context):
    vehicle = context.sessions.save_vehicle({"make": "Renault", "model": "Premium Lander"})
    return context.sessions.start_session(vehicle.id).id


def test_gate_unlocks_then_records_land_in_session(qtbot, context):
    session_id = _open_session(context)
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    tab = window.tab_widgets["air_brake"]
    assert isinstance(tab, AirBrakeTab)
    tab.refresh_sessions()
    tab.set_session(session_id)

    # Locked until the whole checklist is confirmed.
    assert not tab.procedures.isEnabled()
    for check in tab.checks[:-1]:
        check.setChecked(True)
    assert not tab.confirm_button.isEnabled()  # one item still unchecked
    tab.checks[-1].setChecked(True)
    assert tab.confirm_button.isEnabled()
    assert tab.confirm_safety()
    assert tab.procedures.isEnabled()

    # Build-up (bar): 0 → 6.2 bar in 240 s is over the 180 s limit → fail.
    tab.add_mark_manual(0.0, 0.0)
    tab.add_mark_manual(240.0, 620.0)
    build = tab.run_build_up()
    assert build is not None and build.result == "fail"

    # Leak-down (released): 7.0 → 6.6 bar over 60 s → fail.
    tab.leak_start.setValue(7.0)
    tab.leak_end.setValue(6.6)
    tab.leak_seconds.setValue(60)
    leak = tab.run_leak_down()
    assert leak is not None and leak.result == "fail"

    # One brake record for axle 1 left, stroke over the Type 30 limit → fail.
    tab.rec_axle.setValue(1)
    tab.rec_side.setCurrentIndex(0)
    tab.rec_chamber.setCurrentIndex(tab.rec_chamber.findData("T30"))
    tab.rec_stroke.setValue(60.0)
    tab.rec_slack.setCurrentIndex(1)
    tab.rec_free.setValue(10.0)
    record = tab.add_wheel_record()
    assert record is not None and record.result == "fail"
    assert tab.records_table.rowCount() == 1

    assert len(context.sessions.test_steps(session_id)) == 3

    # French safety warning is present and unchanged by settings (cannot be disabled).
    window.apply_settings_change({"language": "fr"})
    tab.retranslate_ui()
    assert "suspension pneumatique" in tab.warning.text()


def test_live_air_pressure_from_slow_build_up_scenario(qtbot, context):
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    page = window.tab_widgets["connection"]
    context.training.start("s05_air_pressure_slow")
    assert page.connect_bus()
    try:
        qtbot.waitUntil(lambda: context.air_brake.pressure_kpa(1) is not None, timeout=6000)
        pressure = context.air_brake.pressure_kpa(1)
        assert pressure is not None and 100 < pressure < 1200  # circuit 1 live pressure, in kPa
    finally:
        page.disconnect_bus()
        context.training.stop()


def test_pressure_unit_setting_changes_air_brake_display(qtbot, context):
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    tab = window.tab_widgets["air_brake"]
    assert tab.unit.value == "bar"
    window.apply_settings_change({"pressure_unit": "psi"})
    tab.retranslate_ui()
    assert tab.unit.value == "psi"
    assert tab.leak_start.suffix().strip() == "psi"
