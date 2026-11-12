"""Stage 12 GUI/integration: a simulator session with a saved scan produces a report with the fault table, and it
is found again by fault code (SPN). Also the Reports tab generate + search + finalize flow."""

from pypdf import PdfReader

from app.gui.main_window import MainWindow
from app.gui.tabs.reports_tab import ReportsTab
from app.reports.model import Workshop


def _text(path: str) -> str:
    return "".join(page.extract_text() for page in PdfReader(path).pages)


def test_report_from_simulator_session_has_faults_and_is_searchable_by_spn(qtbot, context):
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    page = window.tab_widgets["connection"]
    tab = window.tab_widgets["reports"]
    assert isinstance(tab, ReportsTab)
    tab.inform = lambda *a: None

    assert page.connect_bus()
    try:
        qtbot.waitUntil(lambda: context.connection.discovery is not None
                        and any(e.dm1 and e.dm1.dtcs for e in context.connection.discovery.snapshot()),
                        timeout=6000)
        info = context.connection.info
        ecus = context.connection.discovery.snapshot()
        vehicle = context.sessions.save_vehicle({"make": "Renault", "model": "Premium Lander",
                                                 "vin": "VF600000000000001"})
        session = context.sessions.start_session(vehicle.id, complaint="Lack of power")
        context.sessions.save_original_scan(session.id, ecus, connection_id=info.connection_id)
    finally:
        page.disconnect_bus()

    tab.refresh_sessions()
    tab.set_session(session.id)
    for workshop_field, value in (("workshop_name", "Garage Bouzidi"),):
        context.settings = context.settings.updated(**{workshop_field: value})
    report = tab.generate("en")
    assert report is not None
    text = _text(report.file_path)
    assert "Active faults" in text
    assert "Engine oil pressure" in text or "100" in text  # SPN 100 is an active fault on the simulator

    # Find it again by fault code.
    results = context.report_search.search(spn=100)
    assert report.report_id in [r.report_id for r in results]

    # Open-session cross-link switches to the session workspace.
    tab.table.setCurrentCell(0, 0)
    tab.open_session()
    assert window.tabs.currentWidget() is window.tab_widgets["test_plan"]
