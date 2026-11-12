"""Main window: the twelve screens from the spec (§13), menus, status strip with the mode indicator.

Layout ("Liquid Glass" trial): a glass sidebar groups the screens; the page area shows a large title and the current
screen. ``self.tabs`` stays a ``QTabWidget`` (its tab bar hidden) so screens are still addressed the same way.
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.core.config import save_settings
from app.core.context import AppContext
from app.core.logging_setup import set_level
from app.gui.design.glass import GlassBackdrop, Sidebar
from app.gui.design.motion import fade_in
from app.gui.pages.connection_page import ConnectionPage
from app.gui.tabs.air_brake_tab import AirBrakeTab
from app.gui.tabs.circuit_assistant_tab import CircuitAssistantTab
from app.gui.tabs.dashboard_tab import DashboardTab
from app.gui.tabs.fault_codes_tab import FaultCodesTab
from app.gui.tabs.graphs_tab import GraphsTab
from app.gui.tabs.live_data_tab import LiveDataTab
from app.gui.tabs.test_plan_tab import TestPlanTab
from app.gui.tabs.vehicle_profile_tab import VehicleProfileTab
from app.gui.tabs.learning_tab import LearningTab
from app.gui.tabs.placeholder_tab import PlaceholderTab
from app.gui.tabs.reports_tab import ReportsTab
from app.gui.tabs.settings_tab import SettingsTab
from app.gui.theme import apply_theme
from app.i18n import set_language, tr, translator
from app.services.audit import AuditCategory
from app.services.live_decoder import LiveDataHub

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

# Sidebar: (group key or None for the bottom block, [(tab key, icon colour)]). Colours: system-style palette.
NAV_GROUPS: list[tuple[str | None, list[tuple[str, str]]]] = [
    ("diagnose", [("dashboard", "#007aff"), ("connection", "#34c759"), ("vehicle_profile", "#5856d6"),
                  ("fault_codes", "#ff3b30"), ("live_data", "#ff9500"), ("graphs", "#af52de")]),
    ("assistants", [("circuit_assistant", "#30b0c7"), ("air_brake", "#32ade6"), ("test_plan", "#ff2d55")]),
    ("workshop", [("reports", "#a2845e"), ("learning", "#ffb000")]),
    (None, [("settings", "#8e8e93")]),
]
MODE_STYLES = {"mode.no_bus": "none", "mode.listen_only": "listen_only", "mode.simulation_listen_only": "simulation"}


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
        # Stage 06: one place that says what the dashboard, live table and graphs show (live / simulation / playback).
        self.hub = LiveDataHub(context.connection)
        context.connection.stale_timeout_s = context.settings.stale_timeout_s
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
                widget.before_real_connection = self.real_adapter_notice
            elif key == "learning":
                connection_page = self.tab_widgets["connection"]
                assert isinstance(connection_page, ConnectionPage)
                widget = LearningTab(context.training, connection_page.disconnect_bus, self.update_connection_status)
            elif key == "dashboard":
                widget = DashboardTab(context.connection, self.hub)
            elif key == "live_data":
                widget = LiveDataTab(context.connection, self.hub, context.db,
                                     lambda: self.context.settings.stale_timeout_s)
            elif key == "graphs":
                widget = GraphsTab(self.hub, context.audit)
            elif key == "test_plan":
                widget = TestPlanTab(context.sessions, context.connection, context.knowledge, context.profiles_lib)
            elif key == "vehicle_profile":
                widget = VehicleProfileTab(context.profiles_lib, context.connection)
            elif key == "circuit_assistant":
                widget = CircuitAssistantTab(context.circuits, context.sessions, context.connection, self.hub)
            elif key == "air_brake":
                widget = AirBrakeTab(context.air_brake, context.sessions, lambda: self.context.settings,
                                     open_wheel_speed_test=lambda: self._open_circuit_for_spn(904),
                                     open_ebs_faults=self._open_ebs_faults)
            elif key == "reports":
                widget = ReportsTab(context.reports, context.report_search, context.sessions, context.connection,
                                    self.hub, lambda: self.context.settings, open_session=self._open_session)
            elif key == "fault_codes":
                widget = FaultCodesTab(
                    context.connection, context.knowledge, context.snapshots, lambda: self.context.settings
                )
            else:
                widget = PlaceholderTab(key, stage or "")
            self.tab_widgets[key] = widget
            self.tabs.addTab(widget, "")
        self.tabs.tabBar().hide()

        # Stage 10: "test this circuit" on a fault detail opens the circuit assistant on a matching template.
        fault_tab = self.tab_widgets["fault_codes"]
        if isinstance(fault_tab, FaultCodesTab):
            fault_tab.on_test_circuit = self._open_circuit_for_spn

        self.sidebar = Sidebar()
        for group, items in NAV_GROUPS:
            if group is None:
                self.sidebar.add_stretch()
            else:
                self.sidebar.add_group(group)
            for key, color in items:
                self.sidebar.add_item(key, color)
        self.sidebar.current_changed.connect(self._on_sidebar_changed)
        self.tabs.currentChanged.connect(self._on_page_changed)

        self.page_title = QLabel()
        self.page_title.setObjectName("pageTitle")
        self.page_subtitle = QLabel()
        self.page_subtitle.setObjectName("secondary")
        self.page_subtitle.setWordWrap(True)

        self.connection_label = QLabel()
        self.connection_label.setObjectName("secondary")
        self.mode_indicator = QLabel()
        self.mode_indicator.setObjectName("modeIndicator")
        self._mode_key = "mode.no_bus"
        self.status_strip = QFrame()
        self.status_strip.setObjectName("statusStrip")
        strip = QHBoxLayout(self.status_strip)
        strip.setContentsMargins(16, 6, 8, 6)
        strip.addWidget(self.connection_label, 1)
        strip.addWidget(self.mode_indicator)

        # Stage 05: impossible-to-miss banner whenever the simulator (training truck) is connected.
        self.training_banner = QLabel()
        self.training_banner.setObjectName("trainingBanner")
        self.training_banner.setWordWrap(True)
        self.training_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.training_banner.setStyleSheet(
            "background:#ff9f0a;color:#1d1d1f;font-weight:800;font-size:14pt;padding:8px 14px;border-radius:12px;")
        self.training_banner.hide()

        page = QVBoxLayout()
        page.setContentsMargins(8, 4, 0, 0)
        page.setSpacing(2)
        page.addWidget(self.training_banner)
        page.addWidget(self.page_title)
        page.addWidget(self.page_subtitle)
        page.addSpacing(6)
        page.addWidget(self.tabs, 1)
        page.addSpacing(8)
        page.addWidget(self.status_strip)

        self.backdrop = GlassBackdrop()
        root = QHBoxLayout(self.backdrop)
        root.setContentsMargins(14, 8, 14, 14)
        root.setSpacing(14)
        root.addWidget(self.sidebar)
        root.addLayout(page, 1)
        self.setCentralWidget(self.backdrop)
        self.statusBar().hide()

        self._build_menus()

        self.resize(1280, 800)
        self.retranslate_ui()
        self.sidebar.set_current(TAB_SPECS[self.tabs.currentIndex()][0], animate=False)
        self._update_page_header()

    def _on_sidebar_changed(self, key: str) -> None:
        self.tabs.setCurrentWidget(self.tab_widgets[key])

    def _open_circuit_for_spn(self, spn: int, fmi: int | None = None) -> None:
        circuit_tab = self.tab_widgets["circuit_assistant"]
        if isinstance(circuit_tab, CircuitAssistantTab) and circuit_tab.start_for_spn(spn, fmi):
            self.tabs.setCurrentWidget(circuit_tab)

    def _open_session(self, session_id: int) -> None:
        """Stage 12: open a session in the Session workspace (from a report)."""
        test_plan = self.tab_widgets["test_plan"]
        if isinstance(test_plan, TestPlanTab):
            index = test_plan.session_combo.findData(session_id)
            if index >= 0:
                test_plan.session_combo.setCurrentIndex(index)
            self.tabs.setCurrentWidget(test_plan)

    def _open_ebs_faults(self) -> None:
        """Stage 11: open the Fault codes view filtered to the brake system."""
        fault_tab = self.tab_widgets["fault_codes"]
        if isinstance(fault_tab, FaultCodesTab):
            fault_tab.filter_edit.setText(tr("air_brake.ebs_filter"))
            self.tabs.setCurrentWidget(fault_tab)

    def _on_page_changed(self, index: int) -> None:
        key = TAB_SPECS[index][0]
        if self.sidebar.current != key:
            self.sidebar.set_current(key)
        self._update_page_header()
        widget = self.tabs.widget(index)
        if widget is not None and widget.isVisible():
            fade_in(widget)

    def _update_page_header(self) -> None:
        key = TAB_SPECS[self.tabs.currentIndex()][0]
        self.page_title.setText(tr(f"tab.{key}"))
        self.page_subtitle.setText(tr(f"tab.{key}.description"))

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
        self.sidebar.title.setText(tr("app.title"))
        self.sidebar.subtitle.setText(tr("nav.subtitle", version=__version__))
        for group, label in self.sidebar.group_labels.items():
            label.setText(tr(f"nav.group.{group}").upper())
        self.sidebar.set_texts(lambda key: tr(f"tab.{key}").replace("&", "&&"))
        self._update_page_header()
        self.file_menu.setTitle(tr("menu.file"))
        self.quit_action.setText(tr("menu.file.quit"))
        self.help_menu.setTitle(tr("menu.help"))
        self.about_action.setText(tr("menu.help.about"))
        self.update_connection_status()
        self.setLayoutDirection(layout_direction())

    def update_connection_status(self) -> None:
        info = self.context.connection.info
        self.update_training_banner()
        if info is None:
            self.connection_label.setText(tr("status.not_connected"))
            self.set_mode_indicator("mode.no_bus")
            return
        self.connection_label.setText(
            tr("status.connected", interface=info.interface_name, bitrate=info.bitrate // 1000, channel=info.channel)
        )
        self.set_mode_indicator("mode.simulation_listen_only" if info.is_simulation else "mode.listen_only")

    def real_adapter_notice(self) -> bool:
        """Stage 07: one-time safety notice before the first connection to a real adapter (audited)."""
        if self.context.settings.real_adapter_notice_shown:
            return True
        box = QMessageBox(QMessageBox.Icon.Warning, tr("real_notice.title"), tr("real_notice.text"),
                          QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel, self)
        box.button(QMessageBox.StandardButton.Ok).setText(tr("real_notice.accept"))
        if not self.run_notice(box):
            self.context.audit.record(AuditCategory.SAFETY, "real_adapter_notice_declined", {})
            return False
        self.context.audit.record(AuditCategory.SAFETY, "real_adapter_notice_acknowledged", {})
        self.apply_settings_change({"real_adapter_notice_shown": True})
        return True

    def run_notice(self, box: QMessageBox) -> bool:
        """Shows the notice; tests replace it."""
        return box.exec() == QMessageBox.StandardButton.Ok

    def update_training_banner(self) -> None:
        info = self.context.connection.info
        scenario = self.context.training.active
        if info is None or not info.is_simulation:
            self.training_banner.hide()
            return
        text = tr("training.banner")
        if scenario is not None:
            text += " — " + tr("training.banner_scenario", title=scenario.title.text(translator().language))
        self.training_banner.setText(text)
        self.training_banner.show()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt API)
        live_tab = self.tab_widgets["live_data"]
        if isinstance(live_tab, LiveDataTab):
            live_tab.stop_all()
        connection_page = self.tab_widgets["connection"]
        if isinstance(connection_page, ConnectionPage) and self.context.connection.is_connected:
            connection_page.disconnect_bus()
        super().closeEvent(event)

    def set_mode_indicator(self, key: str) -> None:
        """Later stages show SIMULATION / LISTEN-ONLY / READ REQUESTS / WRITE ARMED here."""
        self._mode_key = key
        self.mode_indicator.setText(tr(key))
        self.mode_indicator.setProperty("mode", MODE_STYLES.get(key, "none"))
        self.mode_indicator.style().unpolish(self.mode_indicator)
        self.mode_indicator.style().polish(self.mode_indicator)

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
            self.backdrop.refresh_theme()
            self.sidebar.update()
        if "stale_timeout_s" in diff:
            self.context.connection.stale_timeout_s = new.stale_timeout_s
        if "log_level" in diff:
            set_level(new.log_level)
        return True

    def show_about(self) -> None:
        QMessageBox.about(self, tr("about.title"), tr("about.text", version=__version__))
