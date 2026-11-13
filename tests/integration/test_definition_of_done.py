"""Stage 13 — definition-of-done integration test (spec §17).

One end-to-end pass on the simulated bus through the whole workflow: start the app, connect in simulation at a
bitrate, discover ECUs, read DM1/DM2 faults, see live data, record and export, build a session test plan, take an
electrical and a pneumatic measurement, generate a PDF report, match the Renault profile, and confirm training
isolation. Everything stays listen-only. This is the acceptance gate the owner signs off before v1.0.
"""

from pathlib import Path

from pypdf import PdfReader

from app.assistants.air_brake.records import Side, SlackType
from app.gui.main_window import MainWindow
from app.gui.tabs.fault_codes_tab import FaultCodesTab
from app.services.export import export_csv
from app.services.recorder import Recorder


def test_definition_of_done_on_the_simulator(qtbot, context, tmp_path):
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    page = window.tab_widgets["connection"]
    fault_tab = window.tab_widgets["fault_codes"]
    assert isinstance(fault_tab, FaultCodesTab)

    # 1–2. Start the app and connect in simulation at a bitrate.
    assert page.connect_bus()
    info = context.connection.info
    assert info is not None and info.is_simulation and info.bitrate == 250_000

    try:
        # 3–4. Discover ECUs and decode DM1 faults to SPN/FMI/OC/ECU/description.
        qtbot.waitUntil(lambda: fault_tab.refresh() or fault_tab.group_counts()["active"] >= 4, timeout=8000)
        ecus = context.connection.discovery.snapshot()
        assert {e.source_address for e in ecus} >= {0x00, 0x0B}  # engine and brakes present
        record = None
        active = fault_tab.group_items["active"]
        for i in range(active.childCount()):
            if active.child(i).text(0) == "100":
                fault_tab.tree.setCurrentItem(active.child(i))
                record = fault_tab.selected_record()
        assert record is not None and record.reported.spn == 100 and record.reported.fmi is not None
        assert record.failure_description and record.severity == "safety-critical"

        # 5. Live data present.
        store = context.connection.live.store
        qtbot.waitUntil(lambda: store.signal("engine_speed") is not None
                        and store.signal("engine_speed").value is not None, timeout=6000)
        assert store.signal("coolant_temp").value is not None

        # 6. Record and export.
        recorder = Recorder(context.db, context.audit, store, is_training=True)
        recorder.start()
        qtbot.wait(600)
        recorder.flush()
        summary = recorder.stop()
        assert summary.recording_id is not None and summary.samples > 0
        csv_path = tmp_path / "recording.csv"
        assert export_csv(context.db, summary.recording_id, csv_path, store.catalog) > 0
        assert csv_path.exists() and csv_path.read_text(encoding="utf-8").count("\n") > 1

        # 7. Session + test plan from the active faults.
        vehicle = context.sessions.save_vehicle({"make": "Renault", "model": "Premium Lander",
                                                 "vin": "VF600000000000001"})
        session = context.sessions.start_session(vehicle.id, is_training=True, complaint="Lack of power")
        context.sessions.save_original_scan(session.id, ecus, connection_id=info.connection_id)
        plan = context.sessions.add_test_steps_from_guidance(
            session.id, ["Check oil pressure with a gauge"], spn=100, fmi=record.reported.fmi)
        assert plan and context.sessions.test_steps(session.id)

        # 8. Electrical (circuit) measurement.
        circuit = context.circuits.run(session.id, "boost_pressure_sensor_3wire",
                                       {"battery_voltage": 27.0, "reference_voltage": 0.2,
                                        "ground_drop": 0.02, "signal_voltage": 0.7})
        assert circuit.result == "fail" and "reference" in circuit.summary.lower()

        # 9. Pneumatic (air/brake) measurement behind the safety gate.
        context.air_brake.confirm_safety(session.id)
        leak = context.air_brake.run_leak_down(session.id, applied=False, start_kpa=700, end_kpa=660, seconds=60)
        assert leak.result == "fail"
        context.air_brake.add_wheel_record(session.id, axle=1, side=Side.LEFT, chamber_type="T30",
                                           stroke_mm=40.0, slack_type=SlackType.AUTOMATIC, free_stroke_mm=10.0)

        # 10. PDF report (EN + FR), with the fault table and the disclaimer.
        report_en = context.reports.generate(session.id, "en")
        report_fr = context.reports.generate(session.id, "fr")
        assert report_fr.version == 2
        text = "".join(p.extract_text() for p in PdfReader(report_en.file_path).pages)
        assert "Active faults" in text and "do not by themselves prove" in text
        assert "NOT A VEHICLE REPORT" in text  # training session watermark

        # 11. Renault profile is matched by make/model.
        assert context.profiles_lib.best_for(make="Renault", model="Premium Lander 440") == "renault_premium_lander"

        # 12. Training isolation: a scenario cannot start while an adapter is connected.
        import pytest
        from app.services.training import TrainingRefusedError
        with pytest.raises(TrainingRefusedError):
            context.training.start("s05_air_pressure_slow")
    finally:
        page.disconnect_bus()

    # After disconnecting, a training scenario can be started (and stays training-only).
    runner = context.training.start("s01_healthy_truck")
    assert runner is not None and context.training.active.scenario_id == "s01_healthy_truck"
    context.training.stop()
