"""Fault codes tab (stage 04): interpreted DM1/DM2 faults, grouped and explained with sources.

Groups: active (DM1) · previously active (DM2) · communication (ECUs that stopped answering) · app suggestions
(rule-based hints, always labelled as such). A detail panel shows what the ECU reported, the general meaning,
checks, tools, safety warnings, related SPNs, references, source and verification status, and the user's notes.
Nothing here ever says a part is defective (wording rules, ``app/services/wording.py``).

"Save scan" stores an immutable snapshot. "Clear previous faults" (DM3) exists only for the simulator (owner
decision D9, 2026-10-30): it needs a saved scan of this connection, a stable bus, a safe battery voltage, a
selected ECU and the typed confirmation word, and it runs through the single-use token of ``Dm3ClearService``.
"""

from __future__ import annotations

import html
import time
from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.communication.interface import BusState
from app.communication.simulated import SimulatedInterface
from app.core.config import AppSettings, Language
from app.gui.tabs.network_panel import address_text
from app.i18n import current_language, tr, tr_or
from app.protocols.j1939.constants import PREFERRED_ADDRESSES
from app.services.audit import AuditCategory
from app.services.connection import ConnectionManager
from app.services.dm3_clear import CONFIRMATIONS, Dm3ClearService, Dm3Outcome, Dm3RefusedError
from app.services.fault_engine import FaultEngine, FaultRecord
from app.services.knowledge_base import KnowledgeBase
from app.services.scan_snapshots import SavedScanSnapshot, ScanSnapshotService

REFRESH_MS = 1000
AFTER_SNAPSHOT_DELAY_MS = 1500  # time for the simulated ECU's new DM2 to reach discovery
GROUPS = ("active", "previously_active", "communication", "app_suggestion")
COLUMNS = ("spn", "fmi", "oc", "ecu", "parameter", "description", "severity", "system")
SEVERITY_ORDER = {"safety-critical": 0, "critical": 1, "warning": 2, "informational": 3}
LIST_SEPARATOR = ", "
LINE_BREAK = "<br>"


NUMERIC_COLUMNS = (0, 1, 2)
SEVERITY_COLUMN = 6


class FaultItem(QTreeWidgetItem):
    """Groups keep their fixed order; SPN/FMI/OC sort as numbers and severity by importance."""

    def __lt__(self, other: QTreeWidgetItem) -> bool:
        mine, theirs = self.data(0, Qt.ItemDataRole.UserRole), other.data(0, Qt.ItemDataRole.UserRole)
        if mine and theirs and mine[0] == theirs[0] == "group":
            ascending = self.treeWidget().header().sortIndicatorOrder() == Qt.SortOrder.AscendingOrder
            return (mine[1] < theirs[1]) == ascending  # same order whatever the sort direction
        column = self.treeWidget().sortColumn()
        if column == SEVERITY_COLUMN:
            return _rank(self) < _rank(other)
        if column in NUMERIC_COLUMNS:
            return _number(self.text(column)) < _number(other.text(column))
        return self.text(column).casefold() < other.text(column).casefold()


def _rank(item: QTreeWidgetItem) -> int:
    rank = item.data(SEVERITY_COLUMN, Qt.ItemDataRole.UserRole)
    return 9 if rank is None else rank


def _number(text: str) -> float:
    return float(text) if text.isdigit() else float("inf")


def group_of(record: FaultRecord) -> str:
    if "communication" in record.classifications:
        return "communication"
    if "active" in record.classifications:
        return "active"
    if "previously_active" in record.classifications:
        return "previously_active"
    return "app_suggestion"


def ecu_label(source_address: int) -> str:
    if source_address == 0xFE:
        return tr("faults.several_ecus")
    preferred = PREFERRED_ADDRESSES.get(source_address)
    name = tr(preferred.i18n_key) if preferred else tr("address.unknown")
    return f"{address_text(source_address)} {name}"


