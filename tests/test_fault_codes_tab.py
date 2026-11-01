"""Fault codes tab (stage 04) on the simulator: groups, details, notes, save scan, guarded DM3 — EN and FR."""

from PySide6.QtGui import QGuiApplication

from app.core.config import Language
from app.gui.main_window import MainWindow
from app.gui.tabs.fault_codes_tab import Dm3Dialog, FaultCodesTab
from app.services.dm3_clear import CONFIRMATIONS


def _window(qtbot, context):
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    return window, window.tab_widgets["fault_codes"], window.tab_widgets["connection"]


def _select(tab: FaultCodesTab, group: str, spn: int):
    parent = tab.group_items[group]
    for index in range(parent.childCount()):
        child = parent.child(index)
        if child.text(0) == str(spn):
            tab.tree.setCurrentItem(child)
            return tab.selected_record()
    raise AssertionError(f"SPN {spn} not in {group}")


def test_four_groups_with_simulator_faults_and_details(qtbot, context):
    window, tab, page = _window(qtbot, context)
    assert isinstance(tab, FaultCodesTab)
    assert set(tab.group_counts()) == {"active", "previously_active", "communication", "app_suggestion"}
    assert page.connect_bus()
    try:
        qtbot.waitUntil(lambda: tab.refresh() or tab.group_counts()["active"] == 4, timeout=6000)
        counts = tab.group_counts()
        assert counts["previously_active"] == 0  # listen-only: DM2 is not broadcast by the simulator
        assert counts["app_suggestion"] == 1  # SPN 523 FMI 9 (update rate) → network hint, labelled
        assert tab.group_items["active"].text(0) == "Active (DM1) (4)"
        top = [tab.tree.topLevelItem(i) for i in range(4)]
        assert top == [tab.group_items[g] for g in ("active", "previously_active", "communication", "app_suggestion")]
        active = tab.group_items["active"]
        assert [active.child(i).text(0) for i in range(4)] == ["100", "110", "177", "523"]  # most serious first

        record = _select(tab, "active", 100)
        assert record.severity == "safety-critical"
        text = tab.details.toPlainText()
        assert "Reported by the ECU" in text and "mechanical gauge" in text
        assert "does not prove that a component is defective" in text
        assert "Requires OEM verification" in text

        tab.filter_edit.setText("oil pressure")
        visible = [tab.group_items["active"].child(i) for i in range(4)]
        assert [c.text(0) for c in visible if not c.isHidden()] == ["100"]
        tab.filter_edit.clear()

        copied = tab.copy_selected()
        assert QGuiApplication.clipboard().text() == copied and "SPN: 100" in copied

        tab.note_edit.setText("Measured 0.8 bar at idle with gauge")
        assert tab.add_note()
        assert "Measured 0.8 bar" in tab.details.toPlainText()
        assert context.audit.recent(category="user_action")[0].action == "fault_note_added"

        window.apply_settings_change({"language": "fr"})
        tab.refresh()
        assert tab.group_items["active"].text(0) == "Actifs (DM1) (4)"
        record = _select(tab, "active", 100)
        assert record.parameter_name == "Pression d'huile moteur"
        assert "Signalé par le calculateur" in tab.details.toPlainText()
    finally:
        page.disconnect_bus()


def test_dm3_needs_saved_scan_then_full_confirmation(qtbot, context):
    _, tab, page = _window(qtbot, context)
    assert tab.dm3_blockers() == ["not_connected"]
    assert not tab.clear_button.isEnabled()
    assert page.connect_bus()
    try:
        qtbot.waitUntil(lambda: bool(context.connection.discovery.snapshot()), timeout=5000)
        tab.refresh()
        assert tab.dm3_blockers() == ["no_snapshot"]
        assert not tab.clear_button.isEnabled()
        assert tab.clear_previous_faults() is None  # refused without a saved scan

        qtbot.waitUntil(lambda: len(context.connection.discovery.snapshot()) == 3, timeout=5000)
        snapshot = tab.save_scan()
        assert snapshot is not None and "Scan #" in tab.scan_label.text()
        tab.refresh()
        assert tab.clear_button.isEnabled()

        dialogs = []

        def cancel(dialog):
            dialogs.append(dialog)
            return False

        tab.run_dialog = cancel
        assert tab.clear_previous_faults() is None
        assert context.audit.recent(category="user_action")[0].action == "dm3_cancelled"

        messages = []
        tab.inform = lambda title, text: messages.append(text)

        def confirm(dialog: Dm3Dialog):
            assert "not known" in dialog.warning.text()  # DM2 never overheard: the app says so
            dialog.ecu_combo.setCurrentIndex(dialog.ecu_combo.findData(0x00))
            dialog.confirmation.setText("CLEAR")
            assert not dialog.buttons.buttons()[0].isEnabled()
            dialog.confirmation.setText(CONFIRMATIONS[Language.EN])
            return True

        tab.run_dialog = confirm
        outcome = tab.clear_previous_faults()
        assert outcome is not None and outcome.before == ((636, 2, 5, 0),) and outcome.after == ()
        assert "1 before, 0 after" in messages[-1]
        after = tab.save_after_snapshot()
        assert after is not None and after.id != snapshot.id
        commands = [e.action for e in context.audit.recent(category="command")]
        assert {"dm3_token_issued", "dm3_simulated_clear_completed", "dm3_after_snapshot_saved"} <= set(commands)
    finally:
        page.disconnect_bus()


def test_dm3_refusal_is_shown(qtbot, context):
    _, tab, page = _window(qtbot, context)
    assert page.connect_bus()
    try:
        qtbot.waitUntil(lambda: len(context.connection.discovery.snapshot()) == 3, timeout=5000)
        tab.save_scan()
        messages = []
        tab.inform = lambda title, text: messages.append(text)

        def wrong_word(dialog):
            dialog.confirmation.setText("wrong")  # the OK button stays disabled, but the service checks again
            return True

        tab.run_dialog = wrong_word
        assert tab.clear_previous_faults() is None
        assert messages == ["Clearing was refused: the confirmation word does not match."]
    finally:
        page.disconnect_bus()
