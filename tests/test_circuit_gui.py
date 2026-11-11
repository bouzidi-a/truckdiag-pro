"""Stage 10 GUI: the circuit assistant records a run, and a fault's "test this circuit" opens it on a match."""

from app.gui.main_window import MainWindow
from app.gui.tabs.circuit_assistant_tab import CircuitAssistantTab
from app.gui.tabs.fault_codes_tab import FaultCodesTab

BOOST_OK = {"battery_voltage": 27.0, "reference_voltage": 5.0, "ground_drop": 0.02, "signal_voltage": 0.7}


def _open_session(context):
    vehicle = context.sessions.save_vehicle({"make": "Renault", "model": "Premium Lander"})
    return context.sessions.start_session(vehicle.id).id


def test_circuit_tab_records_a_run(qtbot, context):
    session_id = _open_session(context)
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    tab = window.tab_widgets["circuit_assistant"]
    assert isinstance(tab, CircuitAssistantTab)

    tab.refresh_sessions()
    tab.set_session(session_id)
    assert tab.start_for_spn(102)
    assert tab.current_template.key == "boost_pressure_sensor_3wire"

    # Enter the "reference missing" case and record it.
    measured = dict(BOOST_OK, reference_voltage=0.2)
    for key, value in measured.items():
        tab.set_value(key, value)
    result = tab.record()
    assert result is not None and result.result == "fail"
    assert "reference circuit may be open" in result.summary
    assert "reference circuit may be open" in tab.summary.toPlainText()

    tests = context.circuits.circuit_tests(session_id)
    assert len(tests) == 1 and tests[0].result == "fail"

    # French still renders without error.
    window.apply_settings_change({"language": "fr"})
    tab.retranslate_ui()
    assert tab.record_button.text() == "Enregistrer au plan de test"


def test_fault_detail_test_this_circuit_opens_the_assistant(qtbot, context):
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    fault_tab = window.tab_widgets["fault_codes"]
    circuit_tab = window.tab_widgets["circuit_assistant"]
    assert isinstance(fault_tab, FaultCodesTab)
    page = window.tab_widgets["connection"]
    assert page.connect_bus()
    try:
        qtbot.waitUntil(lambda: fault_tab.refresh() or fault_tab.group_counts()["active"] >= 4, timeout=6000)
        # SPN 110 (coolant temperature) matches the 2-wire NTC temperature-sensor template.
        active = fault_tab.group_items["active"]
        selected = None
        for index in range(active.childCount()):
            if active.child(index).text(0) == "110":
                fault_tab.tree.setCurrentItem(active.child(index))
                selected = fault_tab.selected_record()
        assert selected is not None and selected.reported.spn == 110
        assert fault_tab.test_circuit()
        assert window.tabs.currentWidget() is circuit_tab
        assert circuit_tab.current_template.key == "temperature_sensor_2wire_ntc"
    finally:
        if page.disconnect_bus:
            page.disconnect_bus()
