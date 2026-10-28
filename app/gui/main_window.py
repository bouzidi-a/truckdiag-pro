"""Main window: the twelve tabs from the spec (§13), menus, status bar with the mode indicator."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QMessageBox, QTabWidget, QWidget

from app import __version__
from app.core.config import save_settings
from app.core.context import AppContext
from app.core.logging_setup import set_level
from app.gui.pages.connection_page import ConnectionPage
from app.gui.tabs.placeholder_tab import PlaceholderTab
from app.gui.tabs.settings_tab import SettingsTab
from app.gui.theme import apply_theme
from app.i18n import set_language, tr, translator
from app.services.audit import AuditCategory

log = logging.getLogger(__name__)

# (tab key, stage that builds the real screen). Order follows the spec §13.
TAB_SPECS: list[tuple[str, str | None]] = [
    ("dashboard", "06"),
    ("connection", "03"),  # Connection & Connector page
    ("vehicle_profile", "09"),
    ("fault_codes", "04"),
    ("live_data", "06"),
    ("graphs", "06"),
    ("circuit_assistant", "10"),
    ("air_brake", "11"),
    ("test_plan", "08"),
    ("reports", "12"),
    ("settings", None),
    ("learning", "05"),
]


def layout_direction() -> Qt.LayoutDirection:
    if translator().direction == "rtl":
        return Qt.LayoutDirection.RightToLeft
    return Qt.LayoutDirection.LeftToRight


class MainWindow(QMainWindow):
    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.context = context
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tab_widgets: dict[str, QWidget] = {}
        for key, stage in TAB_SPECS:
            if key == "settings":
                widget: QWidget = SettingsTab(context.settings, context.data_dir, self.apply_settings_change)
            elif key == "connection":
                widget = ConnectionPage(
                    context.connection,
                    context.catalog,
                    context.profiles,
                    self.update_connection_status,
                    lambda: self.context.settings.voltage_thresholds,
                )
            else:
                widget = PlaceholderTab(key, stage or "")
            self.tab_widgets[key] = widget
            self.tabs.addTab(widget, "")
        self.setCentralWidget(self.tabs)

        self._build_menus()

        self.connection_label = QLabel()
        self.mode_indicator = QLabel()
        self.mode_indicator.setObjectName("modeIndicator")
        self._mode_key = "mode.no_bus"
        self.statusBar().addWidget(self.connection_label, 1)
        self.statusBar().addPermanentWidget(self.mode_indicator)

        self.resize(1280, 800)
        self.retranslate_ui()

    def _build_menus(self) -> None:
        self.file_menu = self.menuBar().addMenu("")
        self.quit_action = QAction(self)
        self.quit_action.triggered.connect(self.close)
        self.file_menu.addAction(self.quit_action)

        self.help_menu = self.menuBar().addMenu("")
        self.about_action = QAction(self)
        self.about_action.triggered.connect(self.show_about)
        self.help_menu.addAction(self.about_action)

    def retranslate_ui(self) -> None:
        self.setWindowTitle(tr("app.title"))
        for index, (key, _stage) in enumerate(TAB_SPECS):
            # "&&" shows a literal "&" (a single "&" would mark a keyboard shortcut in a tab title).
            self.tabs.setTabText(index, tr(f"tab.{key}").replace("&", "&&"))
            widget = self.tab_widgets[key]
            if hasattr(widget, "retranslate_ui"):
                widget.retranslate_ui()
        self.file_menu.setTitle(tr("menu.file"))
        self.quit_action.setText(tr("menu.file.quit"))
        self.help_menu.setTitle(tr("menu.help"))
        self.about_action.setText(tr("menu.help.about"))
        self.update_connection_status()
        self.setLayoutDirection(layout_direction())

    def update_connection_status(self) -> None:
        info = self.context.connection.info
        if info is None:
            self.connection_label.setText(tr("status.not_connected"))
            self.set_mode_indicator("mode.no_bus")
            return
        self.connection_label.setText(
            tr("status.connected", interface=info.interface_name, bitrate=info.bitrate // 1000, channel=info.channel)
        )
        self.set_mode_indicator("mode.simulation_listen_only" if info.is_simulation else "mode.listen_only")

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt API)
        connection_page = self.tab_widgets["connection"]
        if isinstance(connection_page, ConnectionPage) and self.context.connection.is_connected:
            connection_page.disconnect_bus()
        super().closeEvent(event)

    def set_mode_indicator(self, key: str) -> None:
        """Later stages show SIMULATION / LISTEN-ONLY / READ REQUESTS / WRITE ARMED here."""
        self._mode_key = key
        self.mode_indicator.setText(tr(key))

    def apply_settings_change(self, changes: dict[str, Any]) -> bool:
        old = self.context.settings
        try:
            new = old.updated(**changes)
        except ValidationError as exc:
            QMessageBox.warning(self, tr("dialog.error"), tr("settings.invalid_value", error=exc.errors()[0]["msg"]))
            return False
        diff = {
            field: {"old": old.model_dump(mode="json")[field], "new": value}
            for field, value in new.model_dump(mode="json").items()
            if old.model_dump(mode="json")[field] != value
        }
        if not diff:
            return True
        save_settings(new, self.context.settings_path)
        self.context.settings = new
        settings_tab = self.tab_widgets["settings"]
        if isinstance(settings_tab, SettingsTab):
            settings_tab.set_settings(new)
        self.context.audit.record(AuditCategory.USER_ACTION, "settings_changed", diff)
        log.info("Settings changed: %s", diff)

        if "language" in diff:
            set_language(new.language.value)
            app = QApplication.instance()
            if app is not None:
                app.setLayoutDirection(layout_direction())
            self.retranslate_ui()
        if "theme" in diff:
            app = QApplication.instance()
            if app is not None:
                apply_theme(app, new.theme)
        if "log_level" in diff:
            set_level(new.log_level)
        return True

    def show_about(self) -> None:
        QMessageBox.about(self, tr("about.title"), tr("about.text", version=__version__))
