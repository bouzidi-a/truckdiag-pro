"""Focused GUI verification for the Stage 03 connector workflow."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QWizard

from app.communication.transmit_guard import TransmitLevel
from app.gui.pages.connection_page import ConnectionPage
from app.gui.pages.connector_test_page import ConnectorTestPage
from app.gui.wizards.connect_wizard import ConnectWizard
from app.i18n import set_language


def _wizard(qtbot, context) -> ConnectWizard:
    wizard = ConnectWizard(
        context.connection,
        context.catalog,
        context.profiles,
        connect=lambda _request: False,
        disconnect=lambda: None,
        check_duration_s=0.0,
        autodetect_listen_s=0.0,
    )
    qtbot.addWidget(wizard)
    wizard.connector = next(item for item in context.catalog.connectors() if item.is_supported)
    wizard.cable = context.catalog.cables(wizard.connector.connector_id)[0]
    wizard.interface_key = "simulation"
    return wizard


def _actions(context, category: str | None = None) -> list[str]:
    return [entry.action for entry in context.audit.recent(200, category=category)]


def _set_profile_fields(wizard: ConnectWizard, name: str, notes: str = "") -> None:
    wizard.save_page.name_edit.setText(name)
    wizard.save_page.notes_edit.setText(notes)


def test_save_page_widget_signals_update_completion(qtbot, context):
    wizard = _wizard(qtbot, context)
    page = wizard.save_page

    page.name_edit.clear()
    assert not page.isComplete()
    with qtbot.waitSignal(page.completeChanged):
        qtbot.keyClicks(page.name_edit, "Workshop profile")
    assert page.isComplete()

    page.name_edit.clear()
    assert not page.isComplete()
    with qtbot.waitSignal(page.completeChanged):
        page.save_check.setChecked(False)
    assert page.isComplete()


def test_wizard_checklist_blocks_progress_and_is_audited(qtbot, context):
    wizard = _wizard(qtbot, context)
    page = wizard.checklist_page

    assert not page.isComplete()
    assert not wizard.button(QWizard.WizardButton.NextButton).isEnabled() or wizard.currentPage() is not page

    page.checklist.tick_all()
    assert page.isComplete()
    assert page.validatePage()

    actions = _actions(context, "user_action")
    assert actions.count("checklist_item") == len(page.checklist.checks)
    assert "checklist_ignition_state" in actions
    assert "checklist_confirmed" in actions


def test_wizard_setup_only_carries_visible_checked_oem_acknowledgement(qtbot, context):
    wizard = _wizard(qtbot, context)
    wizard.interface_key = context.connection.registry.available()[0].key
    wizard.channel_page.ack.setVisible(True)

    assert not wizard.request().setup.oem_pin_acknowledged
    wizard.channel_page.ack.setChecked(True)
    assert wizard.request().setup.oem_pin_acknowledged

    wizard.channel_page.ack.setVisible(False)
    assert not wizard.request().setup.oem_pin_acknowledged


def test_wizard_finishes_listen_only_and_profile_round_trip(qtbot, context):
    wizard = _wizard(qtbot, context)
    _set_profile_fields(wizard, "Workshop Deutsch profile", "GUI round trip")

    assert wizard.save_page.validatePage()
    saved = wizard.saved_profile
    assert saved is not None and saved.id is not None
    loaded = context.profiles.get(saved.id)
    assert loaded.name == saved.name
    assert loaded.connector_id == saved.connector_id
    assert loaded.cable_id == saved.cable_id
    assert loaded.interface_type == saved.interface_type
    assert loaded.channel == saved.channel
    assert loaded.bitrate == saved.bitrate
    assert loaded.notes == saved.notes
    assert loaded.last_used_at is not None

    wizard.accept()
    assert context.connection.guard.level is TransmitLevel.LISTEN_ONLY
    finished = next(entry for entry in context.audit.recent(50) if entry.action == "wizard_finished")
    assert finished.details["transmit_level"] == "listen_only"
    assert finished.details["profile_id"] == saved.id


def test_connection_page_profile_load_and_channel_audit(qtbot, context):
    wizard = _wizard(qtbot, context)
    _set_profile_fields(wizard, "Loaded in connection page")
    assert wizard.save_page.validatePage()
    assert wizard.saved_profile is not None

    page = ConnectionPage(context.connection, context.catalog, context.profiles)
    qtbot.addWidget(page)
    page.load_profile(wizard.saved_profile.id)
    assert page.connector_combo.currentData() == wizard.saved_profile.connector_id
    assert page.cable_combo.currentData() == wizard.saved_profile.cable_id
    assert page.channel_combo.currentData() == wizard.saved_profile.channel
    assert page.bitrate_combo.currentData() == wizard.saved_profile.bitrate

    other = next(i for i in range(page.channel_combo.count()) if page.channel_combo.itemData(i) != page.channel_combo.currentData())
    page.channel_combo.setCurrentIndex(other)
    assert "channel_selected" in _actions(context, "connection")
    assert "profile_loaded" in _actions(context, "user_action")


def test_connector_test_page_smoke_and_records_guided_test(qtbot, context):
    page = ConnectorTestPage(context.connection, lambda: None, presence_duration_s=0.0)
    qtbot.addWidget(page)
    page.show()
    page.refresh()

    assert page.status_box.title()
    assert page.presence_button.text()
    assert len(page.high_low_checks) == 6
    for check in page.high_low_checks.values():
        check.setChecked(True)
    assert page.record_high_low()
    assert "can_high_low_verification" in _actions(context, "user_action")


@pytest.mark.parametrize("language", ["en", "fr"])
def test_all_stage03_screens_smoke_in_both_languages(qtbot, context, language):
    set_language(language)
    connection = ConnectionPage(context.connection, context.catalog, context.profiles)
    wizard = _wizard(qtbot, context)
    connector_test = ConnectorTestPage(context.connection, lambda: None, presence_duration_s=0.0)
    for widget in (connection, wizard, connector_test):
        qtbot.addWidget(widget)
        widget.show()

    assert connection.connect_button.text()
    assert wizard.windowTitle()
    assert wizard.checklist_page.checklist.intro.text()
    assert connector_test.status_box.title()
    assert connector_test.high_low_warning.text()
    if language == "fr":
        assert "Connect" in connection.connect_button.text()
        assert "camion" in wizard.windowTitle().lower()
        assert connector_test.status_box.title() == "Liaison physique"
    else:
        assert "Connect" in connection.connect_button.text()
        assert "truck" in wizard.windowTitle().lower()
        assert connector_test.status_box.title() == "Physical link"
