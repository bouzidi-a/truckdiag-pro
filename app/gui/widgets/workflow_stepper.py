"""Guided-workflow stepper (stage 08): the session's steps in strict order, with the current one active.

A step is marked done with a result and optional notes. Steps that are gated by a saved scan
(``full_system_scan``, ``post_repair_scan``) show a "Save scan" action and cannot be completed until it is done.
Done steps are locked; later steps are greyed until their turn.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.gui.design.glass import GlassCard
from app.i18n import tr
from app.services.session_service import SessionService, StepData
from app.services.workflow import GATED_STEPS, WORKFLOW_STEPS, StepResult

RESULTS = (StepResult.OK, StepResult.ISSUE_FOUND, StepResult.NOT_APPLICABLE)
MARK_DONE, MARK_CURRENT, MARK_PENDING = "✔", "▶", "○"  # symbols, not translatable
DONE_COLOR = "#067647"
CURRENT_COLOR = "#0a84ff"
BLOCKED_COLOR = "#b54708"


class WorkflowStepper(QWidget):
    def __init__(
        self,
        service: SessionService,
        current_session: Callable[[], int | None],
        on_change: Callable[[], None],
        save_scan: Callable[[str], bool],  # ("original"|"post_repair") -> saved?
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self._current_session = current_session
        self._on_change = on_change
        self._save_scan = save_scan
        self.rows: dict[str, dict] = {}

        self.title = QLabel()
        self.title.setObjectName("secondary")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.title)
        self._cards = QVBoxLayout()
        self._cards.setSpacing(6)
        layout.addLayout(self._cards)
        layout.addStretch(1)
        for index, key in enumerate(WORKFLOW_STEPS):
            self._build_row(index, key)
        self.retranslate_ui()

    def _build_row(self, index: int, key: str) -> None:
        card = GlassCard()
        box = QVBoxLayout(card)
        box.setContentsMargins(12, 8, 12, 8)
        header = QHBoxLayout()
        marker = QLabel()
        name = QLabel()
        name.setWordWrap(True)
        status = QLabel()
        status.setAlignment(Qt.AlignmentFlag.AlignRight)
        header.addWidget(marker)
        header.addWidget(name, 1)
        header.addWidget(status)
        box.addLayout(header)
        result = QComboBox()
        for value in RESULTS:
            result.addItem("", value.value)
        notes = QLineEdit()
        save_button = QPushButton()
        save_button.clicked.connect(lambda _=False, k=key: self._save(k))
        done_button = QPushButton()
        done_button.setProperty("primary", True)
        done_button.clicked.connect(lambda _=False, k=key: self._complete(k))
        controls = QHBoxLayout()
        controls.addWidget(result)
        controls.addWidget(notes, 1)
        controls.addWidget(save_button)
        controls.addWidget(done_button)
        box.addLayout(controls)
        self._cards.addWidget(card)
        self.rows[key] = {"card": card, "index": index, "marker": marker, "name": name, "status": status,
                          "result": result, "notes": notes, "save": save_button, "done": done_button,
                          "controls": (result, notes, save_button, done_button)}

    # --- actions ---

    def _session_id(self) -> int | None:
        return self._current_session()

    def _save(self, key: str) -> None:
        kind = "original" if key == "full_system_scan" else "post_repair"
        if self._save_scan(kind):
            self.refresh()
            self._on_change()

    def _complete(self, key: str) -> None:
        session_id = self._session_id()
        if session_id is None:
            return
        row = self.rows[key]
        self.service.complete_step(session_id, key, result=row["result"].currentData(),
                                   notes=row["notes"].text().strip())
        self.refresh()
        self._on_change()

    # --- display ---

    def refresh(self) -> None:
        session_id = self._session_id()
        self.setEnabled(session_id is not None)
        if session_id is None:
            for row in self.rows.values():
                self._set_state(row, "pending", current=False)
            return
        data = self.service.get_session(session_id)
        steps = {s.key: s for s in self.service.steps(session_id)}
        current = self.service.current_step(session_id)
        gates = {"full_system_scan": data.original_snapshot_id is not None,
                 "post_repair_scan": data.post_repair_snapshot_id is not None}
        for key, row in self.rows.items():
            step: StepData = steps[key]
            is_current = key == current and data.is_open
            gate_ok = gates.get(key, True)
            self._set_state(row, step.status, is_current, step=step, gate_ok=gate_ok)

    def _set_state(self, row: dict, status: str, current: bool, step: StepData | None = None,
                   gate_ok: bool = True) -> None:
        done = status == "done"
        gated = row_key(self.rows, row) in GATED_STEPS
        for widget in row["controls"]:
            widget.setVisible(current)
        row["save"].setVisible(current and gated and not gate_ok)
        row["done"].setEnabled(current and (gate_ok or not gated))
        if done:
            row["marker"].setText(MARK_DONE)
            row["marker"].setStyleSheet(f"color:{DONE_COLOR};font-weight:bold;")
            result = step.result if step else ""
            row["status"].setText(tr(f"workflow.result.{result}") if result else tr("workflow.done"))
        elif current:
            row["marker"].setText(MARK_CURRENT)
            row["marker"].setStyleSheet(f"color:{CURRENT_COLOR};font-weight:bold;")
            row["status"].setText(tr("workflow.blocked_scan") if gated and not gate_ok else tr("workflow.current"))
            row["status"].setStyleSheet(f"color:{BLOCKED_COLOR};" if gated and not gate_ok else "")
        else:
            row["marker"].setText(MARK_PENDING)
            row["marker"].setStyleSheet("color:#8a929c;")
            row["status"].setText("")
            row["status"].setStyleSheet("")

    def retranslate_ui(self) -> None:
        self.title.setText(tr("workflow.title"))
        for key, row in self.rows.items():
            row["name"].setText(tr(f"workflow.step.{key}"))
            for index, value in enumerate(RESULTS):
                row["result"].setItemText(index, tr(f"workflow.result.{value.value}"))
            row["notes"].setPlaceholderText(tr("workflow.notes"))
            row["save"].setText(tr("workflow.save_scan"))
            row["done"].setText(tr("workflow.mark_done"))
        self.refresh()


def row_key(rows: dict[str, dict], row: dict) -> str:
    for key, value in rows.items():
        if value is row:
            return key
    return ""