def row_values(record: FaultRecord) -> tuple[str, ...]:
    reported = record.reported
    app = not record.is_ecu_reported
    oc = "—" if app else (str(reported.occurrence_count) if reported.occurrence_count is not None else tr("faults.na"))
    return (
        "—" if app else str(reported.spn),
        "—" if app else str(reported.fmi),
        oc,
        ecu_label(reported.source_address),
        record.parameter_name,
        record.failure_description,
        tr(f"faults.severity.{record.severity}"),
        tr_or(f"faults.system.{record.affected_system}", record.affected_system),
    )


def record_text(record: FaultRecord) -> str:
    """Plain text for the clipboard."""
    values = row_values(record)
    header = LIST_SEPARATOR.join(f"{tr(f'faults.col.{c}')}: {v}" for c, v in zip(COLUMNS, values, strict=True))
    lines = [f"[{tr(f'faults.group.{group_of(record)}')}] {header}"]
    lines.extend(f"- {check}" for check in record.suggested_checks)
    lines.append(f"{tr('faults.detail.source')}: {record.source}")
    if record.verification_warning:
        lines.append(record.verification_warning)
    return "\n".join(lines)


def _list_html(title: str, items: tuple[str, ...] | list[str], ordered: bool = False) -> str:
    if not items:
        return ""
    tag = "ol" if ordered else "ul"
    body = "".join(f"<li>{html.escape(item)}</li>" for item in items)
    return f"<h4>{html.escape(title)}</h4><{tag}>{body}</{tag}>"


def record_html(record: FaultRecord, notes: list[str]) -> str:
    reported = record.reported
    parts = [f"<h3>{html.escape(record.parameter_name)}</h3>"]
    origin = tr("faults.detail.ecu_reported") if record.is_ecu_reported else tr("faults.detail.app_suggestion")
    parts.append(f"<p><b>{html.escape(origin)}</b></p>")
    if record.is_ecu_reported:
        oc = str(reported.occurrence_count) if reported.occurrence_count is not None else tr("faults.na")
        lamps = LIST_SEPARATOR.join(tr(f"lamp.{lamp}") for lamp in reported.lamps_on) or tr("lamp.none")
        parts.append(f"<h4>{tr('faults.detail.reported')}</h4><p>" + html.escape(tr(
            "faults.detail.reported_text", ecu=ecu_label(reported.source_address), dm=reported.dm_type,
            spn=reported.spn, fmi=reported.fmi, oc=oc, cm=reported.conversion_method, lamps=lamps)) + "</p>")
    parts.append(f"<h4>{tr('faults.detail.meaning')}</h4><p>{html.escape(record.failure_description)}</p>")
    parts.append(f"<p><b>{tr('faults.col.severity')}:</b> {html.escape(tr(f'faults.severity.{record.severity}'))}"
                 f" · <b>{tr('faults.col.system')}:</b> "
                 f"{html.escape(tr_or(f'faults.system.{record.affected_system}', record.affected_system))}</p>")
    if record.diagnostic_categories:
        categories = LIST_SEPARATOR.join(tr_or(f"faults.category.{c}", c) for c in record.diagnostic_categories)
        parts.append(f"<p><b>{tr('faults.detail.categories')}:</b> {html.escape(categories)}</p>")
    parts.append(_list_html(tr("faults.detail.checks"), record.suggested_checks, ordered=True))
    parts.append(_list_html(tr("faults.detail.tools"), record.required_tools))
    parts.append(_list_html(tr("faults.detail.safety"), record.safety_warnings))
    if record.related_spns:
        related = LIST_SEPARATOR.join(str(spn) for spn in record.related_spns)
        parts.append(f"<p><b>{tr('faults.detail.related')}:</b> {related}</p>")
    references = [r for r in (record.source_reference, record.wiring_diagram_reference,
                              record.service_manual_reference) if r]
    parts.append(_list_html(tr("faults.detail.references"), references))
    parts.append(f"<p><b>{tr('faults.detail.source')}:</b> {html.escape(record.source)}<br>"
                 f"<b>{tr('faults.detail.verification')}:</b> "
                 f"{html.escape(tr_or(f'faults.verification.{record.verification_status}', record.verification_status))}"
                 "</p>")
    for warning in (record.verification_warning, record.legacy_warning):
        if warning:
            parts.append(f"<p style='color:#b54708'><b>{html.escape(warning)}</b></p>")
    parts.append(f"<p><i>{tr('faults.detail.no_proof')}</i></p>")
    if record.is_ecu_reported:
        parts.append(_list_html(tr("faults.detail.notes"), notes) or f"<p><i>{tr('faults.detail.no_notes')}</i></p>")
    return "".join(parts)


