"""Adapter-cable mapping table with validation badges, and the cable editor (create / copy / edit user cables)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from pydantic import ValidationError

from app.communication.connectors.cable import AdapterCable, InterfaceConnector, InterfaceSignal, PinMapping
from app.communication.connectors.model import DiagnosticConnector
from app.communication.connectors.validation import CableReport, Finding, Severity, validate_cable
from app.gui.connector_texts import (
    OK_COLOR,
    SEVERITY_COLORS,
    cable_name,
    cable_notes,
    connector_name,
    finding_text,
    interface_signal_name,
    pin_function,
    severity_name,
)
from app.i18n import tr

_COLUMNS = ("cable.col.vehicle_pin", "cable.col.function", "cable.col.interface_pin", "cable.col.signal",
            "cable.col.status")


def findings_html(findings: tuple[Finding, ...] | list[Finding]) -> str:
    if not findings:
        return ""
    lines = []
    for finding in sorted(findings, key=lambda f: -f.severity):
        color = SEVERITY_COLORS[finding.severity]
        lines.append(f"<span style='color:{color}'><b>{severity_name(finding.severity)}</b></span> — "
                     f"{finding_text(finding)}")
    return "<br>".join(lines)


def report_summary_html(report: CableReport) -> str:
    if report.valid:
        head = f"<span style='color:{OK_COLOR}'><b>{tr('cable.valid', channel=report.channel)}</b></span>"
    else:
        head = (f"<span style='color:{SEVERITY_COLORS[Severity.DANGER]}'>"
                f"<b>{tr('cable.not_valid', channel=report.channel)}</b></span>")
    details = findings_html(report.findings)
    return head + ("<br>" + details if details else "")


class CableMappingTable(QWidget):
    """Read-only view of one cable on one connector, with a badge per row and the findings below."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.table = QTableWidget(0, len(_COLUMNS))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        self.findings = QLabel()
        self.findings.setWordWrap(True)
        self.findings.setTextFormat(Qt.TextFormat.RichText)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.notes)
        layout.addWidget(self.findings)
        self._state: tuple[AdapterCable | None, DiagnosticConnector | None, CableReport | None] = (None, None, None)
        self.retranslate_ui()

    def show_cable(self, cable: AdapterCable | None, connector: DiagnosticConnector | None,
                   report: CableReport | None) -> None:
        self._state = (cable, connector, report)
        self._fill()

    def _fill(self) -> None:
        cable, connector, report = self._state
        mapping = cable.mapping if cable else ()
        self.table.setRowCount(len(mapping))
        for row, m in enumerate(mapping):
            pin = connector.pin(m.vehicle_pin) if connector else None
            severity = report.severity_for_pin(m.vehicle_pin) if report else None
            status = severity_name(severity) if severity is not None else tr("cable.status_ok")
            values = (m.vehicle_pin, pin_function(pin) if pin else tr("cable.unknown_pin"), m.interface_pin,
                      interface_signal_name(m.signal), status)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 4:
                    item.setForeground(QColor(SEVERITY_COLORS[severity] if severity is not None else OK_COLOR))
                self.table.setItem(row, column, item)
        if cable is None:
            self.notes.setText(tr("cable.none_selected"))
        else:
            note = cable_notes(cable)
            power = tr("cable.power_on") if cable.supplies_interface_power else tr("cable.power_off")
            separator = " "
            self.notes.setText(separator.join(text for text in (note, power) if text))
        self.findings.setText(report_summary_html(report) if report else "")

    def retranslate_ui(self) -> None:
        self.table.setHorizontalHeaderLabels([tr(key) for key in _COLUMNS])
        self._fill()


