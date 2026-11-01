"""Network panel in the Connection tab (stage 02): ECU list and simple DTC list, EN and FR."""

from app.gui.main_window import MainWindow
from app.gui.pages.connection_page import ConnectionPage


def _cells(table, column):
    return [table.item(row, column).text() for row in range(table.rowCount())]


def test_network_panel_shows_ecus_and_dtcs(qtbot, context):
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    tab: ConnectionPage = window.tab_widgets["connection"]
    panel = tab.network_panel
    assert "Listen-only" in panel.note_label.text()
    assert "does not prove" in panel.dtc_note.text()
    assert tab.connect_bus()
    try:
        qtbot.waitUntil(lambda: panel.ecu_table.rowCount() == 3 and panel.dtc_table.rowCount() == 4, timeout=5000)
        qtbot.waitUntil(lambda: "Not received" not in _cells(panel.ecu_table, 2), timeout=5000)
        assert _cells(panel.ecu_table, 0) == ["0x00 (0)", "0x03 (3)", "0x0B (11)"]
        assert _cells(panel.ecu_table, 1) == ["Engine #1", "Transmission #1", "Brakes – system controller"]
        assert _cells(panel.ecu_table, 2) == ["10000000000E0001", "10000300000E0003", "10000900000E000B"]
        assert panel.ecu_table.item(1, 2).toolTip() == (
            "NAME 10000300000E0003: function 3, manufacturer code 0, ECU instance 0, industry group 1")
        assert _cells(panel.ecu_table, 4) == ["2", "2", "0"]
        assert _cells(panel.ecu_table, 5) == ["Not received"] * 3  # listen-only: identification needs requests
        assert _cells(panel.dtc_table, 0) == ["0x00 Engine #1"] * 2 + ["0x03 Transmission #1"] * 2
        assert _cells(panel.dtc_table, 2) == ["110", "100", "177", "523"]
        assert _cells(panel.dtc_table, 1) == ["Active (DM1)"] * 4
        assert _cells(panel.dtc_table, 4) == ["3", "1", "2", "n/a"]
        assert _cells(panel.dtc_table, 6)[0] == "Amber warning"
        assert _cells(panel.dtc_table, 7) == ["", "", "", "Legacy format — requires verification"]

        window.apply_settings_change({"language": "fr"})
        assert tab.right_tabs.tabText(0) == "Bus && calculateurs"
        assert _cells(panel.dtc_table, 1) == ["Actif (DM1)"] * 4
        assert _cells(panel.dtc_table, 7)[3] == "Ancien format — à vérifier"
        assert panel.dtc_table.horizontalHeaderItem(6).text() == "Voyants"
        assert "Écoute seule" in panel.note_label.text()
    finally:
        tab.disconnect_bus()
    # After disconnecting the last result stays visible; the next connection starts empty.
    assert panel.ecu_table.rowCount() == 3
