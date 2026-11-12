"""Reports tab (stage 12): generate a session's PDF report (EN or FR), and find saved reports by VIN, date,
technician, fault code (SPN/FMI) or complaint/notes text. Opening a report opens the stored PDF; reports are never
overwritten — regenerating makes a new version."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.config import AppSettings
from app.i18n import current_language, tr
from app.reports.model import ConnectionInfo, LiveValue, Workshop
from app.services.connection import ConnectionManager
from app.services.live_decoder import LiveDataHub
from app.services.report_search import ReportSearch
from app.services.report_service import ReportData, ReportService
from app.services.session_service import SessionService


class ReportsTab(QWidget):
    def __init__(
        self,
        service: ReportService,
        search: ReportSearch,
        sessions: SessionService,
        manager: ConnectionManager,
        hub: LiveDataHub,
        settings: Callable[[], AppSettings],
        open_session: Callable[[int], None] = lambda _sid: None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self.search_service = search
        self.sessions = sessions
        self.manager = manager
        self.hub = hub
        self._settings = settings
        self._open_session = open_session
        self.inform: Callable[[str, str], None] = lambda title, text: QMessageBox.information(self, title, text)

        self.intro = QLabel()
        self.intro.setObjectName("secondary")
        self.intro.setWordWrap(True)

        # Generate row.
        self.session_label = QLabel()
        self.session_combo = QComboBox()
        self.session_combo.setMinimumWidth(320)
        self.generate_en = QPushButton()
        self.generate_en.setProperty("primary", True)
        self.generate_en.clicked.connect(lambda: self.generate("en"))
        self.generate_fr = QPushButton()
        self.generate_fr.setProperty("primary", True)
        self.generate_fr.clicked.connect(lambda: self.generate("fr"))
        gen = QHBoxLayout()
        gen.addWidget(self.session_label)
        gen.addWidget(self.session_combo, 1)
        gen.addWidget(self.generate_en)
        gen.addWidget(self.generate_fr)

        # Search row.
        self.search_vin = QLineEdit()
        self.search_tech = QLineEdit()
        self.search_spn = QLineEdit()
        self.search_fmi = QLineEdit()
        self.search_text = QLineEdit()
        self.search_button = QPushButton()
        self.search_button.clicked.connect(self.run_search)
        self.clear_button = QPushButton()
        self.clear_button.clicked.connect(self.clear_search)
        search_row = QHBoxLayout()
        for w in (self.search_vin, self.search_tech, self.search_spn, self.search_fmi, self.search_text):
            search_row.addWidget(w)
        search_row.addWidget(self.search_button)
        search_row.addWidget(self.clear_button)

        # Results.
        self.table = QTableWidget(0, 6)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        self.open_button = QPushButton()
        self.open_button.clicked.connect(self.open_pdf)
        self.folder_button = QPushButton()
        self.folder_button.clicked.connect(self.open_folder)
        self.session_button = QPushButton()
        self.session_button.clicked.connect(self.open_session)
        self.finalize_button = QPushButton()
        self.finalize_button.clicked.connect(self.finalize)
        actions = QHBoxLayout()
        actions.addWidget(self.open_button)
        actions.addWidget(self.folder_button)
        actions.addWidget(self.session_button)
        actions.addWidget(self.finalize_button)
        actions.addStretch(1)

        self.search_heading = QLabel()
        self.search_heading.setObjectName("secondary")
        layout = QVBoxLayout(self)
        layout.addWidget(self.intro)
        layout.addLayout(gen)
        layout.addWidget(self.search_heading)
        layout.addLayout(search_row)
        layout.addWidget(self.table, 1)
        layout.addLayout(actions)

        self._results: list[ReportData] = []
        self.refresh_sessions()
        self.run_search()
        self.retranslate_ui()

    # --- sessions ---

    def refresh_sessions(self) -> None:
        self.session_combo.blockSignals(True)
        current = self.session_combo.currentData()
        self.session_combo.clear()
        self.session_combo.addItem("—", None)
        for data in self.sessions.sessions():
            label = tr("session.item", id=data.id, when=f"{data.started_at:%Y-%m-%d %H:%M}",
                       who=data.customer_name or "—")
            self.session_combo.addItem(label, data.id)
        index = self.session_combo.findData(current)
        self.session_combo.setCurrentIndex(max(0, index))
        self.session_combo.blockSignals(False)

    def set_session(self, session_id: int | None) -> None:
        index = self.session_combo.findData(session_id)
        if index >= 0:
            self.session_combo.setCurrentIndex(index)

    # --- generate ---

    def _workshop(self) -> Workshop:
        s = self._settings()
        return Workshop(name=s.workshop_name, address=s.workshop_address, phone=s.workshop_phone,
                        logo_path=s.workshop_logo_path)

    def _connection_info(self) -> ConnectionInfo | None:
        info = self.manager.info
        if info is None:
            return None
        status = tr("mode.simulation_listen_only") if info.is_simulation else tr("mode.listen_only")
        return ConnectionInfo(interface_type=info.interface_name, can_channel=str(info.channel),
                              bitrate=f"{info.bitrate // 1000} kbit/s", status=status)

    def _live_values(self) -> list[LiveValue]:
        store = self.hub.store
        if store is None:
            return []
        values = []
        for signal in store.snapshot(include_missing=False):
            if signal.value is None or not signal.is_current:
                continue
            shown, unit = signal.definition.display(signal.value)
            values.append(LiveValue(name=signal.definition.name(current_language()),
                                    value=f"{shown:.{signal.definition.decimals}f}", unit=unit,
                                    status=signal.status.value))
        return values

    def generate(self, language: str):
        session_id = self.session_combo.currentData()
        if session_id is None:
            self.inform(tr("tab.reports"), tr("reports.need_session"))
            return None
        report = self.service.generate(session_id, language, workshop=self._workshop(),
                                       connection=self._connection_info(), live_values=self._live_values())
        self.run_search()
        self.inform(tr("tab.reports"), tr("reports.generated", id=report.report_id))
        return report

    # --- search ---

    def run_search(self):
        def num(edit: QLineEdit):
            value = edit.text().strip()
            return int(value) if value.isdigit() else None
        self._results = self.search_service.search(
            vin=self.search_vin.text().strip() or None,
            technician=self.search_tech.text().strip() or None,
            spn=num(self.search_spn), fmi=num(self.search_fmi),
            text_query=self.search_text.text().strip() or None)
        self._fill_table()
        return self._results

    def clear_search(self) -> None:
        for edit in (self.search_vin, self.search_tech, self.search_spn, self.search_fmi, self.search_text):
            edit.clear()
        self.run_search()

    def _fill_table(self) -> None:
        self.table.setRowCount(len(self._results))
        for row, r in enumerate(self._results):
            finalized = tr("reports.finalized_yes") if r.finalized else tr("reports.finalized_no")
            values = (r.report_id, f"{r.created_at:%Y-%m-%d %H:%M}", r.vin or "—", r.technician or "—",
                      r.language.upper(), finalized)
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, r.id)
                self.table.setItem(row, column, item)

    def _selected(self) -> ReportData | None:
        row = self.table.currentRow()
        if 0 <= row < len(self._results):
            return self._results[row]
        return None

    def open_pdf(self) -> None:
        report = self._selected()
        if report is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(report.file_path))

    def open_folder(self) -> None:
        report = self._selected()
        if report is not None:
            from pathlib import Path
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(report.file_path).parent)))

    def open_session(self) -> None:
        report = self._selected()
        if report is not None:
            self._open_session(report.session_id)

    def finalize(self):
        report = self._selected()
        if report is None:
            return None
        result = self.service.finalize(report.id)
        self.run_search()
        return result

    def retranslate_ui(self) -> None:
        self.intro.setText(tr("tab.reports.description"))
        self.session_label.setText(tr("session.label"))
        self.generate_en.setText(tr("reports.generate_en"))
        self.generate_fr.setText(tr("reports.generate_fr"))
        self.search_heading.setText(tr("reports.search_heading"))
        self.search_vin.setPlaceholderText(tr("reports.search_vin"))
        self.search_tech.setPlaceholderText(tr("reports.search_technician"))
        self.search_spn.setPlaceholderText(tr("reports.search_spn"))
        self.search_fmi.setPlaceholderText(tr("reports.search_fmi"))
        self.search_text.setPlaceholderText(tr("reports.search_text"))
        self.search_button.setText(tr("reports.search_button"))
        self.clear_button.setText(tr("reports.clear_search"))
        self.open_button.setText(tr("reports.open"))
        self.folder_button.setText(tr("reports.open_folder"))
        self.session_button.setText(tr("reports.open_session"))
        self.finalize_button.setText(tr("reports.finalize"))
        self.table.setHorizontalHeaderLabels([
            tr("reports.col.report_id"), tr("reports.col.date"), tr("reports.col.vin"),
            tr("reports.col.technician"), tr("reports.col.language"), tr("reports.col.finalized")])
        self._fill_table()
