"""Stage 08 GUI: walk a full diagnostic session on the simulator, in the Test plan tab (EN + FR)."""

from app.gui.dialogs.session_dialogs import VehicleDialog
from app.gui.main_window import MainWindow
from app.gui.tabs.test_plan_tab import TestPlanTab
from app.services.workflow import WORKFLOW_STEPS


def _window(qtbot, context):
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    return window, window.tab_widgets["test_plan"], window.tab_widgets["connection"]


def test_full_session_walk_on_simulator(qtbot, context):
    window, tab, page = _window(qtbot, context)
    assert isinstance(tab, TestPlanTab)
    # Start the boost-sensor scenario so DM1 carries SPN 102 FMI 3.
    context.training.start("s02_boost_sensor_shorted_high")
    assert page.connect_bus()
    try:
        context.training.runner.set_speed(10.0)  # reach the t=8 s fault injection quickly
        qtbot.waitUntil(lambda: any(e.dm1 and any(d.spn == 102 for d in e.dm1.dtcs)
                                    for e in context.connection.discovery.snapshot()), timeout=8000)
        # Create a vehicle (training session is flagged automatically because the simulator is connected).
        vehicle = context.sessions.save_vehicle({"make": "Renault", "model": "Premium", "registration": "12-345-16",
                                                 "vin": "VF3ABCDEFGH123456"})
        session = context.sessions.start_session(vehicle.id, complaint="SCR warning lamp",
                                                 customer_name="Karim", customer_phone="0550")
        assert context.sessions.get_session(session.id).is_training is False  # created directly, not via dialog
        window.sidebar.set_current("test_plan", user=True, animate=False)
        window.tabs.setCurrentWidget(tab)
        tab.refresh_sessions()
        tab.session_combo.setCurrentIndex(tab.session_combo.findData(session.id))
        assert tab.session_id == session.id
        assert "Karim" in tab.header.text()

        stepper = tab.stepper
        stepper.rows["pre_scan"]["result"].setCurrentIndex(0)
        stepper._complete("pre_scan")
        stepper._complete("battery_voltage")
        # full_system_scan is gated: the "Save scan" button must appear and connect through to the session.
        assert stepper.rows["full_system_scan"]["save"].isVisible()
        assert not stepper.rows["full_system_scan"]["done"].isEnabled()
        stepper._save("full_system_scan")  # saves the original scan from the live discovery
        assert context.sessions.can_clear_fault_memory(session.id)
        assert stepper.rows["full_system_scan"]["done"].isEnabled()
        stepper._complete("full_system_scan")

        # Build the test plan from the active faults (SPN 102 FMI 3 → the spec guidance checks).
        added = tab.add_steps_from_faults()
        assert added >= 3
        assert any("5 V reference" in s.description for s in context.sessions.test_steps(session.id))

        # Record a measurement (pass) and a repair.
        tab.m_name.setText("5V reference")
        tab.m_value.setValue(4.98)
        tab.m_unit.setText("V")
        tab.m_min.setValue(4.75)
        tab.m_max.setValue(5.25)
        tab.add_measurement()
        assert context.sessions.measurements(session.id)[0].outcome == "pass"
        tab.r_work.setText("Repaired chafed boost-sensor signal wire")
        tab.r_parts.setText("signal wire")
        tab.add_repair()
        assert context.sessions.repairs(session.id)[0]["parts"][0]["description"] == "signal wire"

        # Walk the rest up to the post-repair scan.
        for key in WORKFLOW_STEPS[WORKFLOW_STEPS.index("active_fault_review"):WORKFLOW_STEPS.index("post_repair_scan")]:
            stepper._complete(key)
        assert tab.session_id == session.id and tab.service.current_step(session.id) == "post_repair_scan"
        stepper._save("post_repair_scan")  # the scenario still shows the fault → "still present"
        stepper._complete("post_repair_scan")
        tab.tabs.setCurrentIndex(3)  # before / after
        tab._fill_comparison()
        assert "still present" in tab.comparison_label.text().lower()

        window.apply_settings_change({"language": "fr"})
        tab.retranslate_ui()
        assert tab.new_session_button.text() == "Nouvelle session…"
        assert "Déroulé guidé" in stepper.title.text()
    finally:
        page.disconnect_bus()
        context.training.stop()


def test_vehicle_dialog_vin_note(qtbot, context):
    dialog = VehicleDialog(context.sessions)
    qtbot.addWidget(dialog)
    dialog.vin_edit.setText("SHORT")
    assert "17 characters" in dialog.vin_note.text()
    dialog.vin_edit.setText("1HGCM82633A004350")  # valid format, wrong check digit
    assert "check digit" in dialog.vin_note.text()
    dialog.vin_edit.setText("VF3ABCDEFGH123456")
    assert dialog.vin_note.text() == "VIN format OK."
    dialog.make_edit.setText("MAN")
    dialog.save()
    assert dialog.result_vehicle is not None and dialog.result_vehicle.vin == "VF3ABCDEFGH123456"
