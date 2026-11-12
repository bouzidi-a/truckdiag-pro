"""Settings tab: language, theme, stale-value timeout, data folder."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.assistants.air_brake.units import PressureUnit
from app.core.config import AppSettings, Theme
from app.gui.design.glass import GlassCard
from app.i18n import tr, translator

# Called with the changed fields; returns True when the change was accepted and saved.
ChangeHandler = Callable[[dict[str, Any]], bool]


class SettingsTab(QWidget):
    def __init__(
        self,
        settings: AppSettings,
        data_dir: Path,
        on_change: ChangeHandler,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._data_dir = data_dir
        self._on_change = on_change

        self.title = QLabel()
        self.title.setObjectName("placeholderTitle")

        self.language_combo = QComboBox()
        for code in translator().languages:
            self.language_combo.addItem(translator().meta(code).get("name", code), code)

        self.theme_combo = QComboBox()
        for theme in Theme:
            self.theme_combo.addItem("", theme.value)

        self.pressure_combo = QComboBox()
        for unit in PressureUnit:
            self.pressure_combo.addItem(unit.value, unit.value)

        self.stale_spin = QDoubleSpinBox()
        self.stale_spin.setRange(0.5, 60.0)
        self.stale_spin.setSingleStep(0.5)
        self.stale_spin.setDecimals(1)
        self.stale_help = QLabel()
        self.stale_help.setWordWrap(True)

        self.workshop_name_edit = QLineEdit()
        self.workshop_address_edit = QLineEdit()
        self.workshop_phone_edit = QLineEdit()
        self.workshop_logo_edit = QLineEdit()

        self.data_folder_edit = QLineEdit(str(data_dir))
        self.data_folder_edit.setReadOnly(True)
        self.open_folder_button = QPushButton()
        self.open_folder_button.clicked.connect(self._open_data_folder)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.data_folder_edit, 1)
        folder_row.addWidget(self.open_folder_button)

        self.saved_note = QLabel()

        self.language_label = QLabel()
        self.theme_label = QLabel()
        self.pressure_label = QLabel()
        self.stale_label = QLabel()
        self.workshop_name_label = QLabel()
        self.workshop_address_label = QLabel()
        self.workshop_phone_label = QLabel()
        self.workshop_logo_label = QLabel()
        self.data_folder_label = QLabel()
        self._form = QFormLayout()
        self._form.addRow(self.language_label, self.language_combo)
        self._form.addRow(self.theme_label, self.theme_combo)
        self._form.addRow(self.pressure_label, self.pressure_combo)
        self._form.addRow(self.stale_label, self.stale_spin)
        self._form.addRow(self.stale_help)
        self._form.addRow(self.workshop_name_label, self.workshop_name_edit)
        self._form.addRow(self.workshop_address_label, self.workshop_address_edit)
        self._form.addRow(self.workshop_phone_label, self.workshop_phone_edit)
        self._form.addRow(self.workshop_logo_label, self.workshop_logo_edit)
        self._form.addRow(self.data_folder_label, folder_row)

        self._form.setHorizontalSpacing(24)
        self._form.setVerticalSpacing(12)
        self.stale_help.setObjectName("secondary")
        self.saved_note.setObjectName("secondary")
        # The page header already shows the screen title; the form sits on one glass card.
        self.title.hide()
        self.card = GlassCard()
        self.card.setMaximumWidth(860)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(24, 22, 24, 22)
        card_layout.addLayout(self._form)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.title)
        layout.addWidget(self.card)
        layout.addWidget(self.saved_note)
        layout.addStretch(1)

        self.set_settings(settings)
        self.retranslate_ui()

        self.language_combo.currentIndexChanged.connect(
            lambda _i: self._emit({"language": self.language_combo.currentData()})
        )
        self.theme_combo.currentIndexChanged.connect(lambda _i: self._emit({"theme": self.theme_combo.currentData()}))
        self.pressure_combo.currentIndexChanged.connect(
            lambda _i: self._emit({"pressure_unit": self.pressure_combo.currentData()})
        )
        self.stale_spin.valueChanged.connect(lambda value: self._emit({"stale_timeout_s": value}))
        self.workshop_name_edit.editingFinished.connect(
            lambda: self._emit({"workshop_name": self.workshop_name_edit.text()}))
        self.workshop_address_edit.editingFinished.connect(
            lambda: self._emit({"workshop_address": self.workshop_address_edit.text()}))
        self.workshop_phone_edit.editingFinished.connect(
            lambda: self._emit({"workshop_phone": self.workshop_phone_edit.text()}))
        self.workshop_logo_edit.editingFinished.connect(
            lambda: self._emit({"workshop_logo_path": self.workshop_logo_edit.text()}))

    def set_settings(self, settings: AppSettings) -> None:
        """Show ``settings`` without emitting change events."""
        self._settings = settings
        widgets = (self.language_combo, self.theme_combo, self.pressure_combo, self.stale_spin)
        for widget in widgets:
            widget.blockSignals(True)
        self.language_combo.setCurrentIndex(self.language_combo.findData(settings.language.value))
        self.theme_combo.setCurrentIndex(self.theme_combo.findData(settings.theme.value))
        self.pressure_combo.setCurrentIndex(self.pressure_combo.findData(settings.pressure_unit.value))
        self.stale_spin.setValue(settings.stale_timeout_s)
        for widget in widgets:
            widget.blockSignals(False)
        for edit, value in ((self.workshop_name_edit, settings.workshop_name),
                            (self.workshop_address_edit, settings.workshop_address),
                            (self.workshop_phone_edit, settings.workshop_phone),
                            (self.workshop_logo_edit, settings.workshop_logo_path)):
            edit.blockSignals(True)
            edit.setText(value)
            edit.blockSignals(False)

    def retranslate_ui(self) -> None:
        self.title.setText(tr("settings.title"))
        self.language_label.setText(tr("settings.language"))
        self.theme_label.setText(tr("settings.theme"))
        self.pressure_label.setText(tr("settings.pressure_unit"))
        self.stale_label.setText(tr("settings.stale_timeout"))
        self.workshop_name_label.setText(tr("settings.workshop_name"))
        self.workshop_address_label.setText(tr("settings.workshop_address"))
        self.workshop_phone_label.setText(tr("settings.workshop_phone"))
        self.workshop_logo_label.setText(tr("settings.workshop_logo"))
        self.data_folder_label.setText(tr("settings.data_folder"))
        for index in range(self.theme_combo.count()):
            self.theme_combo.setItemText(index, tr(f"settings.theme.{self.theme_combo.itemData(index)}"))
        self.stale_spin.setSuffix(tr("settings.seconds_suffix"))
        self.stale_help.setText(tr("settings.stale_timeout.help"))
        self.open_folder_button.setText(tr("settings.open_folder"))
        self.saved_note.setText(tr("settings.saved_note"))

    def _emit(self, changes: dict[str, Any]) -> None:
        if not self._on_change(changes):
            self.set_settings(self._settings)  # revert the widget to the stored value

    def _open_data_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._data_dir)))