class CableEditorDialog(QDialog):
    """Create or edit a user cable. Validation runs live; a cable with a "danger" finding can be saved (to
    document it) but the wizard will not let it be used."""

    changed = Signal()

    def __init__(
        self,
        connector: DiagnosticConnector,
        cable: AdapterCable | None = None,
        *,
        cable_id: str,
        interface_accepts_24v: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.connector = connector
        self.cable_id = cable_id
        self.interface_accepts_24v = interface_accepts_24v
        self.result_cable: AdapterCable | None = None
        self.setWindowTitle(tr("cable_editor.title"))

        self.name_edit = QLineEdit(cable.name if cable else "")
        self.interface_combo = QComboBox()
        for connector_type in InterfaceConnector:
            self.interface_combo.addItem(tr(f"interface_connector.{connector_type.value}"), connector_type.value)
        if cable:
            self.interface_combo.setCurrentIndex(self.interface_combo.findData(cable.interface_connector.value))
        self.power_check = QCheckBox(tr("cable_editor.supplies_power"))
        self.power_check.setChecked(bool(cable and cable.supplies_interface_power))
        self.power_check.setToolTip(tr("cable_editor.supplies_power_help"))
        self.notes_edit = QLineEdit(cable.notes if cable else "")

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(
            [tr("cable.col.vehicle_pin"), tr("cable.col.interface_pin"), tr("cable.col.signal")]
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        for m in cable.mapping if cable else ():
            self.add_row(m)
        self.add_button = QPushButton(tr("cable_editor.add_row"))
        self.add_button.clicked.connect(lambda: self.add_row())
        self.remove_button = QPushButton(tr("cable_editor.remove_row"))
        self.remove_button.clicked.connect(self.remove_row)
        self.validation = QLabel()
        self.validation.setWordWrap(True)
        self.validation.setTextFormat(Qt.TextFormat.RichText)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)

        form = QFormLayout()
        form.addRow(tr("cable_editor.name"), self.name_edit)
        form.addRow(tr("cable_editor.interface_connector"), self.interface_combo)
        form.addRow(tr("cable_editor.notes"), self.notes_edit)
        form.addRow("", self.power_check)
        row_buttons = QHBoxLayout()
        row_buttons.addWidget(self.add_button)
        row_buttons.addWidget(self.remove_button)
        row_buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("cable_editor.vehicle_connector", connector=connector_name(connector))))
        layout.addLayout(form)
        layout.addWidget(self.table, 1)
        layout.addLayout(row_buttons)
        layout.addWidget(self.validation)
        layout.addWidget(self.buttons)
        self.name_edit.textChanged.connect(self.revalidate)
        self.power_check.toggled.connect(self.revalidate)
        self.resize(640, 520)
        self.revalidate()

    def add_row(self, mapping: PinMapping | None = None) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        pin_combo = QComboBox()
        for pin in self.connector.pin_map:
            pin_combo.addItem(f"{pin.pin} — {pin_function(pin)}", pin.pin)
        signal_combo = QComboBox()
        for signal in InterfaceSignal:
            signal_combo.addItem(interface_signal_name(signal), signal.value)
        interface_pin = QLineEdit(mapping.interface_pin if mapping else "")
        if mapping:
            pin_combo.setCurrentIndex(max(0, pin_combo.findData(mapping.vehicle_pin)))
            signal_combo.setCurrentIndex(signal_combo.findData(mapping.signal.value))
        pin_combo.currentIndexChanged.connect(self.revalidate)
        signal_combo.currentIndexChanged.connect(self.revalidate)
        interface_pin.textChanged.connect(self.revalidate)
        self.table.setCellWidget(row, 0, pin_combo)
        self.table.setCellWidget(row, 1, interface_pin)
        self.table.setCellWidget(row, 2, signal_combo)
        self.revalidate()

    def remove_row(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            row = self.table.rowCount() - 1
        if row >= 0:
            self.table.removeRow(row)
        self.revalidate()

    def mappings(self) -> list[PinMapping]:
        result = []
        for row in range(self.table.rowCount()):
            pin = self.table.cellWidget(row, 0).currentData()
            interface_pin = self.table.cellWidget(row, 1).text().strip()
            signal = self.table.cellWidget(row, 2).currentData()
            if pin and interface_pin:
                result.append(PinMapping(vehicle_pin=pin, interface_pin=interface_pin, signal=InterfaceSignal(signal)))
        return result

    def build_cable(self) -> AdapterCable:
        return AdapterCable(
            cable_id=self.cable_id,
            name=self.name_edit.text().strip() or tr("cable_editor.unnamed"),
            vehicle_connector_id=self.connector.connector_id,
            interface_connector=InterfaceConnector(self.interface_combo.currentData()),
            mapping=tuple(self.mappings()),
            supplies_interface_power=self.power_check.isChecked(),
            notes=self.notes_edit.text().strip(),
            source=tr("cable_editor.source_user"),
            user_defined=True,
        )

    def revalidate(self) -> None:
        try:
            cable = self.build_cable()
        except ValidationError as exc:
            self.validation.setText(tr("cable_editor.invalid", error=exc.errors()[0]["msg"]))
            return
        report = validate_cable(cable, self.connector, interface_accepts_24v=self.interface_accepts_24v)
        self.validation.setText(report_summary_html(report))
        self.changed.emit()

    def save(self) -> None:
        try:
            cable = self.build_cable()
        except ValidationError as exc:
            QMessageBox.warning(self, tr("dialog.error"), tr("cable_editor.invalid", error=exc.errors()[0]["msg"]))
            return
        self.result_cable = cable
        self.accept()


def preset_label(cable: AdapterCable) -> str:
    return cable_name(cable) if cable.user_defined else tr("cable.preset_label", name=cable_name(cable))
