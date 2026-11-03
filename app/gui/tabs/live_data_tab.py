"""Live data tab (stage 06): every decoded signal with source address, value, unit, valid range, status, age and
quality; tick signals to graph them; record (with markers), export CSV/JSON, play a recording back, load a DBC.

Stale values are greyed with their age and never shown as current; signals never received show "—" with the
reason. Values are never interpolated.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app.gui.widgets.value_tile import STATUS_COLORS, status_text, value_text
from app.i18n import current_language, tr
from app.protocols.j1939.signals import SignalCatalog
from app.services.audit import AuditCategory
from app.services.connection import ConnectionManager
from app.services.db import Database
from app.services.export import export_csv, export_json, list_recordings
from app.services.live_decoder import LiveDataHub, LiveSignal
from app.services.playback import SPEEDS, Playback, samples_from_can_log, samples_from_recording
from app.services.recorder import Recorder

REFRESH_MS = 500
COLUMNS = ("graph", "signal", "sa", "value", "unit", "range", "status", "age", "quality", "source")


def quality_text(signal: LiveSignal) -> str:
    q = signal.quality
    if q is None:
        return "—"
    return tr("live.quality_value", rate=f"{q.rate_hz:.1f}", expected=f"{q.expected_hz:.0f}",
              bad=f"{q.bad_percent:.0f}", gap=f"{q.max_gap_s:.1f}")


class LiveTableModel(QAbstractTableModel):
    def __init__(self, hub: LiveDataHub) -> None:
        super().__init__()
        self.hub = hub
        self.rows: list[LiveSignal] = []
        self.filter = ""

    def set_signals(self, signals: list[LiveSignal]) -> None:
        text = self.filter.casefold()
        language = current_language()
        rows = [s for s in signals if not text or text in s.definition.name(language).casefold()
                or text in s.definition.key or text in str(s.definition.spn)]
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802 (Qt API)
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return tr(f"live.col.{COLUMNS[section]}")
        return None

    def flags(self, index: QModelIndex):
        base = super().flags(index)
        row = self.rows[index.row()]
        if index.column() == 0 and row.source_address is not None:
            return base | Qt.ItemFlag.ItemIsUserCheckable
        return base

    def _selection_key(self, row: LiveSignal) -> tuple[str, int] | None:
        return (row.definition.key, row.source_address) if row.source_address is not None else None

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        column = COLUMNS[index.column()]
        if role == Qt.ItemDataRole.CheckStateRole and column == "graph":
            key = self._selection_key(row)
            if key is None:
                return None
            return Qt.CheckState.Checked if key in self.hub.selected else Qt.CheckState.Unchecked
        if role == Qt.ItemDataRole.ForegroundRole and column in ("value", "status", "age"):
            color = STATUS_COLORS[row.status]
            return QColor(color) if color else None
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        d = row.definition
        if column == "signal":
            return f"{d.name(current_language())} (SPN {d.spn})" if d.spn is not None else d.name(current_language())
        if column == "sa":
            return f"0x{row.source_address:02X}" if row.source_address is not None else "—"
        if column == "value":
            return value_text(row)
        if column == "unit":
            return d.display(0.0)[1]
        if column == "range":
            return d.range_text()
        if column == "status":
            return status_text(row)
        if column == "age":
            return f"{row.age_s:.1f} s" if row.age_s is not None else "—"
        if column == "quality":
            return quality_text(row)
        if column == "source":
            return tr("verification.requires_oem") if d.verification == "requires_oem_verification" else d.source
        return None

    def setData(self, index: QModelIndex, value, role=Qt.ItemDataRole.EditRole) -> bool:  # noqa: N802
        if role != Qt.ItemDataRole.CheckStateRole or COLUMNS[index.column()] != "graph":
            return False
        key = self._selection_key(self.rows[index.row()])
        if key is None:
            return False
        if Qt.CheckState(value) == Qt.CheckState.Checked:
            self.hub.selected.add(key)
        else:
            self.hub.selected.discard(key)
        self.dataChanged.emit(index, index)
        return True


class LiveDataTab(QWidget):
    def __init__(
        self,
        manager: ConnectionManager,
        hub: LiveDataHub,
        db: Database,
        stale_timeout_s: Callable[[], float],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.manager = manager
        self.hub = hub
        self.db = db
        self._stale_timeout_s = stale_timeout_s
        self.recorder: Recorder | None = None
        self._started_raw_log = False
        #: Asks for a file path; tests replace it. (title, default name, filter) → path or None.
        self.ask_path: Callable[[str, str, str, bool], Path | None] = self._ask_path
        self.ask_text: Callable[[str, str], str | None] = self._ask_text
        self.inform: Callable[[str, str], None] = lambda title, text: QMessageBox.information(self, title, text)

        self.mode_label = QLabel()
        self.filter_edit = QLineEdit()
        self.filter_edit.textChanged.connect(self._filter_changed)
        self.dbc_button = QPushButton()
        self.dbc_button.clicked.connect(self.load_dbc)
        top = QHBoxLayout()
        top.addWidget(self.mode_label)
        top.addWidget(self.filter_edit, 1)
        top.addWidget(self.dbc_button)

        self.model = LiveTableModel(hub)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate((60, 300, 60, 90, 60, 130, 150, 70, 230)):
            self.table.horizontalHeader().resizeSection(column, width)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setAlternatingRowColors(True)

        self.record_button = QPushButton()
        self.record_button.setProperty("primary", True)
        self.record_button.clicked.connect(self.toggle_recording)
        self.marker_button = QPushButton()
        self.marker_button.clicked.connect(self.add_marker)
        self.recording_combo = QComboBox()
        self.recording_combo.setMinimumWidth(260)
        self.csv_button = QPushButton()
        self.csv_button.clicked.connect(lambda: self.export("csv"))
        self.json_button = QPushButton()
        self.json_button.clicked.connect(lambda: self.export("json"))
        self.play_button = QPushButton()
        self.play_button.clicked.connect(self.toggle_playback)
        self.play_log_button = QPushButton()
        self.play_log_button.clicked.connect(self.play_can_log)
        self.speed_combo = QComboBox()
        for speed in SPEEDS:
            self.speed_combo.addItem(f"×{speed:g}", speed)
        self.speed_combo.setCurrentIndex(self.speed_combo.findData(1.0))
        self.speed_combo.currentIndexChanged.connect(self._speed_changed)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        record_row = QHBoxLayout()
        for widget in (self.record_button, self.marker_button, self.recording_combo, self.csv_button,
                       self.json_button, self.play_button, self.play_log_button, self.speed_combo):
            record_row.addWidget(widget)
        record_row.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.table, 1)
        layout.addLayout(record_row)
        layout.addWidget(self.status_label)

        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh_recordings()
        self.retranslate_ui()

    # --- display ---

    def _filter_changed(self, text: str) -> None:
        self.model.filter = text.strip()
        self.refresh()

    def refresh(self) -> None:
        if self.recorder is not None and self.manager.live is None:
            self.toggle_recording()  # the connection ended: close the recording (its samples are kept)
        playback = self.hub.playback
        if isinstance(playback, Playback):
            playback.tick()
        store = self.hub.store
        self.model.set_signals(store.snapshot() if store is not None else [])
        self.mode_label.setText(tr(f"dashboard.mode.{self.hub.mode.value}"))
        self._update_buttons()

    def _update_buttons(self) -> None:
        connected = self.manager.is_connected and self.manager.live is not None
        playing = self.hub.playback is not None
        self.record_button.setEnabled(connected and not playing)
        self.record_button.setText(tr("live.stop_recording") if self.recorder else tr("live.record"))
        self.marker_button.setEnabled(self.recorder is not None)
        has_recording = self.recording_combo.count() > 0
        for button in (self.csv_button, self.json_button):
            button.setEnabled(has_recording and self.recorder is None)
        self.play_button.setEnabled((has_recording or playing) and not connected and self.recorder is None)
        self.play_button.setText(tr("live.stop_playback") if playing else tr("live.play"))
        self.play_log_button.setEnabled(not connected and not playing)

    def refresh_recordings(self) -> None:
        current = self.recording_combo.currentData()
        self.recording_combo.clear()
        for row in list_recordings(self.db):
            label = tr("live.recording_item", id=row.id, start=f"{row.started_at:%Y-%m-%d %H:%M}", samples=row.sample_count)
            if row.is_training:
                label += " · " + tr("live.training")
            self.recording_combo.addItem(label, row.id)
        if current is not None:
            self.recording_combo.setCurrentIndex(max(0, self.recording_combo.findData(current)))

    # --- recording ---

    def toggle_recording(self) -> int | None:
        if self.recorder is not None:
            summary = self.recorder.stop()
            self.recorder = None
            if self._started_raw_log and self.manager.is_recording:
                self.manager.stop_recording()
            self._started_raw_log = False
            self.status_label.setText(tr("live.recording_saved", id=summary.recording_id, samples=summary.samples,
                                         seconds=f"{summary.duration_s:.0f}"))
            self.refresh_recordings()
            self.recording_combo.setCurrentIndex(self.recording_combo.findData(summary.recording_id))
            self._update_buttons()
            return summary.recording_id
        live, info = self.manager.live, self.manager.info
        if live is None or info is None:
            return None
        if not self.manager.is_recording:
            self.manager.start_recording()  # raw CAN log alongside, so the recording can be decoded again later
            self._started_raw_log = True
        keys = {key for key, _sa in self.hub.selected} or None
        self.recorder = Recorder(self.db, self.manager.audit, live.store, keys=keys,
                                 can_log_id=self.manager.can_log_id, is_training=info.is_simulation)
        recording_id = self.recorder.start()
        self.status_label.setText(tr("live.recording_running", id=recording_id))
        self._update_buttons()
        return recording_id

    def add_marker(self) -> int | None:
        if self.recorder is None:
            return None
        text = self.ask_text(tr("live.marker_title"), tr("live.marker_prompt"))
        if not text:
            return None
        marker_id = self.recorder.add_marker(text)
        self.status_label.setText(tr("live.marker_added", text=text, seconds=f"{self.recorder.elapsed_s:.0f}"))
        return marker_id

    def stop_all(self) -> None:
        """Before disconnecting / closing."""
        if self.recorder is not None:
            self.toggle_recording()
        self.hub.playback = None

    # --- export ---

    def export(self, kind: str) -> Path | None:
        recording_id = self.recording_combo.currentData()
        if recording_id is None:
            return None
        path = self.ask_path(tr("live.export_title"), f"recording-{recording_id}.{kind}",
                             "CSV (*.csv)" if kind == "csv" else "JSON (*.json)", True)
        if path is None:
            return None
        catalog = self.manager.signal_catalog or SignalCatalog.from_seed()
        exporter = export_csv if kind == "csv" else export_json
        count = exporter(self.db, recording_id, path, catalog, current_language())
        self.manager.audit.record(AuditCategory.USER_ACTION, "live_recording_exported",
                                  {"recording_id": recording_id, "format": kind, "file": str(path), "samples": count})
        self.status_label.setText(tr("live.exported", samples=count, path=str(path)))
        return path

    # --- playback ---

    def _catalog(self) -> SignalCatalog:
        if self.manager.signal_catalog is None:
            self.manager.signal_catalog = SignalCatalog.from_seed()
        return self.manager.signal_catalog

    def _start_playback(self, samples: list, title: str) -> Playback | None:
        if self.manager.is_connected:
            return None
        if not samples:
            self.inform(tr("live.play"), tr("live.playback_empty"))
            return None
        playback = Playback(samples, self._catalog(), title=title, speed=self.speed_combo.currentData(),
                            stale_timeout_s=self._stale_timeout_s)
        self.hub.playback = playback
        self.manager.audit.record(AuditCategory.USER_ACTION, "live_playback_started",
                                  {"title": title, "samples": len(samples), "speed": playback.speed})
        self.status_label.setText(tr("live.playing", title=title))
        self.refresh()
        return playback

    def toggle_playback(self) -> Playback | None:
        if self.hub.playback is not None:
            self.hub.playback = None
            self.manager.audit.record(AuditCategory.USER_ACTION, "live_playback_stopped", {})
            self.status_label.setText(tr("live.playback_stopped"))
            self.refresh()
            return None
        recording_id = self.recording_combo.currentData()
        if recording_id is None:
            return None
        return self._start_playback(samples_from_recording(self.db, recording_id),
                                    tr("live.recording_title", id=recording_id))

    def play_can_log(self) -> Playback | None:
        path = self.ask_path(tr("live.play_log"), "", "BLF (*.blf)", False)
        if path is None:
            return None
        return self._start_playback(samples_from_can_log(path, self._catalog()), path.name)

    def _speed_changed(self) -> None:
        if isinstance(self.hub.playback, Playback):
            self.hub.playback.set_speed(self.speed_combo.currentData())

    # --- DBC ---

    def load_dbc(self) -> int | None:
        path = self.ask_path(tr("live.load_dbc"), "", "DBC (*.dbc)", False)
        if path is None:
            return None
        try:
            added = self._catalog().load_dbc(path)
        except Exception as exc:  # malformed file: tell the user, keep the current definitions
            self.inform(tr("live.load_dbc"), tr("live.dbc_failed", error=str(exc)))
            return None
        self.manager.audit.record(AuditCategory.USER_ACTION, "dbc_loaded", {"file": path.name, "signals": added})
        self.status_label.setText(tr("live.dbc_loaded", file=path.name, count=added))
        return added

    # --- dialogs (replaced in tests) ---

    def _ask_path(self, title: str, default: str, file_filter: str, save: bool) -> Path | None:
        if save:
            name, _ = QFileDialog.getSaveFileName(self, title, default, file_filter)
        else:
            name, _ = QFileDialog.getOpenFileName(self, title, default, file_filter)
        return Path(name) if name else None

    def _ask_text(self, title: str, prompt: str) -> str | None:
        text, ok = QInputDialog.getText(self, title, prompt)
        return text.strip() if ok and text.strip() else None

    def retranslate_ui(self) -> None:
        self.filter_edit.setPlaceholderText(tr("live.filter"))
        self.dbc_button.setText(tr("live.load_dbc"))
        self.marker_button.setText(tr("live.marker"))
        self.csv_button.setText(tr("live.export_csv"))
        self.json_button.setText(tr("live.export_json"))
        self.play_log_button.setText(tr("live.play_log"))
        self.model.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(COLUMNS) - 1)
        self.refresh_recordings()
        self.refresh()

