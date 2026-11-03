"""Stage 05: training service safety, scenario on the simulated bus, Learning tab and training banner."""

import pytest

from app.communication.interface import BusState, HardwareInterface, InterfaceCapabilities
from app.communication.registry import InterfaceRegistry, InterfaceType
from app.communication.simulated import SimulatedInterface
from app.gui.main_window import MainWindow
from app.gui.tabs.learning_tab import LearningTab
from app.models import ScanSnapshot
from app.services.connection import ConnectionManager
from app.services.training import TrainingRefusedError, TrainingService

BOOST = "s02_boost_sensor_shorted_high"


def test_scenario_refused_while_real_adapter_connected(db, audit, data_dir):
    class RealLike(SimulatedInterface):
        is_simulation = False

    registry = InterfaceRegistry()
    registry.register(InterfaceType("real", "Real-like", RealLike))
    manager = ConnectionManager(audit, db, data_dir, registry=registry)
    manager.connect("real", 250_000, start_thread=False)
    try:
        training = TrainingService(manager, db, audit)
        with pytest.raises(TrainingRefusedError, match="real adapter"):
            training.start(BOOST)
        assert manager.scenario is None
        refused = audit.recent(category="safety")[0]
        assert refused.action == "training_refused" and refused.details["reason"] == "real_adapter_connected"
    finally:
        manager.disconnect()


def test_scenario_never_attaches_to_a_non_simulator_interface(db, audit, data_dir):
    class HardwareLike(HardwareInterface):  # stands in for a stage-07 adapter: not a simulator class
        name = "Hardware-like"
        capabilities = InterfaceCapabilities(supports_listen_only=True)
        is_connected = False

        def _open(self, bitrate, channel): ...
        def _close(self): ...
        def receive(self, timeout): return None
        def bus_state(self): return BusState.ACTIVE

    registry = InterfaceRegistry()
    registry.register(InterfaceType("hw", "Hardware-like", HardwareLike))
    manager = ConnectionManager(audit, db, data_dir, registry=registry)
    TrainingService(manager, db, audit).start(BOOST)  # armed while nothing is connected
    interface, _ = manager.create_interface("hw", "CAN1")
    assert not hasattr(interface, "scenario")  # the runner is only ever handed to SimulatedInterface


def test_scenario_runs_on_the_simulator_and_attempt_is_stored(manager, db, audit, qtbot):
    training = TrainingService(manager, db, audit)
    manager.connect("simulator", 250_000)
    with pytest.raises(TrainingRefusedError, match="Disconnect the simulator"):
        training.start(BOOST)
    manager.disconnect()

    runner = training.start(BOOST)
    assert manager.scenario is runner and manager.simulation.vehicle_bitrate == 250_000
    manager.connect("simulator", 250_000)
    qtbot.waitUntil(lambda: len(manager.discovery.snapshot()) == 5, timeout=5000)  # 5 scenario ECUs
    assert manager.interface.read_voltage() == pytest.approx(27.8, abs=0.5)  # follows the scenario signal
    runner.set_speed(10.0)
    qtbot.waitUntil(lambda: any(e.dm1 and e.dm1.dtcs for e in manager.discovery.snapshot()), timeout=5000)
    engine = next(e for e in manager.discovery.snapshot() if e.source_address == 0x00)
    assert [(d.spn, d.fmi) for d in engine.dm1.dtcs] == [(102, 3)]

    runner.inject({"type": "bus_off"})
    qtbot.waitUntil(lambda: manager.interface.bus_state() is BusState.BUS_OFF, timeout=3000)

    training.record_hint()
    attempt = training.finish("SPN 102 FMI 3 on engine", "Check 5 V reference")
    assert attempt.answers["found"] == "SPN 102 FMI 3 on engine" and attempt.finished_at is not None
    assert training.attempts(BOOST)[0].hints_shown == 1
    actions = [e.action for e in audit.recent(category="user_action")]
    assert {"training_started", "training_hint_shown", "training_finished"} <= set(actions)
    manager.disconnect()
    training.stop()
    assert manager.scenario is None and manager.simulation is None


def test_scan_saved_on_simulator_is_flagged_training(qtbot, context):
    window = MainWindow(context)
    qtbot.addWidget(window)
    page, faults = window.tab_widgets["connection"], window.tab_widgets["fault_codes"]
    assert page.connect_bus()
    try:
        qtbot.waitUntil(lambda: bool(context.connection.discovery.snapshot()), timeout=5000)
        snapshot = faults.save_scan()
        assert snapshot.payload["is_training"] is True
        with context.db.session() as session:
            assert session.get(ScanSnapshot, snapshot.id).is_training is True
    finally:
        page.disconnect_bus()


def test_learning_tab_flow_and_banner(qtbot, context):
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    tab: LearningTab = window.tab_widgets["learning"]
    page = window.tab_widgets["connection"]
    assert tab.list.count() == 6
    assert window.training_banner.isHidden()

    tab.list.setCurrentRow(1)
    assert tab.selected().scenario_id == BOOST
    assert "Objectives" in tab.details.toPlainText()
    assert tab.start_selected()
    assert "is ready" in tab.state_label.text()
    assert not tab.sim_control.isEnabled()  # no simulator connected yet

    assert page.connect_bus()
    try:
        tab.refresh()
        assert window.training_banner.isVisible()
        assert "SIMULATION / TRAINING" in window.training_banner.text()
        assert "Boost pressure sensor" in window.training_banner.text()
        assert tab.sim_control.isEnabled()

        panel = tab.sim_control
        panel.type_combo.setCurrentIndex(panel.type_combo.findData("communication_failure"))
        panel.ecu_combo.setCurrentIndex(panel.ecu_combo.findData("ebs"))
        injection_id = panel.inject()
        assert injection_id is not None and panel.active_list.count() == 1
        panel.active_list.setCurrentRow(0)
        panel.remove_selected()
        assert panel.active_list.count() == 0
        assert "simulator_injection" in [e.action for e in context.audit.recent(category="user_action")]

        assert tab.show_hint() is not None
        tab.found_edit.setPlainText("Boost sensor circuit voltage high")
        attempt = tab.finish()
        assert attempt is not None and "Expected findings" in tab.feedback.toPlainText()

        window.apply_settings_change({"language": "fr"})
        tab.refresh()
        assert "SIMULATION / FORMATION" in window.training_banner.text()
        assert tab.start_button.text() == "Démarrer le scénario"
    finally:
        tab.stop()
    assert not context.connection.is_connected and context.training.active is None
    assert window.training_banner.isHidden()
