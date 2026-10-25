"""Connection tab (stage 01): choose interface and bitrate, connect, watch bus status and raw frames, record.

Deliberately thin — all logic lives in ``ConnectionManager``. Stage 02 adds the Network panel (ECUs and DTCs). Stage 03 replaces this layout with the
"Connection & Connector" page and the "Connect to Truck" wizard.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.communication.can_frame_listener import BusStatistics, BusWarning
from app.communication.frame import CanFrame
from app.communication.interface import DEFAULT_BITRATE, DEFAULT_CHANNEL, SUPPORTED_BITRATES, InterfaceError
from app.gui.bus_bridge import BusBridge
from app.gui.design.glass import GlassCard
from app.gui.tabs.network_panel import NetworkPanel
from app.i18n import tr
from app.services.connection import ConnectionManager

MAX_TABLE_ROWS = 500
WARNING_SEPARATOR = " · "
_COLUMNS = ("frames.time", "frames.id", "frames.type", "frames.dlc", "frames.data")


class FrameTableModel(QAbstractTableModel):
    """Last ``MAX_TABLE_ROWS`` frames, newest at the bottom, optionally filtered by ID text."""

    def __init__(self) -> None:
        super().__init__()
        self._frames: deque[CanFrame] = deque(maxlen=MAX_TABLE_ROWS)
        self._rows: list[CanFrame] = []
        self._filter = ""
        self._t0: float | None = None

    def add_frames(self, frames: list[CanFrame]) -> None:
        if self._t0 is None and frames:
            self._t0 = frames[0].timestamp
        self._frames.extend(frames)
        self._rebuild()

    def clear(self) -> None:
        self._frames.clear()
        self._t0 = None
        self._rebuild()

    def set_filter(self, text: str) -> None:
        self._filter = text.strip().upper().removeprefix("0X")
        self._rebuild()

    def _rebuild(self) -> None:
        self.beginResetModel()
        self._rows = [f for f in self._frames if not self._filter or self._filter in f.id_text]
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802 (Qt API)
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return len(_COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return tr(_COLUMNS[section])
        return None

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        frame = self._rows[index.row()]
        column = index.column()
        if column == 0:
            return f"{frame.timestamp - (self._t0 or frame.timestamp):.3f}"
        if frame.is_error_frame:
            return (None, "—", tr("frames.type.error"), "—", "—")[column]
        if column == 1:
            return frame.id_text
        if column == 2:
            return tr("frames.type.29bit") if frame.is_extended else tr("frames.type.11bit")
        if column == 3:
            return str(frame.dlc)
        return frame.data_text


class ConnectionTab(QWidget):
    def __init__(
        self,
        manager: ConnectionManager,
        on_connection_changed: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.manager = manager
        self._on_connection_changed = on_connection_changed or (lambda: None)
        self.bridge = BusBridge(parent=self)
        self.bridge.frames_received.connect(self._on_frames)
        self.bridge.statistics_updated.connect(self._on_statistics)

        # --- interface selection ---
        self.interface_label = QLabel()
        self.interface_combo = QComboBox()
        for interface_type in manager.registry.available():
            self.interface_combo.addItem(interface_type.display_name, interface_type.key)
        self.bitrate_label = QLabel()
        self.bitrate_combo = QComboBox()
        for bitrate in SUPPORTED_BITRATES:
            self.bitrate_combo.addItem(tr("unit.kbit_s", value=bitrate // 1000), bitrate)
        self.bitrate_combo.setCurrentIndex(self.bitrate_combo.findData(DEFAULT_BITRATE))
        self.channel_label = QLabel()
        self.channel_combo = QComboBox()
        self.channel_combo.addItem(DEFAULT_CHANNEL, DEFAULT_CHANNEL)
        self.connect_button = QPushButton()
        self.connect_button.setProperty("primary", True)
        self.connect_button.clicked.connect(self.toggle_connection)
        self.listen_only_note = QLabel()
        self.listen_only_note.setWordWrap(True)

        self.interface_box = QGroupBox()
        grid = QGridLayout(self.interface_box)
        grid.addWidget(self.interface_label, 0, 0)
        grid.addWidget(self.interface_combo, 0, 1)
        grid.addWidget(self.bitrate_label, 0, 2)
        grid.addWidget(self.bitrate_combo, 0, 3)
        grid.addWidget(self.channel_label, 0, 4)
        grid.addWidget(self.channel_combo, 0, 5)
        grid.addWidget(self.connect_button, 0, 6)
        grid.addWidget(self.listen_only_note, 1, 0, 1, 7)
        grid.setColumnStretch(1, 2)

        # --- bus status ---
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

        # --- raw frames ---
        self.frames_box = GlassCard()
        self.pause_check = QCheckBox()
        self.filter_edit = QLineEdit()
        self.filter_edit.textChanged.connect(lambda text: self.model.set_filter(text))
        self.clear_button = QPushButton()
        self.record_button = QPushButton()
        self.record_button.clicked.connect(self.toggle_recording)
        self.recording_label = QLabel()
        self.recording_label.setWordWrap(True)
        self._recording_message: tuple[str, dict[str, object]] | None = None
        toolbar = QHBoxLayout()
        toolbar.addWidget(self.pause_check)
        toolbar.addWidget(self.filter_edit, 1)
        toolbar.addWidget(self.clear_button)
        toolbar.addWidget(self.record_button)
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

        # --- J1939 network (stage 02) ---
        self.network_panel = NetworkPanel(lambda: self.manager.discovery)
        # Segmented control: one full-height view at a time (network first: what a mechanic needs most).
        self.views = QTabWidget()
        self.views.setObjectName("segmentedHost")
        self.views.tabBar().setObjectName("segmented")
        self.views.tabBar().setDrawBase(False)
        self.views.addTab(self.network_panel, "")
        self.views.addTab(self.frames_box, "")

        layout = QVBoxLayout(self)
        layout.addWidget(self.interface_box)
        layout.addWidget(self.status_box)
        layout.addWidget(self.views, 1)

        self.retranslate_ui()
        self._update_controls()

    # --- actions ---

    def toggle_connection(self) -> None:
        if self.manager.is_connected:
            self.disconnect_bus()
        else:
            self.connect_bus()

    def connect_bus(self) -> bool:
        try:
            self.manager.connect(
                self.interface_combo.currentData(),
                self.bitrate_combo.currentData(),
                self.channel_combo.currentData(),
            )
        except InterfaceError as exc:
            QMessageBox.warning(self, tr("dialog.error"), tr("connection.connect_failed", error=str(exc)))
            return False
        assert self.manager.listener is not None
        self.model.clear()
        self.network_panel.clear()
        self.bridge.attach(self.manager.listener)
        self._update_controls()
        self._on_connection_changed()
        return True

    def disconnect_bus(self) -> None:
        self.bridge.detach()
        self.manager.disconnect()
        self._update_controls()
        self._on_connection_changed()

    def toggle_recording(self) -> None:
        if self.manager.is_recording:
            result = self.manager.stop_recording()
            self._recording_message = ("connection.recording_saved", {"frames": result.frame_count, "path": str(result.path)})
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
        values["counters"].setText(f"TX {counters.tx} / RX {counters.rx}" if counters else "—")
        values["unique_ids"].setText(str(stats.unique_ids))
        self.show_warnings(stats.warnings)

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

    # --- texts and enabled state ---

    def _update_controls(self) -> None:
        connected = self.manager.is_connected
        for widget in (self.interface_combo, self.bitrate_combo, self.channel_combo):
            widget.setEnabled(not connected)
        self.connect_button.setText(tr("connection.disconnect") if connected else tr("connection.connect"))
        if self.connect_button.property("primary") == connected:  # filled accent only for "Connect"
            self.connect_button.setProperty("primary", not connected)
            self.connect_button.style().unpolish(self.connect_button)
            self.connect_button.style().polish(self.connect_button)
        self.record_button.setEnabled(connected)
        self.record_button.setText(
            tr("connection.stop_recording") if self.manager.is_recording else tr("connection.record")
        )
        if not connected:
            for value in self.status_values.values():
                value.setText(tr("value.none"))
            self.show_warnings(frozenset())

    def retranslate_ui(self) -> None:
        self.interface_box.setTitle(tr("connection.interface_box"))
        self.interface_label.setText(tr("connection.interface"))
        self.bitrate_label.setText(tr("connection.bitrate"))
        self.channel_label.setText(tr("connection.channel"))
        self.listen_only_note.setText(tr("connection.listen_only_note"))
        self.status_box.setTitle(tr("connection.status_box"))
        for key, label in self._status_names.items():
            label.setText(tr(f"connection.status.{key}"))
        self.views.setTabText(0, tr("network.box"))
        self.views.setTabText(1, tr("connection.frames_box"))
        self.pause_check.setText(tr("connection.pause"))
        self.filter_edit.setPlaceholderText(tr("connection.filter"))
        self.clear_button.setText(tr("connection.clear"))
        self._show_recording_message()
        self.network_panel.retranslate_ui()
        self.model.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(_COLUMNS) - 1)
        self._update_controls()