class Dm3Dialog(QDialog):
    """Warning, ECU choice and typed confirmation for the simulator-only DM3 path."""

    def __init__(self, snapshot: SavedScanSnapshot, language: Language, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("dm3.title"))
        self.expected = CONFIRMATIONS[language]
        self.ecu_combo = QComboBox()
        self._dtcs: dict[int, list[dict]] = {}
        # Listen-only: DM2 is known only if it was overheard, so every ECU of the saved scan can be chosen.
        for ecu in snapshot.payload.get("ecus", []):
            dm2 = ecu.get("dm2")
            if dm2 is not None:
                self._dtcs[ecu["source_address"]] = dm2.get("dtcs", [])
            self.ecu_combo.addItem(ecu_label(ecu["source_address"]), ecu["source_address"])
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.warning.setTextFormat(Qt.TextFormat.RichText)
        self.instruction = QLabel(tr("dm3.type_instruction", word=self.expected))
        self.instruction.setWordWrap(True)
        self.confirmation = QLineEdit()
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("dm3.confirm_button"))
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("destructive", True)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("dm3.target")))
        layout.addWidget(self.ecu_combo)
        layout.addWidget(self.warning)
        layout.addWidget(self.instruction)
        layout.addWidget(self.confirmation)
        layout.addWidget(self.buttons)
        self.ecu_combo.currentIndexChanged.connect(self._update)
        self.confirmation.textChanged.connect(self._update)
        self.resize(560, 420)
        self._update()

    @property
    def source_address(self) -> int | None:
        return self.ecu_combo.currentData()

    def _update(self) -> None:
        dtcs = self._dtcs.get(self.source_address) if self.source_address is not None else None
        if dtcs is None:
            codes = tr("dm3.codes_unknown")
        else:
            codes = LIST_SEPARATOR.join(f"SPN {d['spn']} / FMI {d['fmi']}" for d in dtcs) or tr("dm3.codes_none")
        ecu = ecu_label(self.source_address) if self.source_address is not None else "—"
        self.warning.setText(tr("dm3.warning", ecu=html.escape(ecu), codes=html.escape(codes)))
        ok = self.source_address is not None and self.confirmation.text() == self.expected
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(ok)


