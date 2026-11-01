""""Connector Test" screen (stage 03): live status of the physical link and three guided, passive tests —
CAN presence (10 s), CAN High/Low verification (six confirmed steps) and the battery-voltage check (D19)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.communication.connectors.validation import Severity
from app.communication.interface import BusState
from app.gui.connector_texts import OK_COLOR, SEVERITY_COLORS, bitrate_text, cable_name, connector_name
from app.gui.tabs.network_panel import address_text, ecu_name
from app.i18n import tr
from app.services.connection import ConnectionManager
from app.services.connector_tests import (
    HIGH_LOW_STEPS,
    PRESENCE_TEST_DURATION_S,
    CanPresenceTest,
    PresenceResult,
    VoltageAssessment,
    VoltageMonitor,
    record_high_low_verification,
    record_voltage_check,
)

REFRESH_MS = 500
STATUS_KEYS = (
    "connector", "cable", "interface", "bitrate", "bus_state", "frames", "error_frames", "bus_off", "last_frame",
    "source_addresses", "ecu_names", "active_dtcs", "voltage",
)


def presence_html(result: PresenceResult) -> str:
    stats = result.stats
    color = OK_COLOR if result.passed else SEVERITY_COLORS[Severity.WARNING]
    lines = [
        f"<b>{tr('verdict.label')}</b> <span style='color:{color}'><b>{tr(f'verdict.{result.verdict.value}')}</b>"
        f"</span> — {tr(f'verdict.{result.verdict.value}.help')}",
        tr("presence.stats", frames=stats.total_frames, fps=f"{stats.frames_per_second:.1f}",
           ids=stats.unique_ids, sas=stats.unique_source_addresses, errors=stats.error_frames),
    ]
    if result.causes:
        lines.append(f"<b>{tr('guidance.title')}</b>")
        lines.extend(f"{n}. <b>{tr(f'guidance.{c.value}')}</b> — {tr(f'guidance.{c.value}.check')}"
                     for n, c in enumerate(result.causes, start=1))
    return "<br>".join(lines)


def voltage_html(assessment: VoltageAssessment) -> str:
    if assessment.latest is None:
        return tr("voltage.no_reading")
    lines = [tr("voltage.reading", value=f"{assessment.latest:.1f}", minimum=f"{assessment.minimum:.1f}",
                maximum=f"{assessment.maximum:.1f}")]
    if assessment.codes:
        lines.extend(f"<span style='color:{SEVERITY_COLORS[Severity.WARNING]}'><b>{tr(f'safety.{code}')}</b></span>"
                     for code in assessment.codes)
    else:
        lines.append(f"<span style='color:{OK_COLOR}'>{tr('voltage.in_range')}</span>")
    lines.append(f"<i>{tr('voltage.multimeter_note')}</i>")
    return "<br>".join(lines)


class ConnectorTestPage(QWidget):
    def __init__(
        self,
        manager: ConnectionManager,
        voltage_monitor: Callable[[], VoltageMonitor | None],
        presence_duration_s: float = PRESENCE_TEST_DURATION_S,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.manager = manager
        self._voltage_monitor = voltage_monitor
        self.presence_duration_s = presence_duration_s
        self.presence_test: CanPresenceTest | None = None
        self.last_presence: PresenceResult | None = None

        # --- status grid ---
        self.status_box = QGroupBox()
        grid = QGridLayout(self.status_box)
        self._names: dict[str, QLabel] = {}
        self.values: dict[str, QLabel] = {}
        for index, key in enumerate(STATUS_KEYS):
            name, value = QLabel(), QLabel(tr("value.none"))
            name.setObjectName("statusName")
            value.setObjectName("statusValue")
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            row, column = divmod(index, 2)
            grid.addWidget(name, row, column * 2)
            grid.addWidget(value, row, column * 2 + 1)
            self._names[key], self.values[key] = name, value
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

        # --- CAN presence test ---
        self.presence_box = QGroupBox()
        self.presence_steps = QLabel()
        self.presence_steps.setWordWrap(True)
        self.presence_button = QPushButton()
        self.presence_button.clicked.connect(self.start_presence_test)
        self.presence_progress = QProgressBar()
        self.presence_progress.setRange(0, 100)
        self.presence_result = QLabel()
        self.presence_result.setWordWrap(True)
        self.presence_result.setTextFormat(Qt.TextFormat.RichText)
        presence = QVBoxLayout(self.presence_box)
        presence.addWidget(self.presence_steps)
        row = QHBoxLayout()
        row.addWidget(self.presence_button)
        row.addWidget(self.presence_progress, 1)
        presence.addLayout(row)
        presence.addWidget(self.presence_result)

        # --- CAN High/Low verification ---
        self.high_low_box = QGroupBox()
        self.high_low_warning = QLabel()
        self.high_low_warning.setWordWrap(True)
        self.high_low_warning.setStyleSheet(f"color:{SEVERITY_COLORS[Severity.DANGER]};font-weight:bold;")
        self.high_low_checks: dict[str, QCheckBox] = {step: QCheckBox() for step in HIGH_LOW_STEPS}
        self.high_low_button = QPushButton()
        self.high_low_button.clicked.connect(self.record_high_low)
        self.high_low_result = QLabel()
        self.high_low_result.setWordWrap(True)
        high_low = QVBoxLayout(self.high_low_box)
        high_low.addWidget(self.high_low_warning)
        for check in self.high_low_checks.values():
            high_low.addWidget(check)
        high_low.addWidget(self.high_low_button)
        high_low.addWidget(self.high_low_result)

        # --- battery voltage ---
        self.voltage_box = QGroupBox()
        self.voltage_button = QPushButton()
        self.voltage_button.clicked.connect(self.run_voltage_check)
        self.voltage_result = QLabel()
        self.voltage_result.setWordWrap(True)
        self.voltage_result.setTextFormat(Qt.TextFormat.RichText)
        voltage = QVBoxLayout(self.voltage_box)
        voltage.addWidget(self.voltage_button)
        voltage.addWidget(self.voltage_result)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.addWidget(self.status_box)
        layout.addWidget(self.presence_box)
        layout.addWidget(self.high_low_box)
        layout.addWidget(self.voltage_box)
        layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.retranslate_ui()

    # --- live status ---

    def refresh(self) -> None:
        manager = self.manager
        values = self.values
        connected = manager.is_connected and manager.listener is not None and manager.info is not None
        setup = manager.setup
        values["connector"].setText(connector_name(setup.connector) if setup else tr("value.none"))
        values["cable"].setText(cable_name(setup.cable) if setup else tr("value.none"))
        if not connected:
            for key in STATUS_KEYS[2:]:
                values[key].setText(tr("value.none"))
            values["interface"].setText(tr("connector_test.not_connected"))
        else:
            assert manager.listener is not None and manager.info is not None
            stats = manager.listener.statistics()
            values["interface"].setText(tr("connector_test.interface_ok", name=manager.info.interface_name))
            values["bitrate"].setText(bitrate_text(manager.info.bitrate))
            values["bus_state"].setText(tr(f"bus_state.{stats.bus_state.value}"))
            values["frames"].setText(str(stats.total_frames - stats.error_frames))
            values["error_frames"].setText(str(stats.error_frames))
            values["bus_off"].setText(tr("value.yes") if stats.bus_state is BusState.BUS_OFF else tr("value.no"))
            last = stats.last_frame
            values["last_frame"].setText(f"{last.id_text}  {last.data_text}" if last and not last.is_error_frame
                                         else tr("frames.type.error") if last else tr("value.none"))
            ecus = manager.discovery.snapshot() if manager.discovery else []
            separator = ", "
            values["source_addresses"].setText(separator.join(address_text(e.source_address) for e in ecus)
                                               or tr("value.none"))
            values["ecu_names"].setText(separator.join(ecu_name(e) for e in ecus) or tr("value.none"))
            values["active_dtcs"].setText(str(sum(len(e.dm1.dtcs) for e in ecus if e.dm1)))
            monitor = self._voltage_monitor()
            assessment = monitor.assessment() if monitor else None
            values["voltage"].setText(
                tr("voltage.value", value=f"{assessment.latest:.1f}") if assessment and assessment.latest is not None
                else tr("voltage.not_supported") if monitor is None else tr("value.none")
            )
        self._update_buttons()
        test = self.presence_test
        if test is not None:
            self.presence_progress.setValue(int(test.progress * 100))
            if test.done:
                self.finish_presence_test()

    def _update_buttons(self) -> None:
        connected = self.manager.is_connected
        self.presence_button.setEnabled(connected and self.presence_test is None)
        self.voltage_button.setEnabled(connected and self._voltage_monitor() is not None)

    # --- tests ---

    def start_presence_test(self) -> None:
        if not self.manager.is_connected or self.presence_test is not None:
            return
        self.presence_test = CanPresenceTest(self.manager, self.presence_duration_s)
        self.presence_test.start()
        self.presence_result.setText(tr("presence.running", seconds=f"{self.presence_duration_s:.0f}"))
        self.presence_progress.setValue(0)
        self._update_buttons()

    def finish_presence_test(self) -> PresenceResult | None:
        test, self.presence_test = self.presence_test, None
        if test is None:
            return None
        result = test.finish()
        self.last_presence = result
        self.presence_progress.setValue(100)
        self.presence_result.setText(presence_html(result))
        self._update_buttons()
        return result

    def cancel_tests(self) -> None:
        """Called before disconnecting."""
        if self.presence_test is not None:
            self.finish_presence_test()

    def record_high_low(self) -> bool:
        answers = {step: check.isChecked() for step, check in self.high_low_checks.items()}
        profile_id = self.manager.setup.profile_id if self.manager.setup else None
        passed = record_high_low_verification(self.manager, answers, profile_id)
        self.high_low_result.setText(tr("high_low.passed") if passed else tr("high_low.incomplete"))
        return passed

    def run_voltage_check(self) -> VoltageAssessment | None:
        monitor = self._voltage_monitor()
        if monitor is None:
            return None
        monitor.sample_once()
        assessment = monitor.assessment()
        record_voltage_check(self.manager, assessment)
        self.voltage_result.setText(voltage_html(assessment))
        return assessment

    def retranslate_ui(self) -> None:
        self.status_box.setTitle(tr("connector_test.status_box"))
        for key, label in self._names.items():
            label.setText(tr(f"connector_test.{key}"))
        self.presence_box.setTitle(tr("presence.title"))
        self.presence_steps.setText(tr("presence.steps"))
        self.presence_button.setText(tr("presence.start", seconds=f"{self.presence_duration_s:.0f}"))
        if self.last_presence is not None:
            self.presence_result.setText(presence_html(self.last_presence))
        self.high_low_box.setTitle(tr("high_low.title"))
        self.high_low_warning.setText(tr("high_low.warning"))
        for step, check in self.high_low_checks.items():
            check.setText(tr(f"high_low.step.{step}"))
        self.high_low_button.setText(tr("high_low.record"))
        self.voltage_box.setTitle(tr("voltage.title"))
        self.voltage_button.setText(tr("voltage.check"))
        if not self.voltage_result.text():
            self.voltage_result.setText(f"<i>{tr('voltage.multimeter_note')}</i>")
        self.refresh()
