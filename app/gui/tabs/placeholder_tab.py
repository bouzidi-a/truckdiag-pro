"""Placeholder for a tab whose screen is built in a later stage."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from app.i18n import tr


class PlaceholderTab(QWidget):
    def __init__(self, key: str, stage: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.stage = stage
        self._title = QLabel()
        self._title.setObjectName("placeholderTitle")
        self._description = QLabel()
        self._description.setWordWrap(True)
        self._coming = QLabel()
        self._coming.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addStretch(1)
        for label in (self._title, self._description, self._coming):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(label)
        layout.addStretch(2)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._title.setText(tr(f"tab.{self.key}"))
        self._description.setText(tr(f"tab.{self.key}.description"))
        self._coming.setText(tr("placeholder.coming", stage=self.stage))