class FaultCodesTab(QWidget):
    def __init__(
        self,
        manager: ConnectionManager,
        knowledge: KnowledgeBase,
        snapshots: ScanSnapshotService,
        settings: Callable[[], AppSettings],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.manager = manager
        self.knowledge = knowledge
        self.engine = FaultEngine(knowledge)
        self.snapshots = snapshots
        self._settings = settings
        self.dm3 = Dm3ClearService(manager, snapshots, manager.audit, settings().voltage_thresholds)
        self.records: list[FaultRecord] = []
        self._key: tuple | None = None
        self.last_snapshot: SavedScanSnapshot | None = None
        self.last_outcome: Dm3Outcome | None = None
        #: Runs a modal dialog; tests replace it. Returns True if accepted.
        self.run_dialog: Callable[[QDialog], bool] = lambda dialog: dialog.exec() == QDialog.DialogCode.Accepted
        #: Shows an information/warning message; tests replace it.
        self.inform: Callable[[str, str], None] = lambda title, text: QMessageBox.information(self, title, text)
        #: Stage 10: open the circuit assistant for this fault's SPN. MainWindow sets it.
        self.on_test_circuit: Callable[[int, int | None], None] = lambda spn, fmi=None: None

        self.intro = QLabel()
        self.intro.setWordWrap(True)
        self.intro.setObjectName("secondary")
        self.filter_edit = QLineEdit()
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.copy_button = QPushButton()
        self.copy_button.clicked.connect(self.copy_selected)
        self.save_button = QPushButton()
        self.save_button.setProperty("primary", True)
        self.save_button.clicked.connect(self.save_scan)
        self.clear_button = QPushButton()
        self.clear_button.setProperty("destructive", True)
        self.clear_button.clicked.connect(self.clear_previous_faults)
        self.scan_label = QLabel()
        self.scan_label.setWordWrap(True)
        self.dm3_label = QLabel()
        self.dm3_label.setWordWrap(True)
        self.dm3_label.setObjectName("secondary")
        toolbar = QHBoxLayout()
        toolbar.addWidget(self.filter_edit, 1)
        toolbar.addWidget(self.copy_button)
        toolbar.addWidget(self.save_button)
        toolbar.addWidget(self.clear_button)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(len(COLUMNS))
        self.tree.setRootIsDecorated(True)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(SEVERITY_COLUMN, Qt.SortOrder.AscendingOrder)  # most serious first
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate((70, 50, 50, 200, 230, 330, 110)):
            self.tree.header().resizeSection(column, width)
        self.tree.header().setStretchLastSection(True)
        self.tree.currentItemChanged.connect(lambda *_: self.show_details())
        self.group_items: dict[str, QTreeWidgetItem] = {}
        for index, group in enumerate(GROUPS):
            item = FaultItem(self.tree)
            item.setData(0, Qt.ItemDataRole.UserRole, ("group", index))
            item.setFirstColumnSpanned(True)
            item.setExpanded(True)
            self.group_items[group] = item

        self.details = QTextBrowser()
        self.details.setOpenExternalLinks(False)
        self.note_edit = QLineEdit()
        self.note_button = QPushButton()
        self.note_button.clicked.connect(self.add_note)
        self.test_circuit_button = QPushButton()
        self.test_circuit_button.clicked.connect(self.test_circuit)
        notes_row = QHBoxLayout()
        notes_row.addWidget(self.note_edit, 1)
        notes_row.addWidget(self.note_button)
        notes_row.addWidget(self.test_circuit_button)
        detail_box = QWidget()
        detail_layout = QVBoxLayout(detail_box)
        detail_layout.setContentsMargins(0, 0, 0, 0)
        detail_layout.addWidget(self.details, 1)
        detail_layout.addLayout(notes_row)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.tree)
        self.splitter.addWidget(detail_box)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)

        layout = QVBoxLayout(self)
        layout.addWidget(self.intro)
        layout.addLayout(toolbar)
        layout.addWidget(self.scan_label)
        layout.addWidget(self.dm3_label)
        layout.addWidget(self.splitter, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.retranslate_ui()

    # --- data ---

    @property
    def language(self) -> str:
        return current_language()

    def refresh(self, force: bool = False) -> None:
        discovery = self.manager.discovery
        ecus = discovery.snapshot() if discovery is not None else []
        records = self.engine.collect(ecus, now=time.monotonic(), language=self.language) if ecus else []
        key = (self.language, tuple(
            (group_of(r), r.reported.source_address, r.reported.spn, r.reported.fmi, r.reported.occurrence_count,
             r.reported.dm_type) for r in records))
        if force or key != self._key:
            self._key = key
            self.records = records
            self._fill()
        self._update_buttons()

    def _fill(self) -> None:
        current = self.selected_record()
        current_id = self._record_id(current) if current else None
        self.tree.setSortingEnabled(False)
        for group, item in self.group_items.items():
            item.takeChildren()
        reselect = None
        for index, record in enumerate(self.records):
            parent = self.group_items[group_of(record)]
            child = FaultItem(parent, list(row_values(record)))
            child.setData(0, Qt.ItemDataRole.UserRole, ("record", index))
            child.setData(6, Qt.ItemDataRole.UserRole, SEVERITY_ORDER.get(record.severity, 9))
            if self._record_id(record) == current_id:
                reselect = child
        self._update_group_titles()
        self.tree.setSortingEnabled(True)
        self._apply_filter()
        if reselect is not None:
            self.tree.setCurrentItem(reselect)
        self.show_details()

    @staticmethod
    def _record_id(record: FaultRecord) -> tuple:
        r = record.reported
        return (group_of(record), r.source_address, r.spn, r.fmi, r.dm_type)

    def _update_group_titles(self) -> None:
        for group, item in self.group_items.items():
            item.setText(0, tr("faults.group_title", group=tr(f"faults.group.{group}"), count=item.childCount()))

    def group_counts(self) -> dict[str, int]:
        return {group: item.childCount() for group, item in self.group_items.items()}

    def selected_record(self) -> FaultRecord | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        kind, index = item.data(0, Qt.ItemDataRole.UserRole) or (None, None)
        if kind != "record" or index is None or index >= len(self.records):
            return None
        return self.records[index]

    def _apply_filter(self) -> None:
        text = self.filter_edit.text().strip().casefold()
        for item in self.group_items.values():
            for index in range(item.childCount()):
                child = item.child(index)
                visible = not text or any(text in child.text(c).casefold() for c in range(len(COLUMNS)))
                child.setHidden(not visible)

    def show_details(self) -> None:
        record = self.selected_record()
        self.note_edit.setEnabled(bool(record and record.is_ecu_reported))
        self.note_button.setEnabled(bool(record and record.is_ecu_reported))
        self.test_circuit_button.setEnabled(bool(record and record.is_ecu_reported))
        if record is None:
            self.details.setHtml(f"<p><i>{tr('faults.detail.select')}</i></p>")
            return
        notes = [n.note for n in self.knowledge.notes(record.reported.spn, record.reported.fmi)] \
            if record.is_ecu_reported else []
        self.details.setHtml(record_html(record, notes))

    # --- actions ---

    def copy_selected(self) -> str:
        record = self.selected_record()
        records = [record] if record else [r for r in self.records]
        text = "\n\n".join(record_text(r) for r in records)
        QGuiApplication.clipboard().setText(text)
        return text

    def add_note(self) -> bool:
        record = self.selected_record()
        text = self.note_edit.text().strip()
        if record is None or not record.is_ecu_reported or not text:
            return False
        self.knowledge.add_note(record.reported.spn, record.reported.fmi, text)
        self.manager.audit.record(AuditCategory.USER_ACTION, "fault_note_added",
                                  {"spn": record.reported.spn, "fmi": record.reported.fmi, "note": text})
        self.note_edit.clear()
        self.show_details()
        return True

    def test_circuit(self) -> bool:
        """Open the circuit assistant for the selected fault's SPN (stage 10)."""
        record = self.selected_record()
        if record is None or not record.is_ecu_reported:
            return False
        self.on_test_circuit(record.reported.spn, record.reported.fmi)
        return True

    def save_scan(self) -> SavedScanSnapshot | None:
        info, discovery = self.manager.info, self.manager.discovery
        if info is None or discovery is None:
            return None
        # Anything saved on the simulator is training data (stage 05): flagged so it never looks like a real scan.
        snapshot = self.snapshots.save_current(discovery, connection_id=info.connection_id,
                                               is_training=info.is_simulation)
        self.last_snapshot = snapshot
        self._show_scan_label()
        self._update_buttons()
        return snapshot

    def _show_scan_label(self) -> None:
        snapshot = self.last_snapshot
        if snapshot is None or self.manager.info is None or snapshot.connection_id != self.manager.info.connection_id:
            self.scan_label.setText(tr("faults.scan_not_saved"))
        else:
            self.scan_label.setText(tr("faults.scan_saved", id=snapshot.id, hash=snapshot.payload_hash[:12],
                                       ecus=len(snapshot.payload.get("ecus", []))))

    def current_snapshot(self) -> SavedScanSnapshot | None:
        info = self.manager.info
        return self.snapshots.latest_for_connection(info.connection_id) if info is not None else None

    def dm3_blockers(self) -> list[str]:
        """Reasons the clear button is disabled (empty list: it may be offered)."""
        info, interface = self.manager.info, self.manager.interface
        if info is None or interface is None:
            return ["not_connected"]
        if not info.is_simulation or not isinstance(interface, SimulatedInterface):
            return ["simulation_only"]
        blockers = []
        snapshot = self.current_snapshot()
        if snapshot is None or not snapshot.payload.get("ecus"):
            blockers.append("no_snapshot")
        if interface.bus_state() is not BusState.ACTIVE:
            blockers.append("bus_not_active")
        voltage = interface.read_voltage()
        if voltage is None:
            blockers.append("voltage_unknown")
        elif voltage < self._settings().voltage_thresholds.critical_below_v:
            blockers.append("voltage_critical")
        return blockers

    def _update_buttons(self) -> None:
        connected = self.manager.is_connected and self.manager.discovery is not None
        self.save_button.setEnabled(connected)
        blockers = self.dm3_blockers()
        self.clear_button.setEnabled(not blockers)
        self.dm3_label.setText(
            tr("dm3.available") if not blockers
            else tr("dm3.blocked", reasons=LIST_SEPARATOR.join(tr(f"dm3.blocker.{b}") for b in blockers))
        )
        self._show_scan_label()

    def clear_previous_faults(self) -> Dm3Outcome | None:
        snapshot = self.current_snapshot()
        if self.dm3_blockers() or snapshot is None:
            return None
        language = Language(self.language)
        dialog = Dm3Dialog(snapshot, language, self)
        if not self.run_dialog(dialog) or dialog.source_address is None:
            self.manager.audit.record(AuditCategory.USER_ACTION, "dm3_cancelled", {})
            return None
        self.dm3 = Dm3ClearService(self.manager, self.snapshots, self.manager.audit,
                                   self._settings().voltage_thresholds)
        try:
            token = self.dm3.issue_token(snapshot_id=snapshot.id, source_address=dialog.source_address,
                                         language=language, confirmation=dialog.confirmation.text())
            outcome = self.dm3.clear(token.value)
        except Dm3RefusedError as exc:
            self.inform(tr("dm3.title"), tr("dm3.refused", reason=tr_or(f"dm3.reason.{exc}", str(exc))))
            return None
        self.last_outcome = outcome
        self.inform(tr("dm3.title"), tr("dm3.done", ecu=ecu_label(outcome.source_address),
                                        before=len(outcome.before), after=len(outcome.after)))
        QTimer.singleShot(AFTER_SNAPSHOT_DELAY_MS, self.save_after_snapshot)
        return outcome

    def save_after_snapshot(self) -> SavedScanSnapshot | None:
        """The "after" scan of a DM3 clear, linked to it in the audit log."""
        snapshot = self.save_scan()
        if snapshot is not None and self.last_outcome is not None:
            self.manager.audit.record(AuditCategory.COMMAND, "dm3_after_snapshot_saved",
                                      {"snapshot_id": snapshot.id, "source_address": self.last_outcome.source_address})
        return snapshot

    # --- texts ---

    def retranslate_ui(self) -> None:
        self.intro.setText(tr("faults.intro"))
        self.filter_edit.setPlaceholderText(tr("faults.filter"))
        self.copy_button.setText(tr("faults.copy"))
        self.save_button.setText(tr("faults.save_scan"))
        self.clear_button.setText(tr("dm3.button"))
        self.note_edit.setPlaceholderText(tr("faults.note_placeholder"))
        self.note_button.setText(tr("faults.add_note"))
        self.test_circuit_button.setText(tr("faults.test_circuit"))
        self.tree.setHeaderLabels([tr(f"faults.col.{c}") for c in COLUMNS])
        self.refresh(force=True)
