"""Pre-connection checklist: every item must be ticked before connecting. Each tick and the final confirmation
are written to the audit log."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget

from app.i18n import tr
from app.services.audit import AuditCategory, AuditService

CHECKLIST_ITEMS = (
    "parking_brake",
    "vehicle_secured",
    "ignition_state",
    "battery_checked",
    "correct_cable",
    "correct_connector",
    "no_damage",
)
IGNITION_STATES = ("ignition_on_engine_off", "engine_running", "ignition_off")


class PreConnectionChecklist(QWidget):
    changed = Signal()

    def __init__(self, audit: AuditService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._audit = audit
        self.intro = QLabel()
        self.intro.setWordWrap(True)
        self.ignition_label = QLabel()
        self.ignition_combo = QComboBox()
        self.ignition_combo.addItem("", None)
        for state in IGNITION_STATES:
            self.ignition_combo.addItem("", state)
        self.ignition_combo.currentIndexChanged.connect(self._on_ignition)
        self.checks: dict[str, QCheckBox] = {}
        layout = QVBoxLayout(self)
        layout.addWidget(self.intro)
        form = QFormLayout()
        form.addRow(self.ignition_label, self.ignition_combo)
        layout.addLayout(form)
        for item in CHECKLIST_ITEMS:
            check = QCheckBox()
            check.toggled.connect(lambda checked, key=item: self._on_toggled(key, checked))
            self.checks[item] = check
            layout.addWidget(check)
        layout.addStretch(1)
        self.retranslate_ui()

    @property
    def ignition_state(self) -> str | None:
        return self.ignition_combo.currentData()

    def all_confirmed(self) -> bool:
        return self.ignition_state is not None and all(c.isChecked() for c in self.checks.values())

    def _on_toggled(self, item: str, checked: bool) -> None:
        self._audit.record(AuditCategory.USER_ACTION, "checklist_item", {"item": item, "checked": checked})
        self.changed.emit()

    def _on_ignition(self) -> None:
        if self.ignition_state is not None:
            self._audit.record(AuditCategory.USER_ACTION, "checklist_ignition_state", {"state": self.ignition_state})
        self.changed.emit()

    def tick_all(self, ignition_state: str = IGNITION_STATES[0]) -> None:
        """Tests and demos only: tick every item."""
        self.ignition_combo.setCurrentIndex(self.ignition_combo.findData(ignition_state))
        for check in self.checks.values():
            check.setChecked(True)

    def confirm(self, context: dict | None = None) -> None:
        """Audit the completed checklist (call when the user goes on to connect)."""
        if not self.all_confirmed():
            raise ValueError("Checklist not complete")
        self._audit.record(
            AuditCategory.USER_ACTION,
            "checklist_confirmed",
            {"items": list(CHECKLIST_ITEMS), "ignition_state": self.ignition_state, **(context or {})},
        )

    def retranslate_ui(self) -> None:
        self.intro.setText(tr("checklist.intro"))
        self.ignition_label.setText(tr("checklist.ignition_label"))
        self.ignition_combo.setItemText(0, tr("checklist.ignition_choose"))
        for index, state in enumerate(IGNITION_STATES, start=1):
            self.ignition_combo.setItemText(index, tr(f"checklist.ignition.{state}"))
        for item, check in self.checks.items():
            check.setText(tr(f"checklist.{item}"))


class ChecklistDialog(QDialog):
    """Quick connect from a saved profile still shows the full checklist."""

    def __init__(self, audit: AuditService, summary: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("checklist.title"))
        self.summary = QLabel(summary)
        self.summary.setWordWrap(True)
        self.checklist = PreConnectionChecklist(audit)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("checklist.connect"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.checklist.changed.connect(self._update)
        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(self.checklist, 1)
        layout.addWidget(self.buttons)
        self._update()

    def _update(self) -> None:
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self.checklist.all_confirmed())
