import json

from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

from app.core.config import Theme
from app.gui.main_window import TAB_SPECS, MainWindow
from app.gui.tabs.settings_tab import SettingsTab
from app.gui.theme import MIN_CONTROL_HEIGHT_PX, apply_theme, build_palette


def _window(qtbot, context) -> MainWindow:
    window = MainWindow(context)
    qtbot.addWidget(window)
    window.show()
    return window


def test_main_window_has_all_twelve_tabs(qtbot, context):
    window = _window(qtbot, context)
    assert window.tabs.count() == 12 == len(TAB_SPECS)
    titles = [window.tabs.tabText(i).replace("&&", "&") for i in range(window.tabs.count())]
    assert titles == [
        "Dashboard",
        "Connection & Connector",
        "Vehicle profile",
        "Fault codes",
        "Live data",
        "Graphs",
        "Circuit assistant",
        "Air/brake assistant",
        "Test plan",
        "Reports",
        "Settings",
        "Learning mode",
    ]
    assert isinstance(window.tab_widgets["settings"], SettingsTab)


def test_status_bar_shows_not_connected_and_mode(qtbot, context):
    window = _window(qtbot, context)
    assert window.connection_label.text() == "Not connected"
    assert window.mode_indicator.text() == "NO BUS CONNECTION"


def test_theme_switch(qtbot, context):
    window = _window(qtbot, context)
    app = QApplication.instance()
    apply_theme(app, Theme.DARK)
    dark = app.palette().color(QPalette.ColorRole.Window)

    settings_tab: SettingsTab = window.tab_widgets["settings"]
    settings_tab.theme_combo.setCurrentIndex(settings_tab.theme_combo.findData("light"))

    assert context.settings.theme is Theme.LIGHT
    assert app.palette().color(QPalette.ColorRole.Window) != dark
    assert app.palette().color(QPalette.ColorRole.Window) == build_palette(Theme.LIGHT).color(QPalette.ColorRole.Window)
    assert json.loads(context.settings_path.read_text(encoding="utf-8"))["theme"] == "light"
    change = context.audit.recent(category="user_action")[0]
    assert change.action == "settings_changed"
    assert change.details == {"theme": {"old": "dark", "new": "light"}}


def test_language_switch_live(qtbot, context):
    window = _window(qtbot, context)
    settings_tab: SettingsTab = window.tab_widgets["settings"]
    settings_tab.language_combo.setCurrentIndex(settings_tab.language_combo.findData("fr"))

    assert context.settings.language.value == "fr"
    assert window.tabs.tabText(10) == "Paramètres"
    assert window.connection_label.text() == "Non connecté"
    assert settings_tab.theme_combo.itemText(settings_tab.theme_combo.findData("dark")) == "Sombre"

    settings_tab.language_combo.setCurrentIndex(settings_tab.language_combo.findData("en"))
    assert window.tabs.tabText(10) == "Settings"


def test_stale_timeout_saved(qtbot, context):
    window = _window(qtbot, context)
    settings_tab: SettingsTab = window.tab_widgets["settings"]
    settings_tab.stale_spin.setValue(7.5)
    assert context.settings.stale_timeout_s == 7.5
    assert json.loads(context.settings_path.read_text(encoding="utf-8"))["stale_timeout_s"] == 7.5


def test_invalid_change_is_refused_and_not_saved(qtbot, context, monkeypatch):
    window = _window(qtbot, context)
    warnings = []
    monkeypatch.setattr("app.gui.main_window.QMessageBox.warning", lambda *args: warnings.append(args))
    assert window.apply_settings_change({"stale_timeout_s": 999}) is False
    assert warnings
    assert context.settings.stale_timeout_s == 3.0
    assert not context.settings_path.exists()


def test_settings_tab_shows_data_folder(qtbot, context):
    window = _window(qtbot, context)
    settings_tab: SettingsTab = window.tab_widgets["settings"]
    assert settings_tab.data_folder_edit.text() == str(context.data_dir)
    assert settings_tab.data_folder_edit.isReadOnly()


def test_buttons_are_workshop_sized(qtbot, context):
    window = _window(qtbot, context)
    apply_theme(QApplication.instance(), Theme.DARK)
    button = window.tab_widgets["settings"].open_folder_button
    assert button.height() >= MIN_CONTROL_HEIGHT_PX


def test_about_text_states_safety_scope(qtbot, context, monkeypatch):
    window = _window(qtbot, context)
    shown = []
    monkeypatch.setattr("app.gui.main_window.QMessageBox.about", lambda parent, title, text: shown.append(text))
    window.show_about()
    assert "Diagnostics only" in shown[0]
    assert "never programs or flashes" in shown[0]


def test_ampersand_in_tab_title_is_shown_literally(qtbot, context):
    window = _window(qtbot, context)
    # A single "&" would be eaten as a keyboard-shortcut marker ("Connection_Connector").
    assert window.tabs.tabText(1) == "Connection && Connector"


def test_settings_form_has_visible_labels(qtbot, context):
    window = _window(qtbot, context)
    settings_tab: SettingsTab = window.tab_widgets["settings"]
    labels = [settings_tab.language_label, settings_tab.theme_label, settings_tab.stale_label,
              settings_tab.data_folder_label]
    assert [label.text() for label in labels] == ["Language", "Theme", "Stale value timeout", "Data folder"]
    window.tabs.setCurrentWidget(settings_tab)
    assert all(label.isVisible() for label in labels)


def test_settings_tab_follows_changes_made_elsewhere(qtbot, context):
    window = _window(qtbot, context)
    assert window.apply_settings_change({"language": "fr", "theme": "light"})
    settings_tab: SettingsTab = window.tab_widgets["settings"]
    assert settings_tab.language_combo.currentData() == "fr"
    assert settings_tab.theme_combo.currentData() == "light"
