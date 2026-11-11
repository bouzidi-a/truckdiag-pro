"""Air/brake assistant tab (stage 11): guided pneumatic and brake checks behind a safety gate.

Nothing below the safety card is usable until the checklist is confirmed for the chosen session (it expires after
30 minutes or when the session changes). The spec warning is always shown and cannot be disabled. Procedures are
readings only — no valve is actuated and nothing is written to any brake/air ECU. Live circuit pressures are shown
where the truck broadcasts them (AIR1). Pressures use the unit chosen in Settings; stroke is in millimetres.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.assistants.air_brake.procedures import ProcedureType
from app.assistants.air_brake.records import Side, SlackType
from app.assistants.air_brake.timers import Stopwatch
from app.assistants.air_brake.units import PressureUnit, from_kpa, to_kpa
from app.core.config import AppSettings
from app.i18n import current_language, tr
from app.services.air_brake_service import AirBrakeError, AirBrakeService
from app.services.session_service import SessionError, SessionService

RESULT_COLORS = {"pass": "#067647", "fail": "#b42318", "inconclusive": "#b54708", "recorded": "#1f6fc4"}


class AirBrakeTab(QWidget):
    def __init__(
        self,
        service: AirBrakeService,
        sessions: SessionService,
        settings: Callable[[], AppSettings],
        open_wheel_speed_test: Callable[[], None] = lambda: None,
        open_ebs_faults: Callable[[], None] = lambda: None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self.sessions = sessions
        self._settings = settings
        self._open_wheel_speed_test = open_wheel_speed_test
        self._open_ebs_faults = open_ebs_faults
        self.session_id: int | None = None
        self._marks: list[tuple[float, float]] = []  # (elapsed_s, kPa)
        self._stopwatch = Stopwatch()
        self.inform: Callable[[str, str], None] = lambda title, text: QMessageBox.information(self, title, text)

        self.intro = QLabel()
        self.intro.setWordWrap(True)
        self.intro.setObjectName("secondary")
        self.session_label = QLabel()
        self.session_combo = QComboBox()
        self.session_combo.setMinimumWidth(320)
        self.session_combo.currentIndexChanged.connect(self._session_picked)
        top = QHBoxLayout()
        top.addWidget(self.session_label)
        top.addWidget(self.session_combo, 1)

        self._build_safety_card()
        self._build_procedures()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        host_layout.addWidget(self.procedures)
        scroll.setWidget(host)

        layout = QVBoxLayout(self)
        layout.addWidget(self.intro)
        layout.addLayout(top)
        layout.addWidget(self.safety_card)
        layout.addWidget(scroll, 1)

        self.refresh_sessions()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.retranslate_ui()

    # --- safety gate ---

    def _build_safety_card(self) -> None:
        self.safety_card = QFrame()
        self.safety_card.setObjectName("glassCard")
        box = QVBoxLayout(self.safety_card)
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet(
            "background:#b42318;color:white;font-weight:800;padding:10px 14px;border-radius:10px;")
        self.safety_heading = QLabel()
        self.safety_heading.setObjectName("secondary")
        box.addWidget(self.warning)
        box.addWidget(self.safety_heading)
        self.checks: list[QCheckBox] = []
        for item in self.service.checklist_items:
            check = QCheckBox()
            check.setProperty("item_key", item)
            check.stateChanged.connect(self._update_confirm_enabled)
            self.checks.append(check)
            box.addWidget(check)
        self.confirm_button = QPushButton()
        self.confirm_button.setProperty("primary", True)
        self.confirm_button.clicked.connect(self.confirm_safety)
        self.gate_status = QLabel()
        self.gate_status.setObjectName("secondary")
        row = QHBoxLayout()
        row.addWidget(self.confirm_button)
        row.addWidget(self.gate_status, 1)
        box.addLayout(row)

    def all_checked(self) -> bool:
        return all(c.isChecked() for c in self.checks)

    def _update_confirm_enabled(self) -> None:
        self.confirm_button.setEnabled(self.session_id is not None and self.all_checked())

    def confirm_safety(self) -> bool:
        if self.session_id is None or not self.all_checked():
            return False
        try:
            self.service.confirm_safety(self.session_id)
        except (AirBrakeError, SessionError) as exc:
            self.inform(tr("tab.air_brake"), str(exc))
            return False
        self._refresh_gate()
        return True

    @property
    def gate_open(self) -> bool:
        return self.session_id is not None and self.service.safety_open(self.session_id)

    def _refresh_gate(self) -> None:
        open_ = self.gate_open
        self.procedures.setEnabled(open_)
        if open_:
            minutes = int(self.service.safety_remaining_s(self.session_id) // 60) + 1
            self.gate_status.setText(tr("air_brake.confirmed", minutes=minutes))
        else:
            self.gate_status.setText(tr("air_brake.not_confirmed"))
        self._update_confirm_enabled()

    # --- procedures ---

    def _pressure_spin(self, maximum: float = 2000.0) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(0.0, maximum)
        spin.setDecimals(1)
        return spin

    def _build_procedures(self) -> None:
        self.procedures = QWidget()
        outer = QVBoxLayout(self.procedures)
        outer.setContentsMargins(0, 0, 0, 0)

        # Live pressures.
        self.live_pressure = QLabel()
        self.live_pressure.setObjectName("secondary")
        outer.addWidget(self.live_pressure)

        # Build-up.
        self.build_up_card = QFrame()
        self.build_up_card.setObjectName("glassCard")
        bu = QVBoxLayout(self.build_up_card)
        self.build_up_heading = QLabel()
        self.build_up_heading.setObjectName("secondary")
        bu.addWidget(self.build_up_heading)
        self.bu_pressure = self._pressure_spin()
        self.bu_start = QPushButton()
        self.bu_start.clicked.connect(self._start_build_up)
        self.bu_mark = QPushButton()
        self.bu_mark.clicked.connect(self._add_mark)
        self.bu_run = QPushButton()
        self.bu_run.setProperty("primary", True)
        self.bu_run.clicked.connect(self.run_build_up)
        self.bu_reset = QPushButton()
        self.bu_reset.clicked.connect(self._reset_build_up)
        self.bu_marks_label = QLabel()
        row = QHBoxLayout()
        for w in (self.bu_start, self.bu_pressure, self.bu_mark, self.bu_run, self.bu_reset):
            row.addWidget(w)
        bu.addLayout(row)
        bu.addWidget(self.bu_marks_label)
        outer.addWidget(self.build_up_card)

        # Leak-down.
        self.leak_card = QFrame()
        self.leak_card.setObjectName("glassCard")
        lk = QVBoxLayout(self.leak_card)
        self.leak_heading = QLabel()
        self.leak_heading.setObjectName("secondary")
        lk.addWidget(self.leak_heading)
        self.leak_variant = QComboBox()
        self.leak_variant.addItem("", False)
        self.leak_variant.addItem("", True)
        self.leak_start = self._pressure_spin()
        self.leak_end = self._pressure_spin()
        self.leak_seconds = QSpinBox()
        self.leak_seconds.setRange(1, 36000)
        self.leak_seconds.setValue(60)
        self.leak_run = QPushButton()
        self.leak_run.setProperty("primary", True)
        self.leak_run.clicked.connect(self.run_leak_down)
        lform = QFormLayout()
        self.leak_variant_label = QLabel()
        self.leak_start_label = QLabel()
        self.leak_end_label = QLabel()
        self.leak_seconds_label = QLabel()
        lform.addRow(self.leak_variant_label, self.leak_variant)
        lform.addRow(self.leak_start_label, self.leak_start)
        lform.addRow(self.leak_end_label, self.leak_end)
        lform.addRow(self.leak_seconds_label, self.leak_seconds)
        lk.addLayout(lform)
        lk.addWidget(self.leak_run)
        outer.addWidget(self.leak_card)

        # Observations (compressor / air dryer / reservoir).
        self.obs_card = QFrame()
        self.obs_card.setObjectName("glassCard")
        ob = QHBoxLayout(self.obs_card)
        self.obs_type = QComboBox()
        for proc in (ProcedureType.COMPRESSOR, ProcedureType.AIR_DRYER, ProcedureType.RESERVOIR):
            self.obs_type.addItem("", proc.value)
        self.obs_note = QLineEdit()
        self.obs_record = QPushButton()
        self.obs_record.clicked.connect(self.record_observation)
        ob.addWidget(self.obs_type)
        ob.addWidget(self.obs_note, 1)
        ob.addWidget(self.obs_record)
        outer.addWidget(self.obs_card)

        # Brake records.
        self.records_card = QFrame()
        self.records_card.setObjectName("glassCard")
        rc = QVBoxLayout(self.records_card)
        self.records_heading = QLabel()
        self.records_heading.setObjectName("secondary")
        rc.addWidget(self.records_heading)
        self.rec_axle = QSpinBox()
        self.rec_axle.setRange(1, 9)
        self.rec_side = QComboBox()
        self.rec_side.addItem("", Side.LEFT.value)
        self.rec_side.addItem("", Side.RIGHT.value)
        self.rec_chamber = QComboBox()
        for key, chamber in self.service.limits.chambers.items():
            self.rec_chamber.addItem(chamber.label, key)
        self.rec_stroke = QDoubleSpinBox()
        self.rec_stroke.setRange(0.0, 200.0)
        self.rec_stroke.setDecimals(1)
        self.rec_slack = QComboBox()
        self.rec_slack.addItem("", SlackType.AUTOMATIC.value)
        self.rec_slack.addItem("", SlackType.MANUAL.value)
        self.rec_free = QDoubleSpinBox()
        self.rec_free.setRange(0.0, 200.0)
        self.rec_free.setDecimals(1)
        self.rec_add = QPushButton()
        self.rec_add.clicked.connect(self.add_wheel_record)
        rec_row = QHBoxLayout()
        for w in (self.rec_axle, self.rec_side, self.rec_chamber, self.rec_stroke, self.rec_slack, self.rec_free,
                  self.rec_add):
            rec_row.addWidget(w)
        rc.addLayout(rec_row)
        self.records_table = QTableWidget(0, 5)
        self.records_table.verticalHeader().setVisible(False)
        self.records_table.horizontalHeader().setStretchLastSection(True)
        rc.addWidget(self.records_table)
        outer.addWidget(self.records_card)

        # Cross-links.
        self.wheel_speed_button = QPushButton()
        self.wheel_speed_button.clicked.connect(lambda: self._open_wheel_speed_test())
        self.ebs_button = QPushButton()
        self.ebs_button.clicked.connect(lambda: self._open_ebs_faults())
        links = QHBoxLayout()
        links.addWidget(self.wheel_speed_button)
        links.addWidget(self.ebs_button)
        links.addStretch(1)
        outer.addLayout(links)

        self.result_label = QLabel()
        self.result_label.setWordWrap(True)
        self.result_label.setTextFormat(Qt.TextFormat.RichText)
        outer.addWidget(self.result_label)

    # --- unit helpers ---

    @property
    def unit(self) -> PressureUnit:
        return self._settings().pressure_unit

    def _kpa(self, spin: QDoubleSpinBox) -> float:
        return to_kpa(spin.value(), self.unit)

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
        index = self.session_combo.findData(current if current is not None else self.session_id)
        self.session_combo.setCurrentIndex(max(0, index))
        self.session_combo.blockSignals(False)
        self.session_id = self.session_combo.currentData()
        self._refresh_gate()
        self._fill_records()

    def set_session(self, session_id: int | None) -> None:
        index = self.session_combo.findData(session_id)
        if index >= 0:
            self.session_combo.setCurrentIndex(index)

    def _session_picked(self) -> None:
        self.session_id = self.session_combo.currentData()
        self._refresh_gate()
        self._fill_records()

    # --- build-up ---

    def _start_build_up(self) -> None:
        self._stopwatch.start()
        self._marks = []
        self._update_marks_label()

    def _add_mark(self) -> None:
        if not self._stopwatch.running:
            return
        live = self.service.pressure_kpa(1)
        kpa = live if live is not None else self._kpa(self.bu_pressure)
        self._marks.append((round(self._stopwatch.elapsed, 1), kpa))
        self._update_marks_label()

    def add_mark_manual(self, elapsed_s: float, pressure_kpa: float) -> None:
        """Headless helper for tests and scripted entry."""
        self._marks.append((elapsed_s, pressure_kpa))
        self._update_marks_label()

    def _reset_build_up(self) -> None:
        self._marks = []
        self._update_marks_label()

    def _update_marks_label(self) -> None:
        self.bu_marks_label.setText(tr("air_brake.marks", count=len(self._marks)))

    def run_build_up(self):
        if self.session_id is None or not self._marks:
            return None
        return self._run(lambda: self.service.run_build_up(
            self.session_id, list(self._marks), unit=self.unit, language=current_language()))

    def run_leak_down(self):
        if self.session_id is None:
            return None
        return self._run(lambda: self.service.run_leak_down(
            self.session_id, applied=bool(self.leak_variant.currentData()), start_kpa=self._kpa(self.leak_start),
            end_kpa=self._kpa(self.leak_end), seconds=float(self.leak_seconds.value()), unit=self.unit,
            language=current_language()))

    def record_observation(self):
        if self.session_id is None:
            return None
        proc = ProcedureType(self.obs_type.currentData())
        return self._run(lambda: self.service.record_observation(self.session_id, proc, self.obs_note.text()))

    def add_wheel_record(self):
        if self.session_id is None:
            return None
        stroke = self.rec_stroke.value() or None
        free = self.rec_free.value() or None
        try:
            record = self.service.add_wheel_record(
                self.session_id, axle=self.rec_axle.value(), side=Side(self.rec_side.currentData()),
                chamber_type=self.rec_chamber.currentData(), stroke_mm=stroke,
                slack_type=SlackType(self.rec_slack.currentData()), free_stroke_mm=free)
        except AirBrakeError as exc:
            self.inform(tr("tab.air_brake"), str(exc))
            return None
        self._fill_records()
        self._show_result(record.result, tr("air_brake.record_saved"))
        return record

    def _run(self, call):
        try:
            result = call()
        except AirBrakeError as exc:
            self.inform(tr("tab.air_brake"), str(exc))
            return None
        self._show_result(result.result, result.summary)
        self._fill_records()
        return result

    def _show_result(self, result: str, summary: str) -> None:
        color = RESULT_COLORS.get(result, "#8a929c")
        label = tr(f"test.outcome.{result}") if result in ("pass", "fail", "inconclusive") else tr("air_brake.recorded")
        self.result_label.setText(
            f"<b style='color:{color}'>{label}</b> — {summary}")

    def _fill_records(self) -> None:
        records = self.service.wheel_records(self.session_id) if self.session_id is not None else []
        self.records_table.setRowCount(len(records))
        for row, rec in enumerate(records):
            chamber = self.service.limits.chamber(rec.chamber_type)
            values = (
                tr("air_brake.position", axle=rec.axle, side=tr(f"air_brake.side.{rec.side.value}")),
                chamber.label if chamber else rec.chamber_type,
                "—" if rec.stroke_mm is None else f"{rec.stroke_mm:g} mm",
                "—" if rec.free_stroke_mm is None else f"{rec.free_stroke_mm:g} mm",
                tr(f"test.outcome.{rec.result}") if rec.result in ("pass", "fail", "inconclusive") else rec.result,
            )
            for column, text in enumerate(values):
                self.records_table.setItem(row, column, QTableWidgetItem(text))

    # --- timer tick ---

    def _tick(self) -> None:
        if self.gate_open:
            self._refresh_gate()
        c1 = self.service.pressure_kpa(1)
        c2 = self.service.pressure_kpa(2)
        unit = self.unit

        def fmt(value):
            return "—" if value is None else f"{from_kpa(value, unit):.1f} {unit.value}"
        text = tr("air_brake.live_pressure", c1=fmt(c1), c2=fmt(c2))
        self.live_pressure.setText(text)
        if self._stopwatch.running and (live := self.service.pressure_kpa(1)) is not None:
            self.bu_pressure.setValue(from_kpa(live, unit))

    def retranslate_ui(self) -> None:
        self.intro.setText(tr("air_brake.intro"))
        self.session_label.setText(tr("session.label"))
        self.warning.setText(tr("air_brake.warning"))
        self.safety_heading.setText(tr("air_brake.safety_heading"))
        for check in self.checks:
            check.setText(tr(check.property("item_key")))
        self.confirm_button.setText(tr("air_brake.confirm"))
        self.build_up_heading.setText(tr("air_brake.build_up_heading"))
        self.bu_start.setText(tr("air_brake.build_up_start"))
        self.bu_mark.setText(tr("air_brake.build_up_mark"))
        self.bu_run.setText(tr("air_brake.build_up_run"))
        self.bu_reset.setText(tr("air_brake.build_up_reset"))
        self.bu_pressure.setSuffix(" " + self.unit.value)
        self.leak_heading.setText(tr("air_brake.leak_down_heading"))
        self.leak_variant.setItemText(0, tr("air_brake.leak_variant.released"))
        self.leak_variant.setItemText(1, tr("air_brake.leak_variant.applied"))
        self.leak_variant_label.setText(tr("air_brake.leak_variant_label"))
        self.leak_start_label.setText(tr("air_brake.leak_start"))
        self.leak_end_label.setText(tr("air_brake.leak_end"))
        self.leak_seconds_label.setText(tr("air_brake.leak_seconds"))
        for spin in (self.leak_start, self.leak_end):
            spin.setSuffix(" " + self.unit.value)
        self.leak_run.setText(tr("air_brake.leak_down_run"))
        for index, proc in enumerate((ProcedureType.COMPRESSOR, ProcedureType.AIR_DRYER, ProcedureType.RESERVOIR)):
            self.obs_type.setItemText(index, tr(f"air_brake.obs.{proc.value}"))
        self.obs_note.setPlaceholderText(tr("air_brake.obs_note"))
        self.obs_record.setText(tr("air_brake.obs_record"))
        self.records_heading.setText(tr("air_brake.records_heading"))
        self.rec_side.setItemText(0, tr("air_brake.side.left"))
        self.rec_side.setItemText(1, tr("air_brake.side.right"))
        self.rec_slack.setItemText(0, tr("air_brake.slack.automatic"))
        self.rec_slack.setItemText(1, tr("air_brake.slack.manual"))
        self.rec_stroke.setSuffix(" mm")
        self.rec_free.setSuffix(" mm")
        self.rec_add.setText(tr("air_brake.add_record"))
        self.records_table.setHorizontalHeaderLabels([
            tr("air_brake.col.position"), tr("air_brake.col.chamber"), tr("air_brake.col.stroke"),
            tr("air_brake.col.free_stroke"), tr("air_brake.col.result")])
        self.wheel_speed_button.setText(tr("air_brake.wheel_speed_test"))
        self.ebs_button.setText(tr("air_brake.review_ebs"))
        self._update_marks_label()
        self._refresh_gate()
        self._fill_records()
