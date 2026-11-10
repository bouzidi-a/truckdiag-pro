""""Connection & Connector" page (stage 03; replaces the stage-01 Connection tab layout).

Top: the data-path diagram (Truck ECUs → CAN bus → connector → adapter cable → interface → PC) and the four
plain-language sentences. Left: connector selector with pinout, adapter cable with mapping validation, interface /
channel / bitrate / termination, and (simulator only) the simulated-truck controls. Right: bus status and the J1939
network, raw frames, the Connector Test screen and the connection log. Profiles can be saved, loaded and deleted.

Connecting always goes through the pre-connection checklist (wizard or quick connect) and always ends in
LISTEN-ONLY. All logic lives in services; this page only shows and forwards.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from dataclasses import replace
from datetime import UTC

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.communication.can_frame_listener import BusStatistics, BusWarning
from app.communication.connectors.cable import AdapterCable
from app.communication.connectors.model import DiagnosticConnector
from app.communication.connectors.simulated_connection import BusFault, SimulatedConnectionState, Wiring
from app.communication.connectors.validation import CableReport, Severity, validate_cable
from app.communication.frame import CanFrame
from app.communication.interface import (
    DEFAULT_BITRATE,
    DEFAULT_CHANNEL,
    SUPPORTED_BITRATES,
    InterfaceCapabilities,
    InterfaceError,
)
from app.communication.simulated import SimulatedInterface
from app.core.config import VoltageThresholds
from app.gui.bus_bridge import BusBridge
from app.gui.design.glass import GlassCard
from app.gui.connector_texts import (
    SEVERITY_COLORS,
    bitrate_text,
    connector_name,
    connector_summary,
    warning_text,
)
from app.gui.pages.connector_test_page import ConnectorTestPage
from app.gui.tabs.network_panel import NetworkPanel
from app.gui.widgets.cable_mapping_table import CableEditorDialog, CableMappingTable, preset_label
from app.gui.widgets.checklist import ChecklistDialog
from app.gui.widgets.data_path_diagram import DataPathDiagram
from app.gui.widgets.frame_table import COLUMNS as FRAME_COLUMNS
from app.gui.widgets.frame_table import MAX_TABLE_ROWS, FrameTableModel
from app.gui.widgets.pinout_diagram import PinoutDiagram
from app.gui.wizards.connect_wizard import ConnectionRequest, ConnectWizard
from app.i18n import tr, tr_or
from app.services.audit import AuditCategory
from app.services.connection import ConnectionManager, ConnectionSetup
from app.services.connection_profiles import ConnectionProfiles, ConnectorCatalog, ProfileData
from app.services.capture_bundle import build_capture_bundle
from app.services.connection_safety import ConnectionSafety
from app.services.connector_tests import PRESENCE_TEST_DURATION_S, PathSegment, VoltageMonitor

__all__ = ["MAX_TABLE_ROWS", "ConnectionPage"]

WARNING_SEPARATOR = " · "
SETUP_PANEL_MIN_WIDTH = 560
LOG_REFRESH_MS = 2000
LOG_LIMIT = 200
_LOG_USER_ACTIONS = {
    "checklist_confirmed", "checklist_item", "checklist_ignition_state", "warning_acknowledged", "profile_saved",
    "profile_deleted", "profile_loaded", "cable_created", "cable_changed", "cable_deleted", "connector_selected",
    "cable_selected", "termination_changed", "presence_test_started", "can_high_low_verification", "wizard_started",
    "wizard_finished", "wizard_cancelled", "simulation_changed", "recording_started", "recording_stopped",
}
SIM_VEHICLE_BITRATES = (250_000, 500_000)
UNSTABLE_NOISE_V = 1.5


class SimulatedTruckPanel(QGroupBox):
    """Controls of the simulated truck behind the simulator interface (never a real bus)."""

    def __init__(self, on_change: Callable[[SimulatedConnectionState], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._on_change = on_change
        self.bitrate_combo = QComboBox()
        for bitrate in SIM_VEHICLE_BITRATES:
            self.bitrate_combo.addItem(bitrate_text(bitrate), bitrate)
        self.ignition_check = QCheckBox()
        self.ignition_check.setChecked(True)
        self.wiring_combo = QComboBox()
        for wiring in Wiring:
            self.wiring_combo.addItem("", wiring.value)
        self.voltage_spin = QDoubleSpinBox()
        self.voltage_spin.setRange(10.0, 36.0)
        self.voltage_spin.setSingleStep(0.5)
        self.voltage_spin.setDecimals(1)
        self.voltage_spin.setValue(25.4)
        self.unstable_check = QCheckBox()
        self.fault_combo = QComboBox()
        for fault in BusFault:
            self.fault_combo.addItem("", fault.value)
        self.can2_check = QCheckBox()
        self.electrical_check = QCheckBox()
        self.note = QLabel()
        self.note.setWordWrap(True)
        self._labels: dict[str, QLabel] = {key: QLabel() for key in ("bitrate", "wiring", "voltage", "fault")}
        form = QFormLayout(self)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.addRow(self._labels["bitrate"], self.bitrate_combo)
        form.addRow(self.ignition_check)
        form.addRow(self._labels["wiring"], self.wiring_combo)
        form.addRow(self._labels["voltage"], self.voltage_spin)
        form.addRow(self.unstable_check)
        form.addRow(self._labels["fault"], self.fault_combo)
        form.addRow("", self.can2_check)
        form.addRow(self.electrical_check)
        form.addRow(self.note)
        for signal in (self.bitrate_combo.currentIndexChanged, self.wiring_combo.currentIndexChanged,
                       self.fault_combo.currentIndexChanged, self.voltage_spin.valueChanged):
            signal.connect(self._changed)
        for check in (self.ignition_check, self.unstable_check, self.can2_check, self.electrical_check):
            check.toggled.connect(self._changed)
        self.retranslate_ui()

    def state(self) -> SimulatedConnectionState:
        return SimulatedConnectionState(
            vehicle_bitrate=self.bitrate_combo.currentData(),
            ignition_on=self.ignition_check.isChecked(),
            wiring=Wiring(self.wiring_combo.currentData()),
            battery_voltage=self.voltage_spin.value(),
            voltage_noise_v=UNSTABLE_NOISE_V if self.unstable_check.isChecked() else 0.05,
            bus_fault=BusFault(self.fault_combo.currentData()),
            can2_present=self.can2_check.isChecked(),
            electrical_fault=self.electrical_check.isChecked(),
        )

    def _changed(self) -> None:
        self._on_change(self.state())

    def retranslate_ui(self) -> None:
        self.setTitle(tr("sim.title"))
        for key, label in self._labels.items():
            label.setText(tr(f"sim.{key}"))
        self.ignition_check.setText(tr("sim.ignition"))
        for index, wiring in enumerate(Wiring):
            self.wiring_combo.setItemText(index, tr(f"sim.wiring.{wiring.value}"))
        self.unstable_check.setText(tr("sim.unstable"))
        for index, fault in enumerate(BusFault):
            self.fault_combo.setItemText(index, tr(f"sim.fault.{fault.value}"))
        self.can2_check.setText(tr("sim.can2"))
        self.electrical_check.setText(tr("sim.electrical_fault"))
        self.note.setText(tr("sim.note"))


class ConnectionPage(QWidget):
    def __init__(
        self,
        manager: ConnectionManager,
        catalog: ConnectorCatalog,
        profiles: ConnectionProfiles,
        on_connection_changed: Callable[[], None] | None = None,
        voltage_thresholds: Callable[[], VoltageThresholds] = VoltageThresholds,
        presence_duration_s: float = PRESENCE_TEST_DURATION_S,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.manager = manager
        self.audit = manager.audit
        self.catalog = catalog
        self.profiles = profiles
        self._on_connection_changed = on_connection_changed or (lambda: None)
        self._voltage_thresholds = voltage_thresholds
        self.safety = ConnectionSafety(self.audit, manager.guard)
        self.voltage_monitor: VoltageMonitor | None = None
        self.danger_dialog: QMessageBox | None = None
        self.broken_segment: PathSegment | None = None
        #: Asks a yes/no question; tests replace it. Returns True for "yes".
        self.confirm: Callable[[str, str], bool] = self._ask
        #: Stage 07: called before the first connection to a real adapter (one-time safety notice); False cancels.
        self.before_real_connection: Callable[[], bool] = lambda: True
        #: Runs a modal dialog; tests replace it. Returns True if accepted.
        self.run_dialog: Callable[[QDialog], bool] = lambda dialog: dialog.exec() == QDialog.DialogCode.Accepted
        self._loading = False
        self._initializing = True
        self._loaded_profile_id: int | None = None
        self._loaded_device: str | None = None  # from a loaded profile; None = first device found
        manager.simulation = manager.simulation or SimulatedConnectionState()

        self.bridge = BusBridge(parent=self)
        self.bridge.frames_received.connect(self._on_frames)
        self.bridge.statistics_updated.connect(self._on_statistics)

        # --- header: data path + plain-language sentences ---
        self.diagram = DataPathDiagram()
        self.sentences = QLabel()
        self.sentences.setWordWrap(True)
        self.sentences.setObjectName("plainLanguage")

        # --- actions ---
        self.wizard_button = QPushButton()
        self.wizard_button.setProperty("primary", True)
        self.wizard_button.clicked.connect(self.open_wizard)
        self.connect_button = QPushButton()
        self.connect_button.clicked.connect(self.toggle_connection)
        self.quick_button = QPushButton()
        self.quick_button.clicked.connect(self.quick_connect)
        self.record_button = QPushButton()
        self.record_button.clicked.connect(self.toggle_recording)
        self.capture_button = QPushButton()
        self.capture_button.clicked.connect(lambda: self.save_capture_bundle())
        #: Asks where to save the capture zip; tests replace it.
        self.ask_capture_path: Callable[[], Path | None] = self._ask_capture_path
        self.listen_only_note = QLabel()
        self.listen_only_note.setWordWrap(True)
        self.profile_label = QLabel()
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(180)
        self.load_profile_button = QPushButton()
        self.load_profile_button.clicked.connect(lambda: self.load_profile(self.profile_combo.currentData()))
        self.save_profile_button = QPushButton()
        self.save_profile_button.clicked.connect(self.ask_save_profile)
        self.delete_profile_button = QPushButton()
        self.delete_profile_button.clicked.connect(lambda: self.delete_profile(self.profile_combo.currentData()))
        actions = QHBoxLayout()
        for widget in (self.wizard_button, self.connect_button, self.quick_button, self.record_button,
                       self.capture_button):
            actions.addWidget(widget)
        actions.addStretch(1)
        for widget in (self.profile_label, self.profile_combo, self.load_profile_button, self.save_profile_button,
                       self.delete_profile_button):
            actions.addWidget(widget)

        # --- connector ---
        self.connector_box = QGroupBox()
        self.connector_combo = QComboBox()
        self.connector_info = QLabel()
        self.connector_info.setWordWrap(True)
        self.pinout = PinoutDiagram()
        connector_layout = QVBoxLayout(self.connector_box)
        connector_layout.addWidget(self.connector_combo)
        connector_layout.addWidget(self.connector_info)
        connector_layout.addWidget(self.pinout, 1)

        # --- cable ---
        self.cable_box = QGroupBox()
        self.cable_combo = QComboBox()
        self.new_cable_button = QPushButton()
        self.new_cable_button.clicked.connect(self.new_cable)
        self.copy_cable_button = QPushButton()
        self.copy_cable_button.clicked.connect(self.copy_cable)
        self.edit_cable_button = QPushButton()
        self.edit_cable_button.clicked.connect(self.edit_cable)
        self.delete_cable_button = QPushButton()
        self.delete_cable_button.clicked.connect(self.delete_cable)
        self.mapping = CableMappingTable()
        cable_buttons = QGridLayout()  # 2 x 2: fits the narrow setup panel with the larger UI-trial controls
        for index, button in enumerate((self.new_cable_button, self.copy_cable_button, self.edit_cable_button,
                                        self.delete_cable_button)):
            cable_buttons.addWidget(button, *divmod(index, 2))
        cable_layout = QVBoxLayout(self.cable_box)
        cable_layout.addWidget(self.cable_combo)
        cable_layout.addLayout(cable_buttons)
        cable_layout.addWidget(self.mapping, 1)

        # --- interface / channel / bitrate ---
        self.interface_box = QGroupBox()
        self.interface_label, self.channel_label, self.bitrate_label = QLabel(), QLabel(), QLabel()
        self.interface_combo = QComboBox()
        for interface_type in manager.registry.available():
            self.interface_combo.addItem(interface_type.display_name, interface_type.key)
        self.channel_combo = QComboBox()
        self.bitrate_combo = QComboBox()
        for bitrate in SUPPORTED_BITRATES:
            self.bitrate_combo.addItem(bitrate_text(bitrate), bitrate)
        self.bitrate_combo.setCurrentIndex(self.bitrate_combo.findData(DEFAULT_BITRATE))
        self.termination_check = QCheckBox()
        self.termination_note = QLabel()
        self.termination_note.setWordWrap(True)
        interface_form = QFormLayout(self.interface_box)
        interface_form.addRow(self.interface_label, self.interface_combo)
        interface_form.addRow(self.channel_label, self.channel_combo)
        interface_form.addRow(self.bitrate_label, self.bitrate_combo)
        interface_form.addRow(self.termination_check)
        interface_form.addRow(self.termination_note)

        self.sim_panel = SimulatedTruckPanel(self._on_simulation_changed)

        setup_content = QWidget()
        setup_layout = QVBoxLayout(setup_content)
        setup_layout.addWidget(self.connector_box)
        setup_layout.addWidget(self.cable_box)
        setup_layout.addWidget(self.interface_box)
        setup_layout.addWidget(self.sim_panel)
        setup_layout.addStretch(1)
        self.setup_scroll = QScrollArea()
        self.setup_scroll.setWidgetResizable(True)
        self.setup_scroll.setWidget(setup_content)
        # Long connector / cable names must not widen the panel: combos elide, the panel keeps a usable width.
        for combo in setup_content.findChildren(QComboBox):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(12)
        self.setup_scroll.setMinimumWidth(SETUP_PANEL_MIN_WIDTH)

        # --- right: bus & ECUs ---
        self.status_box = QGroupBox()
        status = QGridLayout(self.status_box)
        self._status_names: dict[str, QLabel] = {}
        self.status_values: dict[str, QLabel] = {}
        for column, key in enumerate(("bus_state", "fps", "load", "total", "errors", "counters", "unique_ids")):
            name, value = QLabel(), QLabel(tr("value.none"))
            name.setObjectName("statusName")
            value.setObjectName("statusValue")
            self._status_names[key], self.status_values[key] = name, value
            status.addWidget(name, 0, column)
            status.addWidget(value, 1, column)
        self.warnings_label = QLabel()
        self.warnings_label.setObjectName("busWarnings")
        self.warnings_label.setWordWrap(True)
        status.addWidget(self.warnings_label, 2, 0, 1, 7)
        self.safety_banner = QLabel()
        self.safety_banner.setObjectName("safetyBanner")
        self.safety_banner.setWordWrap(True)
        self.safety_banner.setTextFormat(Qt.TextFormat.RichText)
        self.active_faults_label = QLabel()
        self.active_faults_label.setObjectName("activeFaults")
        self.network_panel = NetworkPanel(lambda: self.manager.discovery)
        bus_tab = QWidget()
        bus_layout = QVBoxLayout(bus_tab)
        bus_layout.addWidget(self.status_box)
        bus_layout.addWidget(self.safety_banner)
        bus_layout.addWidget(self.active_faults_label)
        bus_layout.addWidget(self.network_panel, 1)

        # --- right: raw frames ---
        self.frames_box = GlassCard()
        self.pause_check = QCheckBox()
        self.filter_edit = QLineEdit()
        self.filter_edit.textChanged.connect(lambda text: self.model.set_filter(text))
        self.clear_button = QPushButton()
        self.recording_label = QLabel()
        self.recording_label.setWordWrap(True)
        self._recording_message: tuple[str, dict[str, object]] | None = None
        toolbar = QHBoxLayout()
        toolbar.addWidget(self.pause_check)
        toolbar.addWidget(self.filter_edit, 1)
        toolbar.addWidget(self.clear_button)
        self.model = FrameTableModel()
        self.clear_button.clicked.connect(self.model.clear)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        # Fixed widths: resizing to contents on every refresh is too slow on a busy bus.
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate((110, 120, 110, 60)):
            header.resizeSection(column, width)
        header.setStretchLastSection(True)
        self.table.verticalHeader().setDefaultSectionSize(26)
        frames_layout = QVBoxLayout(self.frames_box)
        frames_layout.addLayout(toolbar)
        frames_layout.addWidget(self.recording_label)
        frames_layout.addWidget(self.table, 1)

        # --- right: connector test and connection log ---
        self.test_page = ConnectorTestPage(manager, lambda: self.voltage_monitor, presence_duration_s)
        self.log_list = QListWidget()
        self.log_list.setWordWrap(True)

        # Segmented control (UI trial): one full-height view at a time.
        self.right_tabs = QTabWidget()
        self.right_tabs.setObjectName("segmentedHost")
        self.right_tabs.tabBar().setObjectName("segmented")
        self.right_tabs.tabBar().setDrawBase(False)
        self.right_tabs.addTab(bus_tab, "")
        self.right_tabs.addTab(self.frames_box, "")
        self.right_tabs.addTab(self.test_page, "")
        self.right_tabs.addTab(self.log_list, "")

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.setup_scroll)
        self.splitter.addWidget(self.right_tabs)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)

        layout = QVBoxLayout(self)
        layout.addWidget(self.diagram)
        layout.addWidget(self.sentences)
        layout.addLayout(actions)
        layout.addWidget(self.listen_only_note)
        layout.addWidget(self.splitter, 1)

        self._log_timer = QTimer(self)
        self._log_timer.setInterval(LOG_REFRESH_MS)
        self._log_timer.timeout.connect(self.refresh_log)
        self._log_timer.start()

        self._fill_connectors()
        self.connector_combo.currentIndexChanged.connect(self._on_connector_changed)
        self.cable_combo.currentIndexChanged.connect(self._on_cable_changed)
        self.interface_combo.currentIndexChanged.connect(self._on_interface_changed)
        self.channel_combo.currentIndexChanged.connect(self._on_channel_changed)
        self.bitrate_combo.currentIndexChanged.connect(self._on_bitrate_changed)
        self.termination_check.toggled.connect(self._on_termination_toggled)
        self._on_interface_changed(audit=False)
        self._on_connector_changed(audit=False)
        self.refresh_profiles()
        self.retranslate_ui()
        self._initializing = False

    # --- selection ---

    @property
    def connector(self) -> DiagnosticConnector | None:
        connector_id = self.connector_combo.currentData()
        return self.catalog.connector(connector_id) if connector_id else None

    @property
    def cable(self) -> AdapterCable | None:
        cable_id = self.cable_combo.currentData()
        return self.catalog.cable(cable_id) if cable_id else None

    def capabilities(self) -> InterfaceCapabilities | None:
        key = self.interface_combo.currentData()
        return self.manager.registry.get(key).factory().capabilities if key else None

    def cable_report(self) -> CableReport | None:
        connector, cable = self.connector, self.cable
        if connector is None or cable is None:
            return None
        capabilities = self.capabilities()
        return validate_cable(cable, connector, self.channel_combo.currentData() or DEFAULT_CHANNEL,
                              interface_accepts_24v=bool(capabilities and capabilities.accepts_24v_supply))

    def _fill_connectors(self) -> None:
        self._loading = True
        current = self.connector_combo.currentData()
        self.connector_combo.clear()
        for connector in self.catalog.connectors():
            label = connector_name(connector)
            if not connector.is_supported:
                label = tr("wizard.connector.not_supported", name=label)
            self.connector_combo.addItem(label, connector.connector_id)
        if current is not None:
            self.connector_combo.setCurrentIndex(max(0, self.connector_combo.findData(current)))
        self._loading = False

    def _fill_cables(self, select: str | None = None) -> None:
        self._loading = True
        current = select or self.cable_combo.currentData()
        self.cable_combo.clear()
        connector = self.connector
        if connector is not None:
            for cable in self.catalog.cables(connector.connector_id):
                self.cable_combo.addItem(preset_label(cable), cable.cable_id)
        if current is not None and self.cable_combo.findData(current) >= 0:
            self.cable_combo.setCurrentIndex(self.cable_combo.findData(current))
        self._loading = False

    def _on_connector_changed(self, *_: object, audit: bool = True) -> None:
        connector = self.connector
        self.pinout.set_connector(connector)
        if connector is None:
            self.connector_info.clear()
        elif connector.is_supported:
            self.connector_info.setText(connector_summary(connector))
        else:
            self.connector_info.setText(f"<span style='color:{SEVERITY_COLORS[Severity.WARNING]}'>"
                                        f"{tr('wizard.connector.not_supported_help')}</span>")
        self.diagram.set_connector_label(connector_name(connector) if connector else "")
        if connector is not None and connector.typical_bitrate and not self.manager.is_connected:
            self.bitrate_combo.setCurrentIndex(self.bitrate_combo.findData(connector.typical_bitrate))
        if audit and not self._loading and not self._initializing and connector is not None:
            self.audit.record(AuditCategory.USER_ACTION, "connector_selected", {"connector_id": connector.connector_id})
        self._fill_cables()
        self._on_cable_changed(audit=False)

    def _on_cable_changed(self, *_: object, audit: bool = True) -> None:
        report = self.cable_report()
        cable = self.cable
        self.mapping.show_cable(cable, self.connector, report)
        self.pinout.set_used_pins({m.vehicle_pin: report.severity_for_pin(m.vehicle_pin) if report else None
                                   for m in (cable.mapping if cable else ())})
        user = bool(cable and cable.user_defined)
        self.edit_cable_button.setEnabled(user)
        self.delete_cable_button.setEnabled(user)
        self.copy_cable_button.setEnabled(cable is not None)
        if audit and not self._loading and not self._initializing and cable is not None:
            self.audit.record(AuditCategory.USER_ACTION, "cable_selected", {"cable_id": cable.cable_id})
        self._update_controls()

    def _on_interface_changed(self, *_: object, audit: bool = True) -> None:
        capabilities = self.capabilities()
        current = self.channel_combo.currentData()
        self._loading = True
        self.channel_combo.clear()
        for channel in capabilities.channels if capabilities else (DEFAULT_CHANNEL,):
            self.channel_combo.addItem(tr_or(f"channel.{channel}", channel), channel)
        self.channel_combo.setCurrentIndex(max(0, self.channel_combo.findData(current or DEFAULT_CHANNEL)))
        self._loading = False
        self.termination_check.setEnabled(bool(capabilities and capabilities.supports_termination))
        key = self.interface_combo.currentData()
        self.sim_panel.setVisible(bool(key) and self.manager.registry.get(key).is_simulation)
        if audit and not self._loading and not self._initializing:
            self.audit.record(AuditCategory.USER_ACTION, "interface_selected", {"interface": key})

    def _on_channel_changed(self, *_: object) -> None:
        if not self._loading and not self._initializing:
            channel = self.channel_combo.currentData()
            self.audit.record(AuditCategory.CONNECTION, "channel_selected", {"channel": channel})
        self._on_cable_changed(audit=False)

    def _on_bitrate_changed(self, *_: object) -> None:
        if not self._loading and not self._initializing:
            self.audit.record(AuditCategory.CONNECTION, "bitrate_selected", {"bitrate": self.bitrate_combo.currentData()})

    def _on_termination_toggled(self, checked: bool) -> None:
        if self._initializing:
            return
        if checked and not self.confirm(tr("termination.title"), tr("termination.confirm")):
            self.termination_check.blockSignals(True)
            self.termination_check.setChecked(False)
            self.termination_check.blockSignals(False)
            return
        self.audit.record(AuditCategory.USER_ACTION, "termination_changed", {"enabled": checked})

    def _on_simulation_changed(self, state: SimulatedConnectionState) -> None:
        self.manager.simulation = state
        if isinstance(self.manager.interface, SimulatedInterface):
            self.manager.interface.set_connection_state(state)  # voltage and faults apply at once
        if self._initializing:
            return
        self.audit.record(
            AuditCategory.USER_ACTION,
            "simulation_changed",
            {"vehicle_bitrate": state.vehicle_bitrate, "ignition_on": state.ignition_on, "wiring": state.wiring.value,
             "battery_voltage": state.battery_voltage, "unstable": state.voltage_noise_v >= UNSTABLE_NOISE_V,
             "bus_fault": state.bus_fault.value, "can2_present": state.can2_present,
             "electrical_fault": state.electrical_fault},
        )

    def current_request(self) -> ConnectionRequest | None:
        connector, cable = self.connector, self.cable
        if connector is None or cable is None:
            return None
        return ConnectionRequest(
            self.interface_combo.currentData(),
            self.bitrate_combo.currentData(),
            self.channel_combo.currentData() or DEFAULT_CHANNEL,
            ConnectionSetup(connector, cable, termination=self.termination_check.isChecked(),
                            profile_id=self._selected_profile_id()),
            self._loaded_device,
        )

    def _selected_profile_id(self) -> int | None:
        return self._loaded_profile_id

    # --- connecting ---

    def check_request(self, request: ConnectionRequest | None) -> ConnectionRequest | None:
        """Refuse unsafe set-ups; ask for the OEM-verification acknowledgement when needed."""
        if request is None or not request.setup.connector.is_supported:
            QMessageBox.warning(self, tr("dialog.error"), tr("connection.connector_not_supported"))
            return None
        report = validate_cable(request.setup.cable, request.setup.connector, request.channel,
                                interface_accepts_24v=bool(self.capabilities() and self.capabilities().accepts_24v_supply))
        if not report.valid:
            QMessageBox.warning(self, tr("dialog.error"), tr("connection.cable_not_valid", channel=request.channel))
            return None
        if report.requires_acknowledgement:
            if not self.confirm(tr("connection.ack_title"), tr("connection.ack_text")):
                return None
            self.safety.acknowledge("oem_pin_used", {"cable_id": request.setup.cable.cable_id,
                                                     "channel": request.channel})
            request = replace(request, setup=request.setup.with_oem_pin_acknowledgement())
        return request

    def toggle_connection(self) -> None:
        if self.manager.is_connected:
            self.disconnect_bus()
        else:
            self.connect_with_checklist()

    def connect_with_checklist(self, request: ConnectionRequest | None = None) -> bool:
        request = request or self.current_request()
        request = self.check_request(request)
        if request is None:
            return False
        assert request is not None
        dialog = ChecklistDialog(self.audit, tr("checklist.summary", connector=connector_name(request.setup.connector),
                                                cable=preset_label(request.setup.cable), channel=request.channel,
                                                bitrate=bitrate_text(request.bitrate)), self)
        if not self.run_dialog(dialog):
            self.audit.record(AuditCategory.USER_ACTION, "checklist_cancelled", {})
            return False
        dialog.checklist.confirm({"source": "quick_connect", "profile_id": request.setup.profile_id})
        ok = self.connect_bus(request)
        if ok and request.setup.profile_id is not None:
            self.profiles.mark_used(request.setup.profile_id)
        return ok

    def quick_connect(self) -> bool:
        profile = self.profiles.last_used()
        if profile is None or profile.id is None:
            QMessageBox.information(self, tr("connection.quick_title"), tr("connection.no_last_profile"))
            return False
        self.load_profile(profile.id)
        return self.connect_with_checklist()

    def connect_bus(self, request: ConnectionRequest | None = None) -> bool:
        """Open the connection (no checklist here: callers show it). Always listen-only."""
        request = request or self.current_request()
        key = request.interface_key if request is not None else self.interface_combo.currentData()
        if key is not None and not self.manager.registry.get(key).is_simulation and not self.before_real_connection():
            return False
        try:
            if request is None:
                self.manager.connect(self.interface_combo.currentData(), self.bitrate_combo.currentData(),
                                     self.channel_combo.currentData() or DEFAULT_CHANNEL)
            else:
                self.manager.connect(request.interface_key, request.bitrate, request.channel, setup=request.setup,
                                     device=request.device)
        except InterfaceError as exc:
            QMessageBox.warning(self, tr("dialog.error"), tr("connection.connect_failed", error=str(exc)))
            return False
        assert self.manager.listener is not None and self.manager.interface is not None
        self.safety.reset()
        self.broken_segment = None
        interface = self.manager.interface
        if interface.capabilities.can_measure_voltage:
            self.voltage_monitor = VoltageMonitor(interface, self._voltage_thresholds())
            self.voltage_monitor.start()
        self.model.clear()
        self.network_panel.clear()
        self.bridge.attach(self.manager.listener)
        self._update_controls()
        self._on_connection_changed()
        return True

    def disconnect_bus(self) -> None:
        self.test_page.cancel_tests()
        self.bridge.detach()
        if self.voltage_monitor is not None:
            self.voltage_monitor.stop()
            self.voltage_monitor = None
        self.manager.disconnect()
        self.safety.reset()
        self._update_controls()
        self._on_connection_changed()

    def create_wizard(self, **options: object) -> ConnectWizard:
        return ConnectWizard(
            self.manager, self.catalog, self.profiles, self._wizard_connect, self.disconnect_bus,
            connector_id=self.connector_combo.currentData(), cable_id=self.cable_combo.currentData(),
            interface_key=self.interface_combo.currentData(), parent=self, **options,
        )

    def _wizard_connect(self, request: ConnectionRequest) -> bool:
        self.apply_request(request)
        return self.connect_bus(request)

    def open_wizard(self) -> None:
        if self.manager.is_connected:
            self.disconnect_bus()
        wizard = self.create_wizard()
        if self.run_dialog(wizard) and wizard.check_result is not None:
            self.broken_segment = wizard.check_result.broken_segment
        self.refresh_profiles()
        self._update_controls()

    def apply_request(self, request: ConnectionRequest) -> None:
        self._loading = True
        self.connector_combo.setCurrentIndex(self.connector_combo.findData(request.setup.connector.connector_id))
        self._loading = False
        self._on_connector_changed(audit=False)
        self._fill_cables(select=request.setup.cable.cable_id)
        self._on_cable_changed(audit=False)
        self.interface_combo.setCurrentIndex(max(0, self.interface_combo.findData(request.interface_key)))
        self._loading = True
        self.channel_combo.setCurrentIndex(max(0, self.channel_combo.findData(request.channel)))
        self.bitrate_combo.setCurrentIndex(self.bitrate_combo.findData(request.bitrate))
        self._loading = False

    # --- profiles ---

    def refresh_profiles(self) -> None:
        current = self.profile_combo.currentData()
        self.profile_combo.clear()
        for profile in self.profiles.list():
            self.profile_combo.addItem(profile.name, profile.id)
        if current is not None:
            self.profile_combo.setCurrentIndex(max(0, self.profile_combo.findData(current)))
        has = self.profile_combo.count() > 0
        self.load_profile_button.setEnabled(has and not self.manager.is_connected)
        self.delete_profile_button.setEnabled(has)

    def load_profile(self, profile_id: int | None) -> ProfileData | None:
        if profile_id is None:
            return None
        profile = self.profiles.get(profile_id)
        self.connector_combo.setCurrentIndex(max(0, self.connector_combo.findData(profile.connector_id)))
        self._fill_cables(select=profile.cable_id)
        self._on_cable_changed(audit=False)
        self.interface_combo.setCurrentIndex(max(0, self.interface_combo.findData(profile.interface_type)))
        self.channel_combo.setCurrentIndex(max(0, self.channel_combo.findData(profile.channel)))
        self.bitrate_combo.setCurrentIndex(self.bitrate_combo.findData(profile.bitrate))
        self.termination_check.blockSignals(True)
        self.termination_check.setChecked(profile.termination)
        self.termination_check.blockSignals(False)
        self._loaded_profile_id = profile.id
        self._loaded_device = profile.device
        self.profile_combo.setCurrentIndex(max(0, self.profile_combo.findData(profile.id)))
        self.audit.record(AuditCategory.USER_ACTION, "profile_loaded", {"profile_id": profile.id, "name": profile.name})
        return profile

    def save_profile(self, name: str, notes: str = "") -> ProfileData | None:
        request = self.current_request()
        if request is None:
            return None
        profile = self.profiles.save(ProfileData(
            id=None, name=name, connector_id=request.setup.connector.connector_id,
            cable_id=request.setup.cable.cable_id, interface_type=request.interface_key, channel=request.channel,
            bitrate=request.bitrate, termination=request.setup.termination, notes=notes,
        ))
        self._loaded_profile_id = profile.id
        self.refresh_profiles()
        self.profile_combo.setCurrentIndex(self.profile_combo.findData(profile.id))
        return profile

    def ask_save_profile(self) -> None:
        name, ok = QInputDialog.getText(self, tr("profile.save_title"), tr("profile.save_prompt"))
        if ok and name.strip():
            self.save_profile(name.strip())

    def delete_profile(self, profile_id: int | None) -> bool:
        if profile_id is None:
            return False
        name = self.profiles.get(profile_id).name
        if not self.confirm(tr("profile.delete_title"), tr("profile.delete_confirm", name=name)):
            return False
        self.profiles.delete(profile_id)
        if self._selected_profile_id() == profile_id:
            self._loaded_profile_id = None
        self.refresh_profiles()
        return True

    # --- cables ---

    def _edit_cable_dialog(self, cable: AdapterCable | None, cable_id: str) -> AdapterCable | None:
        connector = self.connector
        if connector is None or not connector.is_supported:
            QMessageBox.warning(self, tr("dialog.error"), tr("connection.connector_not_supported"))
            return None
        capabilities = self.capabilities()
        dialog = CableEditorDialog(connector, cable, cable_id=cable_id, parent=self,
                                   interface_accepts_24v=bool(capabilities and capabilities.accepts_24v_supply))
        if not self.run_dialog(dialog) or dialog.result_cable is None:
            return None
        saved = self.catalog.save_user_cable(dialog.result_cable)
        self._fill_cables(select=saved.cable_id)
        self._on_cable_changed()
        return saved

    def new_cable(self) -> AdapterCable | None:
        return self._edit_cable_dialog(None, self.catalog.new_cable_id(tr("cable_editor.unnamed")))

    def edit_cable(self) -> AdapterCable | None:
        cable = self.cable
        if cable is None or not cable.user_defined:
            return None
        return self._edit_cable_dialog(cable, cable.cable_id)

    def copy_cable(self) -> AdapterCable | None:
        cable = self.cable
        if cable is None:
            return None
        copy = self.catalog.copy_cable(cable.cable_id, tr("cable.copy_name", name=preset_label(cable)))
        self._fill_cables(select=copy.cable_id)
        self._on_cable_changed()
        return copy

    def delete_cable(self) -> bool:
        cable = self.cable
        if cable is None or not cable.user_defined:
            return False
        if not self.confirm(tr("cable.delete_title"), tr("cable.delete_confirm", name=cable.name)):
            return False
        self.catalog.delete_user_cable(cable.cable_id)
        self._fill_cables()
        self._on_cable_changed(audit=False)
        return True

    # --- capture for developer (stage 07) ---

    def _ask_capture_path(self) -> Path | None:
        default = str(self.manager.data_dir / "capture.zip")
        name, _ = QFileDialog.getSaveFileName(self, tr("capture.title"), default, "ZIP (*.zip)")
        return Path(name) if name else None

    def save_capture_bundle(self, keep_vin: bool = False) -> Path | None:
        path = self.ask_capture_path()
        if path is None:
            return None
        build_capture_bundle(path, self.manager, self.manager.data_dir, self.audit, keep_vin=keep_vin)
        QMessageBox.information(self, tr("capture.title"), tr("capture.saved", path=str(path)))
        return path

    # --- recording ---

    def toggle_recording(self) -> None:
        if self.manager.is_recording:
            result = self.manager.stop_recording()
            self._recording_message = ("connection.recording_saved",
                                       {"frames": result.frame_count, "path": str(result.path)})
        elif self.manager.is_connected:
            path = self.manager.start_recording()
            self._recording_message = ("connection.recording_to", {"path": str(path)})
        self._show_recording_message()
        self._update_controls()

    def _show_recording_message(self) -> None:
        if self._recording_message is None:
            self.recording_label.clear()
        else:
            key, params = self._recording_message
            self.recording_label.setText(tr(key, **params))

    # --- updates from the bridge ---

    def _on_frames(self, frames: list[CanFrame]) -> None:
        if not self.pause_check.isChecked():
            self.model.add_frames(frames)
            self.table.scrollToBottom()

    def _on_statistics(self, stats: BusStatistics) -> None:
        values = self.status_values
        values["bus_state"].setText(tr(f"bus_state.{stats.bus_state.value}"))
        values["fps"].setText(f"{stats.frames_per_second:.0f}")
        values["load"].setText(f"{stats.bus_load_percent:.1f} %")
        values["total"].setText(str(stats.total_frames))
        values["errors"].setText(str(stats.error_frames))
        counters = stats.error_counters
        values["counters"].setText(tr("connection.statistics.tx_rx", tx=counters.tx, rx=counters.rx) if counters else "—")
        values["unique_ids"].setText(str(stats.unique_ids))
        self.show_warnings(stats.warnings)
        self.evaluate_safety(stats)
        discovery = self.manager.discovery
        ecus = discovery.snapshot() if discovery else []
        self.active_faults_label.setText(tr("connection.active_faults", count=sum(len(e.dm1.dtcs) for e in ecus if e.dm1),
                                            ecus=len(ecus)))

    def evaluate_safety(self, stats: BusStatistics | None = None) -> None:
        interface = self.manager.interface
        monitor = self.voltage_monitor
        warnings = self.safety.evaluate(
            cable_report=self.manager.cable_report,
            bus_state=stats.bus_state if stats else None,
            electrical_fault=bool(interface and interface.capabilities.reports_electrical_fault
                                  and interface.electrical_fault()),
            voltage_codes=monitor.assessment().codes if monitor else (),
            hardware_listen_only=None if interface is None or interface.is_simulation
            else interface.capabilities.supports_listen_only,
        )
        self.show_safety(warnings)
        if self.safety.new_dangers:
            self.show_danger_dialog([warning_text(w) for w in self.safety.new_dangers])
        if any(w.code in ("bus_off", "bus_error_passive", "electrical_fault") for w in warnings):
            self.broken_segment = PathSegment.INTERFACE if any(w.code == "electrical_fault" for w in warnings) \
                else PathSegment.BUS
        self._update_diagram()

    def show_safety(self, warnings: list) -> None:
        if not warnings:
            self.safety_banner.clear()
            self.safety_banner.setStyleSheet("")
            return
        top = warnings[0].severity
        lines = [warning_text(w) for w in warnings if w.severity >= Severity.WARNING]
        separator = "<br>"
        self.safety_banner.setText(separator.join(lines))
        self.safety_banner.setStyleSheet(
            f"background:{SEVERITY_COLORS[top]};color:white;padding:6px 12px;border-radius:10px;font-weight:600;")

    def show_danger_dialog(self, texts: list[str]) -> None:
        if self.danger_dialog is not None:
            self.danger_dialog.close()
        dialog = QMessageBox(QMessageBox.Icon.Warning, tr("safety.dialog_title"), "\n\n".join(texts),
                             QMessageBox.StandardButton.Ok, self)
        dialog.setModal(False)
        dialog.show()
        self.danger_dialog = dialog

    def show_warnings(self, warnings: frozenset[BusWarning]) -> None:
        if warnings:
            self.warnings_label.setText(WARNING_SEPARATOR.join(tr(f"warning.{w.value}") for w in sorted(warnings)))
        else:
            self.warnings_label.setText(tr("warning.none") if self.manager.is_connected else "")
        alert = bool(warnings)
        if self.warnings_label.property("alert") != alert:
            self.warnings_label.setProperty("alert", alert)  # colours come from the theme stylesheet
            self.warnings_label.style().unpolish(self.warnings_label)
            self.warnings_label.style().polish(self.warnings_label)

    def _update_diagram(self) -> None:
        self.diagram.set_state(self.manager.is_connected, self.broken_segment)

    # --- connection log ---

    def refresh_log(self) -> None:
        entries = [e for e in self.audit.recent(LOG_LIMIT)
                   if e.category in (AuditCategory.CONNECTION, AuditCategory.SAFETY)
                   or (e.category is AuditCategory.USER_ACTION and e.action in _LOG_USER_ACTIONS)]
        lines = []
        for entry in entries:
            local = entry.ts.replace(tzinfo=UTC).astimezone()
            details = ", ".join(f"{k}={v}" for k, v in entry.details.items() if not isinstance(v, (dict, list)))
            action = tr_or(f"log.{entry.action}", entry.action)
            lines.append(f"{local:%H:%M:%S}  {action}" + (f"  ({details})" if details else ""))
        if [self.log_list.item(i).text() for i in range(self.log_list.count())] != lines:
            self.log_list.clear()
            self.log_list.addItems(lines)

    # --- texts and enabled state ---

    def _ask(self, title: str, text: str) -> bool:
        answer = QMessageBox.question(self, title, text)
        return answer == QMessageBox.StandardButton.Yes

    def _update_controls(self) -> None:
        connected = self.manager.is_connected
        for widget in (self.interface_combo, self.bitrate_combo, self.channel_combo, self.connector_combo,
                       self.cable_combo, self.termination_check, self.load_profile_button, self.quick_button):
            widget.setEnabled(not connected)
        if not connected:
            capabilities = self.capabilities()
            self.termination_check.setEnabled(bool(capabilities and capabilities.supports_termination))
        self.connect_button.setText(tr("connection.disconnect") if connected else tr("connection.connect_checklist"))
        self.record_button.setEnabled(connected)
        self.record_button.setText(
            tr("connection.stop_recording") if self.manager.is_recording else tr("connection.record")
        )
        if not connected:
            for value in self.status_values.values():
                value.setText(tr("value.none"))
            self.show_warnings(frozenset())
            self.show_safety([])
            self.active_faults_label.setText("")
        self._update_diagram()

    def retranslate_ui(self) -> None:
        separator = " "
        self.sentences.setText(separator.join(tr(f"connection.sentence.{n}") for n in range(1, 5)))
        self.wizard_button.setText(tr("connection.wizard"))
        self.capture_button.setText(tr("capture.button"))
        self.capture_button.setToolTip(tr("capture.tooltip"))
        self.quick_button.setText(tr("connection.quick_connect"))
        self.listen_only_note.setText(tr("connection.listen_only_note"))
        self.profile_label.setText(tr("profile.label"))
        self.load_profile_button.setText(tr("profile.load"))
        self.save_profile_button.setText(tr("profile.save"))
        self.delete_profile_button.setText(tr("profile.delete"))
        self.connector_box.setTitle(tr("connection.connector_box"))
        self.cable_box.setTitle(tr("connection.cable_box"))
        self.new_cable_button.setText(tr("cable.new"))
        self.copy_cable_button.setText(tr("cable.copy"))
        self.edit_cable_button.setText(tr("cable.edit"))
        self.delete_cable_button.setText(tr("cable.delete"))
        self.interface_box.setTitle(tr("connection.interface_box"))
        self.interface_label.setText(tr("connection.interface"))
        self.channel_label.setText(tr("connection.channel"))
        self.bitrate_label.setText(tr("connection.bitrate"))
        self.termination_check.setText(tr("termination.label"))
        self.termination_note.setText(tr("termination.note"))
        self.status_box.setTitle(tr("connection.status_box"))
        for key, label in self._status_names.items():
            label.setText(tr(f"connection.status.{key}"))
        self.pause_check.setText(tr("connection.pause"))
        self.filter_edit.setPlaceholderText(tr("connection.filter"))
        self.clear_button.setText(tr("connection.clear"))
        for index, key in enumerate(("connection.tab.bus", "connection.tab.frames", "connection.tab.test",
                                     "connection.tab.log")):
            self.right_tabs.setTabText(index, tr(key).replace("&", "&&"))
        # Retranslation and catalog refresh are presentation changes, not user selections.
        signals_were_blocked = self.connector_combo.blockSignals(True)
        try:
            self._fill_connectors()
            connector_id = self.connector_combo.currentData()
            self._on_connector_changed(audit=False)
            if connector_id is not None:
                self.connector_combo.setCurrentIndex(self.connector_combo.findData(connector_id))
        finally:
            self.connector_combo.blockSignals(signals_were_blocked)
        for index in range(self.channel_combo.count()):
            channel = self.channel_combo.itemData(index)
            self.channel_combo.setItemText(index, tr_or(f"channel.{channel}", channel))
        for index in range(self.bitrate_combo.count()):
            self.bitrate_combo.setItemText(index, bitrate_text(self.bitrate_combo.itemData(index)))
        self.pinout.retranslate_ui()
        self.mapping.retranslate_ui()
        self.sim_panel.retranslate_ui()
        self.test_page.retranslate_ui()
        self.network_panel.retranslate_ui()
        self._show_recording_message()
        self.model.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(FRAME_COLUMNS) - 1)
        self.diagram.update()
        self._update_controls()
