"""Placeholder for a tab whose screen is built in a later stage."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.gui.design.glass import GlassCard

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

        self._coming.setObjectName("secondary")
        self.card = GlassCard()
        self.card.setMaximumWidth(620)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(36, 32, 36, 32)
        card_layout.setSpacing(10)
        for label in (self._title, self._description, self._coming):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card_layout.addWidget(label)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.card, 3)
        row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addStretch(1)
        layout.addLayout(row)
        layout.addStretch(2)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._title.setText(tr(f"tab.{self.key}"))
        self._description.setText(tr(f"tab.{self.key}.description"))
        self._coming.setText(tr("placeholder.coming", stage=self.stage))
