"""Diagnostic session workspace (stage 08): the home of a vehicle visit.

Pick or start a session, walk the strict guided workflow, build a test plan (from the active faults' guidance or
free text), record measurements (pass/fail by range) and repairs, save the original and post-repair scans, and
see what the repair changed (new / cleared / still present). The PDF report is stage 12; here the last step just
marks the session ready.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.gui.dialogs.session_dialogs import SessionDialog, VehicleDialog
from app.gui.tabs.network_panel import address_text
from app.gui.widgets.workflow_stepper import WorkflowStepper
from app.i18n import current_language, tr
from app.services.connection import ConnectionManager
from app.services.knowledge_base import KnowledgeBase
from app.services.scan_compare import ScanComparison, compare_snapshots
from app.services.profile_service import ProfileService
from app.services.session_service import SessionData, SessionError, SessionService

OUTCOME_COLORS = {"pass": "#067647", "fail": "#b42318", "inconclusive": "#b54708", "": ""}
OUTCOMES = ("pass", "fail", "inconclusive")


class TestPlanTab(QWidget):
    def __init__(
        self,
        service: SessionService,
        manager: ConnectionManager,
        knowledge: KnowledgeBase,
        profiles: "ProfileService | None" = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self.manager = manager
        self.knowledge = knowledge
        self.profiles = profiles
        self.session_id: int | None = None
        self.run_dialog: Callable[[QDialog], bool] = lambda d: d.exec() == QDialog.DialogCode.Accepted
        self.inform: Callable[[str, str], None] = lambda title, text: QMessageBox.information(self, title, text)

        # --- top bar: session picker and creation ---
        self.session_combo = QComboBox()
        self.session_combo.setMinimumWidth(320)
        self.session_combo.currentIndexChanged.connect(self._session_picked)
        self.new_vehicle_button = QPushButton()
        self.new_vehicle_button.clicked.connect(self.new_vehicle)
        self.new_session_button = QPushButton()
        self.new_session_button.setProperty("primary", True)
        self.new_session_button.clicked.connect(self.new_session)
        self.close_button = QPushButton()
        self.close_button.clicked.connect(self.close_session)
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("session.label")))
        top.addWidget(self.session_combo, 1)
        top.addWidget(self.new_vehicle_button)
        top.addWidget(self.new_session_button)
        top.addWidget(self.close_button)
        self.header = QLabel()
        self.header.setWordWrap(True)
        self.header.setObjectName("secondary")

        # --- left: workflow stepper ---
        self.stepper = WorkflowStepper(service, lambda: self.session_id, self.refresh, self._save_scan)

        # --- right: test plan / measurements / repairs / comparison ---
        self.tabs = QTabWidget()
        self._build_test_plan()
        self._build_measurements()
        self._build_repairs()
        self._build_comparison()

        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self.stepper)
        splitter.addWidget(left)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.header)
        layout.addWidget(splitter, 1)
        self.refresh_sessions()
        self.retranslate_ui()

    # --- test plan tab ---

    def _build_test_plan(self) -> None:
        self.plan_widget = QWidget()
        self.plan_table = QTableWidget(0, 4)
        self.plan_table.horizontalHeader().setStretchLastSection(True)
        self.plan_table.verticalHeader().setVisible(False)
        self.add_from_faults_button = QPushButton()
        self.add_from_faults_button.clicked.connect(self.add_steps_from_faults)
        self.add_step_edit = QLineEdit()
        self.add_step_button = QPushButton()
        self.add_step_button.clicked.connect(self.add_free_step)
        row = QHBoxLayout()
        row.addWidget(self.add_from_faults_button)
        row.addWidget(self.add_step_edit, 1)
        row.addWidget(self.add_step_button)
        layout = QVBoxLayout(self.plan_widget)
        layout.addWidget(self.plan_table, 1)
        layout.addLayout(row)
        self.tabs.addTab(self.plan_widget, "")

    def _build_measurements(self) -> None:
        self.measure_widget = QWidget()
        self.measure_table = QTableWidget(0, 5)
        self.measure_table.horizontalHeader().setStretchLastSection(True)
        self.measure_table.verticalHeader().setVisible(False)
        self.m_name = QLineEdit()
        self.m_value = QDoubleSpinBox()
        self.m_value.setRange(-1e6, 1e6)
        self.m_value.setDecimals(3)
        self.m_unit = QLineEdit()
        self.m_unit.setMaximumWidth(70)
        self.m_min = QDoubleSpinBox()
        self.m_max = QDoubleSpinBox()
        for spin in (self.m_min, self.m_max):
            spin.setRange(-1e6, 1e6)
            spin.setDecimals(3)
            spin.setSpecialValueText("—")
            spin.setValue(spin.minimum())
        self.m_method = QLineEdit()
        self.m_method.setMaximumWidth(120)
        self.m_add = QPushButton()
        self.m_add.clicked.connect(self.add_measurement)
        row = QHBoxLayout()
        for w in (self.m_name, self.m_value, self.m_unit, self.m_min, self.m_max, self.m_method, self.m_add):
            row.addWidget(w)
        layout = QVBoxLayout(self.measure_widget)
        layout.addWidget(self.measure_table, 1)
        layout.addLayout(row)
        self.tabs.addTab(self.measure_widget, "")

    def _build_repairs(self) -> None:
        self.repair_widget = QWidget()
        self.repair_table = QTableWidget(0, 3)
        self.repair_table.horizontalHeader().setStretchLastSection(True)
        self.repair_table.verticalHeader().setVisible(False)
        self.r_work = QLineEdit()
        self.r_parts = QLineEdit()
        self.r_minutes = QSpinBox()
        self.r_minutes.setRange(0, 100000)
        self.r_add = QPushButton()
        self.r_add.clicked.connect(self.add_repair)
        row = QHBoxLayout()
        for w in (self.r_work, self.r_parts, self.r_minutes, self.r_add):
            row.addWidget(w)
        layout = QVBoxLayout(self.repair_widget)
        layout.addWidget(self.repair_table, 1)
        layout.addLayout(row)
        self.tabs.addTab(self.repair_widget, "")

    def _build_comparison(self) -> None:
        self.comparison_label = QLabel()
        self.comparison_label.setWordWrap(True)
        self.comparison_label.setTextFormat(Qt.TextFormat.RichText)
        self.comparison_label.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.tabs.addTab(self.comparison_label, "")

    # --- sessions ---

    def refresh_sessions(self) -> None:
        self.session_combo.blockSignals(True)
        current = self.session_combo.currentData()
        self.session_combo.clear()
        self.session_combo.addItem("—", None)
        for data in self.service.sessions():
            self.session_combo.addItem(self._session_label(data), data.id)
        index = self.session_combo.findData(current if current is not None else self.session_id)
        self.session_combo.setCurrentIndex(max(0, index))
        self.session_combo.blockSignals(False)
        self._session_picked()

    def _session_label(self, data: SessionData) -> str:
        vehicle = next((v for v in self.service.vehicles() if v.id == data.vehicle_id), None)
        name = (vehicle.make + " " + vehicle.registration).strip() if vehicle else ""
        flag = " · " + tr("session.training") if data.is_training else ""
        return tr("session.item", id=data.id, when=f"{data.started_at:%Y-%m-%d %H:%M}",
                  who=data.customer_name or name or "—") + flag

    def _session_picked(self) -> None:
        self.session_id = self.session_combo.currentData()
        self.refresh()

    def new_vehicle(self):
        dialog = VehicleDialog(self.service, vin_from_bus=self._vin_from_bus, profiles=self.profiles, parent=self)
        if self.run_dialog(dialog) and dialog.result_vehicle is not None:
            return dialog.result_vehicle
        return None

    def new_session(self) -> None:
        vehicles = self.service.vehicles()
        if not vehicles:
            vehicle = self.new_vehicle()
            if vehicle is None:
                return
        else:
            vehicle = self._choose_vehicle(vehicles)
            if vehicle is None:
                return
        is_training = self.manager.info.is_simulation if self.manager.info else False
        dialog = SessionDialog(self.service, vehicle, is_training=is_training, parent=self)
        if self.run_dialog(dialog) and dialog.session_id is not None:
            self.session_id = dialog.session_id
            self.refresh_sessions()

    def _choose_vehicle(self, vehicles):
        from PySide6.QtWidgets import QInputDialog

        labels = [f"{v.make} {v.model} {v.registration or (v.vin or '')}".strip() or f"#{v.id}" for v in vehicles]
        labels.append(tr("session.new_vehicle_choice"))
        choice, ok = QInputDialog.getItem(self, tr("session.choose_vehicle"), tr("session.vehicle"), labels, 0, False)
        if not ok:
            return None
        if choice == labels[-1]:
            return self.new_vehicle()
        return vehicles[labels.index(choice)]

    def close_session(self) -> None:
        if self.session_id is None:
            return
        self.service.close_session(self.session_id)
        self.refresh_sessions()

    # --- scans ---

    def _vin_from_bus(self) -> str | None:
        discovery = self.manager.discovery
        if discovery is None:
            return None
        for ecu in discovery.snapshot():
            vin = ecu.identification.get("vehicle_id", {}).get("vin")
            if vin:
                return vin
        return None

    def _save_scan(self, kind: str) -> bool:
        if self.session_id is None:
            return False
        info, discovery = self.manager.info, self.manager.discovery
        if info is None or discovery is None:
            self.inform(tr("session.scan_title"), tr("session.scan_need_connection"))
            return False
        ecus = discovery.snapshot()
        try:
            if kind == "original":
                self.service.save_original_scan(self.session_id, ecus, connection_id=info.connection_id)
            else:
                self.service.save_post_repair_scan(self.session_id, ecus, connection_id=info.connection_id)
        except SessionError as exc:
            self.inform(tr("session.scan_title"), str(exc))
            return False
        return True

    # --- test plan ---

    def add_steps_from_faults(self) -> int:
        if self.session_id is None:
            return 0
        discovery = self.manager.discovery
        ecus = discovery.snapshot() if discovery is not None else []
        added = 0
        for ecu in ecus:
            if ecu.dm1 is None:
                continue
            for dtc in ecu.dm1.dtcs:
                guidance = self.knowledge.guidance(dtc.spn, dtc.fmi)
                checks = (guidance.checks_fr if current_language() == "fr" else guidance.checks_en) if guidance else []
                if not checks:
                    checks = [tr("session.generic_check", spn=dtc.spn, fmi=dtc.fmi)]
                self.service.add_test_steps_from_guidance(self.session_id, checks, spn=dtc.spn, fmi=dtc.fmi)
                added += len(checks)
        if added == 0:
            self.inform(tr("session.test_plan"), tr("session.no_faults"))
        self.refresh()
        return added

    def add_free_step(self) -> None:
        text = self.add_step_edit.text().strip()
        if self.session_id is None or not text:
            return
        self.service.add_test_step(self.session_id, text)
        self.add_step_edit.clear()
        self.refresh()

    def _set_step_outcome(self, test_step_id: int, combo: QComboBox) -> None:
        self.service.set_test_step_outcome(test_step_id, combo.currentData())
        self.refresh()

    # --- measurements ---

    def add_measurement(self) -> None:
        if self.session_id is None or not self.m_name.text().strip():
            return
        low = None if self.m_min.value() == self.m_min.minimum() else self.m_min.value()
        high = None if self.m_max.value() == self.m_max.minimum() else self.m_max.value()
        self.service.add_measurement(self.session_id, self.m_name.text().strip(), self.m_value.value(),
                                     unit=self.m_unit.text().strip(), expected_min=low, expected_max=high,
                                     method=self.m_method.text().strip())
        self.m_name.clear()
        self.refresh()

    # --- repairs ---

    def add_repair(self) -> None:
        if self.session_id is None or not self.r_work.text().strip():
            return
        parts = [{"description": p.strip(), "quantity": 1} for p in self.r_parts.text().split(",") if p.strip()]
        self.service.add_repair(self.session_id, self.r_work.text().strip(), parts=parts,
                                minutes=self.r_minutes.value() or None)
        self.r_work.clear()
        self.r_parts.clear()
        self.refresh()

    # --- refresh everything ---

    def refresh(self) -> None:
        active = self.session_id is not None
        data = self.service.get_session(self.session_id) if active else None
        self.stepper.refresh()
        self.close_button.setEnabled(active and data.is_open)
        for widget in (self.tabs, self.add_from_faults_button, self.add_step_button, self.m_add, self.r_add):
            widget.setEnabled(active and (data.is_open if data else False))
        self.header.setText(self._header_text(data) if data else tr("session.none_selected"))
        if not active:
            for table in (self.plan_table, self.measure_table, self.repair_table):
                table.setRowCount(0)
            self.comparison_label.clear()
            return
        self._fill_test_plan()
        self._fill_measurements()
        self._fill_repairs()
        self._fill_comparison()

    def _header_text(self, data: SessionData) -> str:
        vehicle = next((v for v in self.service.vehicles() if v.id == data.vehicle_id), None)
        tech = self.service.technician_name(data.technician_id)
        parts = [tr("session.header", id=data.id,
                    vehicle=f"{vehicle.make} {vehicle.model}".strip() if vehicle else "—",
                    registration=(vehicle.registration if vehicle else "") or "—",
                    customer=data.customer_name or "—", phone=data.customer_phone or "—", technician=tech or "—",
                    status=tr(f"session.status.{data.status}"))]
        if data.is_training:
            parts.append(tr("session.training"))
        if data.complaint:
            parts.append(tr("session.complaint_label", text=data.complaint))
        return " · ".join(parts)

    def _fill_test_plan(self) -> None:
        steps = self.service.test_steps(self.session_id)
        self.plan_table.setRowCount(len(steps))
        for row, step in enumerate(steps):
            source = f"SPN {step.source_spn}/{step.source_fmi}" if step.source_spn is not None else tr("session.free")
            self.plan_table.setItem(row, 0, QTableWidgetItem(step.description))
            self.plan_table.setItem(row, 1, QTableWidgetItem(source))
            self.plan_table.setItem(row, 2, QTableWidgetItem(step.actual_result))
            combo = QComboBox()
            combo.addItem("—", "")
            for value in OUTCOMES:
                combo.addItem(tr(f"test.outcome.{value}"), value)
            combo.setCurrentIndex(max(0, combo.findData(step.outcome)))
            combo.currentIndexChanged.connect(lambda _=0, sid=step.id, c=combo: self._set_step_outcome(sid, c))
            self.plan_table.setCellWidget(row, 3, combo)

    def _fill_measurements(self) -> None:
        rows = self.service.measurements(self.session_id)
        self.measure_table.setRowCount(len(rows))
        for row, m in enumerate(rows):
            expected = _range_text(m.expected_min, m.expected_max)
            values = (m.name, "—" if m.value is None else f"{m.value:g} {m.unit}".strip(), expected, m.method,
                      tr(f"test.outcome.{m.outcome}") if m.outcome else "—")
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                if column == 4:
                    item.setForeground(QColor(OUTCOME_COLORS.get(m.outcome, "")))
                self.measure_table.setItem(row, column, item)

    def _fill_repairs(self) -> None:
        rows = self.service.repairs(self.session_id)
        self.repair_table.setRowCount(len(rows))
        for row, r in enumerate(rows):
            parts = ", ".join(p.get("description", "") for p in r["parts"]) or "—"
            minutes = f"{r['minutes']} min" if r["minutes"] else "—"
            for column, text in enumerate((r["work_performed"], parts, minutes)):
                self.repair_table.setItem(row, column, QTableWidgetItem(text))

    def _fill_comparison(self) -> None:
        before = self.service.original_snapshot(self.session_id)
        after = self.service.post_repair_snapshot(self.session_id)
        if before is None:
            self.comparison_label.setText(tr("session.compare_no_original"))
            return
        if after is None:
            self.comparison_label.setText(tr("session.compare_no_post"))
            return
        comparison = compare_snapshots(before, after)
        html = "<br>".join(_comparison_html(c) for c in comparison.values())
        self.comparison_label.setText(html)

    def retranslate_ui(self) -> None:
        self.new_vehicle_button.setText(tr("session.new_vehicle"))
        self.new_session_button.setText(tr("session.new"))
        self.close_button.setText(tr("session.close"))
        self.add_from_faults_button.setText(tr("session.add_from_faults"))
        self.add_step_button.setText(tr("session.add_step"))
        self.add_step_edit.setPlaceholderText(tr("session.step_placeholder"))
        self.plan_table.setHorizontalHeaderLabels(
            [tr("test.col.description"), tr("test.col.source"), tr("test.col.actual"), tr("test.col.outcome")])
        self.measure_table.setHorizontalHeaderLabels(
            [tr("measure.col.name"), tr("measure.col.value"), tr("measure.col.range"), tr("measure.col.method"),
             tr("measure.col.outcome")])
        self.repair_table.setHorizontalHeaderLabels(
            [tr("repair.col.work"), tr("repair.col.parts"), tr("repair.col.time")])
        self.m_name.setPlaceholderText(tr("measure.name"))
        self.m_unit.setPlaceholderText(tr("measure.unit"))
        self.m_min.setPrefix(tr("measure.min") + " ")
        self.m_max.setPrefix(tr("measure.max") + " ")
        self.m_method.setPlaceholderText(tr("measure.method"))
        self.m_add.setText(tr("measure.add"))
        self.r_work.setPlaceholderText(tr("repair.work"))
        self.r_parts.setPlaceholderText(tr("repair.parts"))
        self.r_add.setText(tr("repair.add"))
        for index, key in enumerate(("session.tab.test_plan", "session.tab.measurements", "session.tab.repairs",
                                     "session.tab.comparison")):
            self.tabs.setTabText(index, tr(key))
        self.stepper.retranslate_ui()
        self.refresh()


def _range_text(low: float | None, high: float | None) -> str:
    if low is None and high is None:
        return "—"
    if low is not None and high is not None:
        return f"{low:g} – {high:g}"
    if low is not None:
        return f"≥ {low:g}"
    return f"≤ {high:g}"


def _comparison_html(c: ScanComparison) -> str:
    def names(keys):
        return ", ".join(f"{address_text(k.source_address)} SPN {k.spn}/{k.fmi}" for k in keys) or "—"

    return (f"<b>{c.dm_type}</b> — "
            f"<span style='color:#067647'>{tr('compare.cleared')}: {names(c.cleared)}</span> · "
            f"<span style='color:#b42318'>{tr('compare.new')}: {names(c.new)}</span> · "
            f"{tr('compare.still_present')}: {names(c.still_present)}")
