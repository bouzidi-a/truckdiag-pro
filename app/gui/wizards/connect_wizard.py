""""Connect to Truck" wizard (stage 03).

Steps: (1) connector, (2) interface, (3) adapter cable with live validation, (4) CAN channel, (5) bitrate with
passive auto-detect, (6) pre-connection checklist, (7) passive connection tests, (8) save as profile.

The wizard never transmits and never enables read requests: it always ends in LISTEN-ONLY (owner decision D9).
Every choice, acknowledgement and the checklist are audited.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, replace

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from app.communication.connectors.cable import AdapterCable
from app.communication.connectors.model import DiagnosticConnector
from app.communication.connectors.validation import CableReport, Severity, validate_cable
from app.communication.interface import (
    DEFAULT_BITRATE,
    DEFAULT_CHANNEL,
    SECONDARY_CHANNEL,
    SUPPORTED_BITRATES,
    HardwareInterface,
    InterfaceCapabilities,
)
from app.gui.connector_texts import (
    OK_COLOR,
    SEVERITY_COLORS,
    bitrate_text,
    connector_name,
    connector_summary,
)
from app.gui.widgets.cable_mapping_table import CableMappingTable, preset_label, report_summary_html
from app.gui.widgets.checklist import PreConnectionChecklist
from app.i18n import tr
from app.services.audit import AuditCategory, AuditService
from app.services.connection import ConnectionManager, ConnectionSetup
from app.services.connection_profiles import ConnectionProfiles, ConnectorCatalog, ProfileData
from app.services.connector_tests import (
    AUTODETECT_LISTEN_S,
    CONNECTION_CHECK_DURATION_S,
    AutoDetectResult,
    CheckItem,
    ConnectionCheckResult,
    ConnectionChecks,
    autodetect_bitrate,
)

# Interfaces listed in step 2. Only registered ones can be chosen; the others are shown with their status.
UNSUPPORTED_INTERFACES = ("custom", "bluetooth", "wifi")
CUSTOM_CHANNEL = "custom"


@dataclass(frozen=True)
class ConnectionRequest:
    interface_key: str
    bitrate: int
    channel: str
    setup: ConnectionSetup
    device: str | None = None  # stage 07: real adapter channel, e.g. "PCAN_USBBUS1"


class ConnectWizard(QWizard):
    def __init__(
        self,
        manager: ConnectionManager,
        catalog: ConnectorCatalog,
        profiles: ConnectionProfiles,
        connect: Callable[[ConnectionRequest], bool],
        disconnect: Callable[[], None],
        *,
        connector_id: str | None = None,
        cable_id: str | None = None,
        interface_key: str | None = None,
        check_duration_s: float = CONNECTION_CHECK_DURATION_S,
        autodetect_listen_s: float = AUTODETECT_LISTEN_S,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.manager = manager
        self.audit: AuditService = manager.audit
        self.catalog = catalog
        self.profiles = profiles
        self._connect = connect
        self._disconnect = disconnect
        self.check_duration_s = check_duration_s
        self.autodetect_listen_s = autodetect_listen_s
        self.connected_by_wizard = False
        self.saved_profile: ProfileData | None = None
        self.check_result: ConnectionCheckResult | None = None

        # choices
        self.connector: DiagnosticConnector | None = None
        self.interface_key: str | None = interface_key
        self.device: str | None = None
        self.cable: AdapterCable | None = None
        self.channel = DEFAULT_CHANNEL
        self.bitrate = DEFAULT_BITRATE
        self._initial_connector, self._initial_cable = connector_id, cable_id

        self.setWindowTitle(tr("wizard.title"))
        self.setWizardStyle(QWizard.WizardStyle.ClassicStyle)
        self.setOption(QWizard.WizardOption.NoBackButtonOnStartPage, True)
        self.connector_page = ConnectorPage(self)
        self.interface_page = InterfacePage(self)
        self.cable_page = CablePage(self)
        self.channel_page = ChannelPage(self)
        self.bitrate_page = BitratePage(self)
        self.checklist_page = ChecklistPage(self)
        self.tests_page = TestsPage(self)
        self.save_page = SavePage(self)
        for page in (self.connector_page, self.interface_page, self.cable_page, self.channel_page, self.bitrate_page,
                     self.checklist_page, self.tests_page, self.save_page):
            self.addPage(page)
        for button in (QWizard.WizardButton.NextButton, QWizard.WizardButton.FinishButton):
            self.button(button).setProperty("primary", True)  # Liquid Glass accent button
        self.setButtonText(QWizard.WizardButton.NextButton, tr("wizard.next"))
        self.setButtonText(QWizard.WizardButton.BackButton, tr("wizard.back"))
        self.setButtonText(QWizard.WizardButton.FinishButton, tr("wizard.finish"))
        self.setButtonText(QWizard.WizardButton.CancelButton, tr("wizard.cancel"))
        self.resize(820, 640)
        self.audit.record(AuditCategory.USER_ACTION, "wizard_started", {})

    # --- helpers shared by the pages ---

    def capabilities(self) -> InterfaceCapabilities | None:
        if self.interface_key is None:
            return None
        probe: HardwareInterface = self.manager.registry.get(self.interface_key).factory()
        return probe.capabilities

    def report(self, channel: str | None = None) -> CableReport | None:
        if self.cable is None or self.connector is None:
            return None
        capabilities = self.capabilities()
        return validate_cable(
            self.cable,
            self.connector,
            channel or self.channel,
            interface_accepts_24v=bool(capabilities and capabilities.accepts_24v_supply),
        )

    def request(self) -> ConnectionRequest:
        assert self.connector is not None and self.cable is not None and self.interface_key is not None
        setup = ConnectionSetup(self.connector, self.cable)
        if self._visible_oem_acknowledgement_checked():
            setup = setup.with_oem_pin_acknowledgement()
        return ConnectionRequest(self.interface_key, self.bitrate, self.channel, setup, self.device)

    def _visible_oem_acknowledgement_checked(self) -> bool:
        """Only a checked acknowledgement currently presented by the wizard is proof."""
        return any(
            not checkbox.isHidden() and checkbox.isChecked()
            for checkbox in (self.cable_page.ack, self.channel_page.ack)
        )

    def connect_now(self) -> bool:
        ok = self._connect(self.request())
        self.connected_by_wizard = ok
        return ok

    def disconnect_now(self) -> None:
        if self.connected_by_wizard:
            self._disconnect()
            self.connected_by_wizard = False

    def choose(self, what: str, value: object) -> None:
        self.audit.record(AuditCategory.USER_ACTION, f"wizard_{what}_selected", {what: value})

    def accept(self) -> None:
        self.audit.record(
            AuditCategory.USER_ACTION,
            "wizard_finished",
            {
                "connected": self.manager.is_connected,
                "transmit_level": self.manager.guard.level.value,
                "profile_id": self.saved_profile.id if self.saved_profile else None,
            },
        )
        super().accept()

    def reject(self) -> None:
        self.tests_page.stop()
        self.bitrate_page.cancel_autodetect()
        self.disconnect_now()
        self.audit.record(AuditCategory.USER_ACTION, "wizard_cancelled", {})
        super().reject()


class _Page(QWizardPage):
    def __init__(self, wizard: ConnectWizard, key: str) -> None:
        super().__init__()
        self.w = wizard
        self.setTitle(tr(f"wizard.{key}.title"))
        self.setSubTitle(tr(f"wizard.{key}.subtitle"))
        self.box = QVBoxLayout(self)


class ConnectorPage(_Page):
    def __init__(self, wizard: ConnectWizard) -> None:
        super().__init__(wizard, "connector")
        self.list = QListWidget()
        self.details = QLabel()
        self.details.setWordWrap(True)
        for connector in wizard.catalog.connectors():
            label = connector_name(connector)
            if not connector.is_supported:
                label = tr("wizard.connector.not_supported", name=label)
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, connector.connector_id)
            self.list.addItem(item)
            if connector.connector_id == wizard._initial_connector:
                self.list.setCurrentItem(item)
        if self.list.currentItem() is None:
            self.list.setCurrentRow(0)
        self.list.currentItemChanged.connect(self._changed)
        self.box.addWidget(self.list, 1)
        self.box.addWidget(self.details)
        self._changed()

    def _changed(self) -> None:
        item = self.list.currentItem()
        self.w.connector = self.w.catalog.connector(item.data(Qt.ItemDataRole.UserRole)) if item else None
        connector = self.w.connector
        if connector is None:
            self.details.clear()
        elif connector.is_supported:
            self.details.setText(connector_summary(connector))
        else:
            self.details.setText(
                f"<span style='color:{SEVERITY_COLORS[Severity.WARNING]}'>{tr('wizard.connector.not_supported_help')}</span>"
            )
        self.completeChanged.emit()

    def isComplete(self) -> bool:  # noqa: N802 (Qt API)
        return self.w.connector is not None and self.w.connector.is_supported

    def validatePage(self) -> bool:  # noqa: N802
        assert self.w.connector is not None
        self.w.choose("connector", self.w.connector.connector_id)
        self.w.bitrate = self.w.connector.typical_bitrate or DEFAULT_BITRATE
        return True


class InterfacePage(_Page):
    """Simulator, then every real adapter backend with what was found on this PC (stage 07)."""

    def __init__(self, wizard: ConnectWizard) -> None:
        super().__init__(wizard, "interface")
        self.list = QListWidget()
        self.refresh_button = QPushButton(tr("wizard.interface.refresh"))
        self.refresh_button.clicked.connect(self.fill)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.list.currentItemChanged.connect(lambda *_: self._changed())
        self.box.addWidget(self.list, 1)
        self.box.addWidget(self.note)
        self.box.addWidget(self.refresh_button)
        self.fill()

    def fill(self) -> None:
        self.list.clear()
        registry = self.w.manager.registry
        keys = {t.key for t in registry.available()}
        for interface_type in registry.available():
            if interface_type.is_simulation:
                self._item(tr("wizard.interface.simulation"), (interface_type.key, None))
        for status in self.w.manager.detector.all():
            if status.backend not in keys:
                continue
            name = registry.get(status.backend).display_name
            hardware = registry.get(status.backend).factory().capabilities.supports_listen_only
            if status.devices and not hardware:
                # Owner decision 2026-11-10: real adapters without hardware listen-only are not allowed.
                for device in status.devices:
                    self._disabled(tr("wizard.interface.refused_no_hw", name=device.label))
            elif status.devices:
                for device in status.devices:
                    self._item(f"{device.label} — {tr('wizard.interface.hw_listen_only')}",
                               (status.backend, device.device))
            else:
                reason = status.reason.value if status.reason else "no_device"
                self._disabled(tr("wizard.interface.unavailable", name=name, reason=tr(f"detect.{reason}")))
        for key in UNSUPPORTED_INTERFACES:
            self._disabled(tr("wizard.interface.unsupported", name=tr(f"interface_type.{key}")))
        for index in range(self.list.count()):
            data = self.list.item(index).data(Qt.ItemDataRole.UserRole)
            if data is not None and data[0] == self.w.interface_key:
                self.list.setCurrentRow(index)
                break
        else:
            self.list.setCurrentRow(0)
        self._changed()

    def _item(self, text: str, data: tuple[str, str | None]) -> None:
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, data)
        self.list.addItem(item)

    def _disabled(self, text: str) -> None:
        item = QListWidgetItem(text)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        self.list.addItem(item)

    def selection(self) -> tuple[str, str | None] | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _changed(self) -> None:
        selection = self.selection()
        if selection is None or self.w.manager.registry.get(selection[0]).is_simulation:
            self.note.setText(tr("wizard.interface.setup_hint"))
        else:
            hardware = self.w.manager.registry.get(selection[0]).factory().capabilities.supports_listen_only
            self.note.setText(tr("wizard.interface.hw_note") if hardware else tr("wizard.interface.guard_note"))
        self.completeChanged.emit()

    def isComplete(self) -> bool:  # noqa: N802 (Qt API)
        return self.selection() is not None

    def validatePage(self) -> bool:  # noqa: N802
        selection = self.selection()
        assert selection is not None
        self.w.interface_key, self.w.device = selection
        self.w.choose("interface", self.w.interface_key)
        if self.w.device:
            self.w.choose("device", self.w.device)
        return True


class CablePage(_Page):
    def __init__(self, wizard: ConnectWizard) -> None:
        super().__init__(wizard, "cable")
        self.combo = QComboBox()
        self.combo.currentIndexChanged.connect(self._changed)
        self.mapping = CableMappingTable()
        self.ack = QCheckBox(tr("wizard.ack_oem"))
        self.ack.toggled.connect(self._acknowledged)
        self.box.addWidget(self.combo)
        self.box.addWidget(self.mapping, 1)
        self.box.addWidget(self.ack)

    def initializePage(self) -> None:  # noqa: N802 (Qt API)
        assert self.w.connector is not None
        self.combo.blockSignals(True)
        self.combo.clear()
        for cable in self.w.catalog.cables(self.w.connector.connector_id):
            self.combo.addItem(preset_label(cable), cable.cable_id)
        index = self.combo.findData(self.w._initial_cable) if self.w._initial_cable else 0
        self.combo.setCurrentIndex(max(index, 0))
        self.combo.blockSignals(False)
        self._changed()

    def _changed(self) -> None:
        cable_id = self.combo.currentData()
        self.w.cable = self.w.catalog.cable(cable_id) if cable_id else None
        report = self.w.report(DEFAULT_CHANNEL)
        self.mapping.show_cable(self.w.cable, self.w.connector, report)
        self.ack.setChecked(False)
        self.ack.setVisible(bool(report and report.requires_acknowledgement))
        self.completeChanged.emit()

    def _acknowledged(self, checked: bool) -> None:
        if checked and self.w.cable is not None:
            self.w.audit.record(AuditCategory.USER_ACTION, "warning_acknowledged",
                                {"code": "oem_pin_used", "cable_id": self.w.cable.cable_id})
        self.completeChanged.emit()

    def isComplete(self) -> bool:  # noqa: N802 (Qt API)
        report = self.w.report(DEFAULT_CHANNEL)
        if report is None or report.has_danger:
            return False
        return not report.requires_acknowledgement or self.ack.isChecked()

    def validatePage(self) -> bool:  # noqa: N802
        assert self.w.cable is not None
        report = self.w.report(DEFAULT_CHANNEL)
        self.w.choose("cable", self.w.cable.cable_id)
        self.w.audit.record(AuditCategory.CONNECTION, "cable_validated",
                            {"cable_id": self.w.cable.cable_id, "valid_can1": report.valid if report else None,
                             "findings": [f.code for f in report.findings] if report else []})
        return True


class ChannelPage(_Page):
    def __init__(self, wizard: ConnectWizard) -> None:
        super().__init__(wizard, "channel")
        self.group = QButtonGroup(self)
        self.can1 = QRadioButton(tr("wizard.channel.can1"))
        self.can2 = QRadioButton(tr("wizard.channel.can2"))
        self.custom = QRadioButton(tr("wizard.channel.custom"))
        self.custom_edit = QLineEdit()
        self.custom_edit.setPlaceholderText(tr("wizard.channel.custom_placeholder"))
        for button in (self.can1, self.can2, self.custom):
            self.group.addButton(button)
            self.box.addWidget(button)
            button.toggled.connect(self._changed)
        self.box.addWidget(self.custom_edit)
        self.custom_edit.textChanged.connect(self._changed)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.RichText)
        self.ack = QCheckBox(tr("wizard.ack_oem"))
        self.ack.toggled.connect(self._acknowledged)
        self.box.addWidget(self.status)
        self.box.addWidget(self.ack)
        self.box.addStretch(1)
        self.can1.setChecked(True)

    def selected_channel(self) -> str:
        if self.can2.isChecked():
            return SECONDARY_CHANNEL
        if self.custom.isChecked():
            return self.custom_edit.text().strip()
        return DEFAULT_CHANNEL

    def initializePage(self) -> None:  # noqa: N802 (Qt API)
        self._changed()

    def _changed(self) -> None:
        channel = self.selected_channel()
        capabilities = self.w.capabilities()
        if not channel:
            self.status.setText(tr("wizard.channel.enter_name"))
        elif capabilities is not None and channel not in capabilities.channels:
            self.status.setText(f"<span style='color:{SEVERITY_COLORS[Severity.DANGER]}'>"
                                f"{tr('wizard.channel.not_available', channel=channel)}</span>")
        else:
            report = self.w.report(channel)
            self.status.setText(report_summary_html(report) if report else "")
        report = self.w.report(channel) if channel else None
        self.ack.setChecked(False)
        self.ack.setVisible(bool(report and report.requires_acknowledgement))
        self.completeChanged.emit()

    def _acknowledged(self, checked: bool) -> None:
        if checked:
            self.w.audit.record(AuditCategory.USER_ACTION, "warning_acknowledged",
                                {"code": "channel_oem_defined", "channel": self.selected_channel()})
        self.completeChanged.emit()

    def isComplete(self) -> bool:  # noqa: N802 (Qt API)
        channel = self.selected_channel()
        capabilities = self.w.capabilities()
        if not channel or capabilities is None or channel not in capabilities.channels:
            return False
        report = self.w.report(channel)
        if report is None or not report.valid:
            return False
        return not report.requires_acknowledgement or self.ack.isChecked()

    def validatePage(self) -> bool:  # noqa: N802
        self.w.channel = self.selected_channel()
        self.w.audit.record(AuditCategory.CONNECTION, "channel_selected", {"channel": self.w.channel})
        return True


class BitratePage(_Page):
    def __init__(self, wizard: ConnectWizard) -> None:
        super().__init__(wizard, "bitrate")
        self.group = QButtonGroup(self)
        self.buttons: dict[int, QRadioButton] = {}
        for bitrate in SUPPORTED_BITRATES:
            button = QRadioButton(bitrate_text(bitrate))
            self.group.addButton(button)
            self.buttons[bitrate] = button
            self.box.addWidget(button)
        self.suggestion = QLabel()
        self.suggestion.setWordWrap(True)
        self.autodetect_button = QPushButton(tr("wizard.bitrate.autodetect"))
        self.autodetect_button.clicked.connect(self.start_autodetect)
        self.autodetect_status = QLabel()
        self.autodetect_status.setWordWrap(True)
        self.box.addWidget(self.suggestion)
        self.box.addWidget(self.autodetect_button)
        self.box.addWidget(self.autodetect_status)
        self.box.addStretch(1)
        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()
        self._result: AutoDetectResult | Exception | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._poll)

    def initializePage(self) -> None:  # noqa: N802 (Qt API)
        suggested = (self.w.connector.typical_bitrate if self.w.connector else None) or DEFAULT_BITRATE
        self.buttons[self.w.bitrate if self.w.bitrate in self.buttons else suggested].setChecked(True)
        self.suggestion.setText(tr("wizard.bitrate.suggested", bitrate=bitrate_text(suggested)))
        capabilities = self.w.capabilities()
        listen_only = bool(capabilities and capabilities.supports_listen_only)
        self.autodetect_button.setEnabled(listen_only and not self.w.manager.is_connected)
        status = "" if listen_only else tr("wizard.bitrate.autodetect_unavailable")
        self.autodetect_status.setText(status)

    def selected_bitrate(self) -> int:
        for bitrate, button in self.buttons.items():
            if button.isChecked():
                return bitrate
        return DEFAULT_BITRATE

    @property
    def autodetect_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start_autodetect(self) -> None:
        assert self.w.interface_key is not None and self.w.connector is not None and self.w.cable is not None
        self._cancel.clear()
        self._result = None
        setup = ConnectionSetup(self.w.connector, self.w.cable)
        if self.w._visible_oem_acknowledgement_checked():
            setup = setup.with_oem_pin_acknowledgement()
        key, channel, listen_s = self.w.interface_key, self.w.channel, self.w.autodetect_listen_s

        def run() -> None:
            try:
                self._result = autodetect_bitrate(self.w.manager, key, channel, setup, listen_s, cancel=self._cancel)
            except Exception as exc:  # shown to the user, never fatal
                self._result = exc

        self.autodetect_button.setEnabled(False)
        self.autodetect_status.setText(tr("wizard.bitrate.autodetect_running"))
        self._thread = threading.Thread(target=run, name="bitrate-autodetect", daemon=True)
        self._thread.start()
        self._timer.start()
        self.completeChanged.emit()

    def _poll(self) -> None:
        if self.autodetect_running:
            return
        self._timer.stop()
        self.autodetect_button.setEnabled(True)
        result = self._result
        if isinstance(result, Exception):
            self.autodetect_status.setText(tr("wizard.bitrate.autodetect_error", error=str(result)))
        elif result is not None and result.bitrate is not None:
            self.buttons[result.bitrate].setChecked(True)
            self.autodetect_status.setText(tr("wizard.bitrate.autodetect_found", bitrate=bitrate_text(result.bitrate)))
        else:
            self.autodetect_status.setText(tr("wizard.bitrate.autodetect_none"))
        self.completeChanged.emit()

    def cancel_autodetect(self) -> None:
        self._cancel.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._timer.stop()

    def isComplete(self) -> bool:  # noqa: N802 (Qt API)
        return not self.autodetect_running

    def validatePage(self) -> bool:  # noqa: N802
        self.w.bitrate = self.selected_bitrate()
        self.w.audit.record(AuditCategory.CONNECTION, "bitrate_selected", {"bitrate": self.w.bitrate})
        return True


class ChecklistPage(_Page):
    def __init__(self, wizard: ConnectWizard) -> None:
        super().__init__(wizard, "checklist")
        self.checklist = PreConnectionChecklist(wizard.audit)
        self.checklist.changed.connect(self.completeChanged.emit)
        self.box.addWidget(self.checklist, 1)

    def isComplete(self) -> bool:  # noqa: N802 (Qt API)
        return self.checklist.all_confirmed()

    def validatePage(self) -> bool:  # noqa: N802
        self.checklist.confirm({"source": "wizard"})
        return True


class TestsPage(_Page):
    def __init__(self, wizard: ConnectWizard) -> None:
        super().__init__(wizard, "tests")
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.results = QLabel()
        self.results.setWordWrap(True)
        self.results.setTextFormat(Qt.TextFormat.RichText)
        self.mode_note = QLabel(tr("wizard.listen_only_note"))
        self.mode_note.setWordWrap(True)
        self.box.addWidget(self.progress)
        self.box.addWidget(self.results, 1)
        self.box.addWidget(self.mode_note)
        self.checks: ConnectionChecks | None = None
        self.done = False
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._tick)

    def initializePage(self) -> None:  # noqa: N802 (Qt API)
        self.done = False
        self.w.check_result = None
        self.progress.setValue(0)
        self.results.setText(tr("wizard.tests.connecting"))
        if not self.w.connect_now():
            self.results.setText(f"<span style='color:{SEVERITY_COLORS[Severity.DANGER]}'>"
                                 f"{tr('wizard.tests.connect_failed')}</span>")
            self.done = True
            self.completeChanged.emit()
            return
        self.checks = ConnectionChecks(self.w.manager, self.w.check_duration_s)
        self.checks.start()
        self.results.setText(tr("wizard.tests.listening"))
        self._timer.start()

    def _tick(self) -> None:
        if self.checks is None:
            return
        self.progress.setValue(int(self.checks.progress * 100))
        if self.checks.done:
            self.finish()

    def finish(self) -> ConnectionCheckResult | None:
        self._timer.stop()
        if self.checks is None:
            return None
        result = self.checks.finish()
        self.checks = None
        self.w.check_result = result
        self.progress.setValue(100)
        self.results.setText(result_html(result))
        self.done = True
        self.completeChanged.emit()
        return result

    def stop(self) -> None:
        self._timer.stop()
        if self.checks is not None:
            self.checks.finish()
            self.checks = None

    def cleanupPage(self) -> None:  # noqa: N802 (Qt API) — going back: close the connection again
        self.stop()
        self.w.disconnect_now()
        self.done = False

    def isComplete(self) -> bool:  # noqa: N802
        return self.done


def result_html(result: ConnectionCheckResult) -> str:
    lines = []
    for item in CheckItem:
        passed = result.checks[item]
        color = OK_COLOR if passed else SEVERITY_COLORS[Severity.DANGER]
        mark = tr("check.passed") if passed else tr("check.failed")
        lines.append(f"<span style='color:{color}'><b>{mark}</b></span> {tr(f'check.{item.value}')}")
    lines.append(tr("check.summary", frames=result.stats.total_frames, errors=result.stats.error_frames,
                    ecus=result.ecu_count, dtcs=result.dm1_count))
    verdict_color = OK_COLOR if result.verdict.value in ("active",) else SEVERITY_COLORS[Severity.WARNING]
    lines.append(f"<b>{tr('verdict.label')}</b> <span style='color:{verdict_color}'><b>"
                 f"{tr(f'verdict.{result.verdict.value}')}</b></span> — {tr(f'verdict.{result.verdict.value}.help')}")
    if result.causes:
        lines.append(f"<b>{tr('guidance.title')}</b>")
        lines.extend(f"{number}. <b>{tr(f'guidance.{cause.value}')}</b> — {tr(f'guidance.{cause.value}.check')}"
                     for number, cause in enumerate(result.causes, start=1))
    return "<br>".join(lines)


class SavePage(_Page):
    def __init__(self, wizard: ConnectWizard) -> None:
        super().__init__(wizard, "save")
        self.save_check = QCheckBox(tr("wizard.save.save_profile"))
        self.save_check.setChecked(True)
        self.name_edit = QLineEdit()
        self.notes_edit = QLineEdit()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.error = QLabel()
        self.error.setWordWrap(True)
        form = QFormLayout()
        form.addRow(tr("wizard.save.name"), self.name_edit)
        form.addRow(tr("wizard.save.notes"), self.notes_edit)
        self.box.addWidget(self.summary)
        self.box.addWidget(self.save_check)
        self.box.addLayout(form)
        self.box.addWidget(self.error)
        self.box.addWidget(QLabel(tr("wizard.listen_only_note")))
        self.box.addStretch(1)
        self.save_check.toggled.connect(lambda _checked: self.completeChanged.emit())
        self.name_edit.textChanged.connect(lambda _text: self.completeChanged.emit())

    def initializePage(self) -> None:  # noqa: N802 (Qt API)
        request = self.w.request()
        default = tr("wizard.save.default_name", connector=connector_name(request.setup.connector),
                     bitrate=bitrate_text(request.bitrate), channel=request.channel)
        if not self.name_edit.text():
            self.name_edit.setText(default)
        self.summary.setText(tr("wizard.save.summary", connector=connector_name(request.setup.connector),
                                cable=preset_label(request.setup.cable), channel=request.channel,
                                bitrate=bitrate_text(request.bitrate)))

    def isComplete(self) -> bool:  # noqa: N802
        return not self.save_check.isChecked() or bool(self.name_edit.text().strip())

    def validatePage(self) -> bool:  # noqa: N802
        if not self.save_check.isChecked():
            return True
        request = self.w.request()
        profile = self.w.profiles.save(
            ProfileData(
                id=None,
                name=self.name_edit.text().strip(),
                connector_id=request.setup.connector.connector_id,
                cable_id=request.setup.cable.cable_id,
                interface_type=request.interface_key,
                channel=request.channel,
                bitrate=request.bitrate,
                termination=False,
                notes=self.notes_edit.text().strip(),
                device=request.device,
            )
        )
        assert profile.id is not None
        self.w.profiles.mark_used(profile.id)
        self.w.saved_profile = profile
        manager = self.w.manager
        if manager.is_connected and manager.setup is not None:
            manager.setup = replace(manager.setup, profile_id=profile.id)
        return True

