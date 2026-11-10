"""Vehicle and session dialogs (stage 08).

The vehicle dialog validates the VIN but accepts it when the format is right even if the check digit does not
match (European VINs often have none): a mismatch is shown as a warning. The VIN can be pre-filled from the bus
(PGN 65260) with the user's confirmation.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.i18n import tr
from app.services.profile_service import ProfileService
from app.services.session_service import SessionService, VehicleData
from app.services.vin import validate_vin

FAULT_FREQUENCIES = ("always", "intermittent", "once")


class VehicleDialog(QDialog):
    def __init__(
        self,
        service: SessionService,
        vehicle: VehicleData | None = None,
        *,
        vin_from_bus: Callable[[], str | None] | None = None,
        profiles: "ProfileService | None" = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self.vehicle = vehicle
        self._vin_from_bus = vin_from_bus
        self.profiles = profiles
        self.result_vehicle: VehicleData | None = None
        self.setWindowTitle(tr("vehicle.title"))

        self.vin_edit = QLineEdit(vehicle.vin if vehicle and vehicle.vin else "")
        self.vin_edit.textChanged.connect(self._check_vin)
        self.vin_from_bus_button = QPushButton(tr("vehicle.vin_from_bus"))
        self.vin_from_bus_button.clicked.connect(self._fill_vin_from_bus)
        self.vin_from_bus_button.setEnabled(vin_from_bus is not None)
        self.vin_note = QLabel()
        self.vin_note.setWordWrap(True)
        self.make_edit = QLineEdit(vehicle.make if vehicle else "")
        self.model_edit = QLineEdit(vehicle.model if vehicle else "")
        self.year_spin = QSpinBox()
        self.year_spin.setRange(0, 2100)
        self.year_spin.setSpecialValueText("—")
        self.year_spin.setValue(vehicle.model_year if vehicle and vehicle.model_year else 0)
        self.engine_edit = QLineEdit(vehicle.engine if vehicle else "")
        self.gearbox_edit = QLineEdit(vehicle.gearbox if vehicle else "")
        self.brake_edit = QLineEdit(vehicle.brake_system if vehicle else "")
        self.registration_edit = QLineEdit(vehicle.registration if vehicle else "")
        self.notes_edit = QPlainTextEdit(vehicle.notes if vehicle else "")
        self.notes_edit.setMaximumHeight(70)
        self.profile_combo = QComboBox()
        self.profile_combo.addItem(tr("vehicle.profile_none"), None)
        if profiles is not None:
            for loaded in profiles.profiles():
                self.profile_combo.addItem(f"{loaded.profile.brand} {loaded.profile.model_family}", loaded.profile.key)
            if vehicle is not None:
                current = profiles.key_for_id(vehicle.profile_id) if hasattr(vehicle, "profile_id") else None
                if current:
                    self.profile_combo.setCurrentIndex(self.profile_combo.findData(current))
        for edit in (self.make_edit, self.model_edit):
            edit.textChanged.connect(self._suggest_profile)

        form = QFormLayout()
        form.addRow(tr("vehicle.vin"), self.vin_edit)
        form.addRow("", self.vin_from_bus_button)
        form.addRow("", self.vin_note)
        form.addRow(tr("vehicle.make"), self.make_edit)
        form.addRow(tr("vehicle.model"), self.model_edit)
        form.addRow(tr("vehicle.year"), self.year_spin)
        form.addRow(tr("vehicle.engine"), self.engine_edit)
        form.addRow(tr("vehicle.gearbox"), self.gearbox_edit)
        form.addRow(tr("vehicle.brake_system"), self.brake_edit)
        form.addRow(tr("vehicle.registration"), self.registration_edit)
        form.addRow(tr("vehicle.notes"), self.notes_edit)
        if profiles is not None:
            form.addRow(tr("vehicle.profile"), self.profile_combo)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText(tr("vehicle.save"))
        self.buttons.accepted.connect(self.save)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.buttons)
        self.resize(460, 540)
        self._check_vin()

    def _suggest_profile(self) -> None:
        if self.profiles is None or self.profile_combo.currentData() is not None:
            return
        key = self.profiles.best_for(make=self.make_edit.text(), model=self.model_edit.text(),
                                     vin=self.vin_edit.text().strip() or None)
        if key:
            self.profile_combo.setCurrentIndex(max(0, self.profile_combo.findData(key)))

    def _check_vin(self) -> None:
        text = self.vin_edit.text().strip()
        if not text:
            self.vin_note.setText("")
            self.vin_note.setStyleSheet("")
            return
        check = validate_vin(text)
        if check.errors:
            self.vin_note.setText(tr(check.errors[0]))
            self.vin_note.setStyleSheet("color:#b42318;")
        elif check.warnings:
            self.vin_note.setText(tr(check.warnings[0]))
            self.vin_note.setStyleSheet("color:#b54708;")
        else:
            self.vin_note.setText(tr("vin.ok"))
            self.vin_note.setStyleSheet("color:#067647;")

    def _fill_vin_from_bus(self) -> None:
        if self._vin_from_bus is None:
            return
        vin = self._vin_from_bus()
        if vin:
            self.vin_edit.setText(vin)
        else:
            self.vin_note.setText(tr("vehicle.vin_not_on_bus"))
            self.vin_note.setStyleSheet("color:#b54708;")

    def data(self) -> dict[str, Any]:
        return {
            "vin": self.vin_edit.text().strip() or None,
            "make": self.make_edit.text().strip(),
            "model": self.model_edit.text().strip(),
            "model_year": self.year_spin.value() or None,
            "engine": self.engine_edit.text().strip(),
            "gearbox": self.gearbox_edit.text().strip(),
            "brake_system": self.brake_edit.text().strip(),
            "registration": self.registration_edit.text().strip(),
            "notes": self.notes_edit.toPlainText().strip(),
        }

    def save(self) -> None:
        text = self.vin_edit.text().strip()
        if text and validate_vin(text).errors:
            return  # the note already explains; keep the dialog open
        self.result_vehicle = self.service.save_vehicle(self.data(), self.vehicle.id if self.vehicle else None)
        if self.profiles is not None:
            self.profiles.set_vehicle_profile(self.result_vehicle.id, self.profile_combo.currentData())
        self.accept()


class SessionDialog(QDialog):
    """Start a diagnostic session for a chosen vehicle."""

    def __init__(
        self,
        service: SessionService,
        vehicle: VehicleData,
        *,
        is_training: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.service = service
        self.vehicle = vehicle
        self.is_training = is_training
        self.session_id: int | None = None
        self.setWindowTitle(tr("session.title"))

        self.technician_combo = QComboBox()
        self.technician_combo.addItem("—", None)
        for tech_id, name in service.technicians():
            self.technician_combo.addItem(name, tech_id)
        self.add_tech_button = QPushButton(tr("session.add_technician"))
        self.add_tech_button.clicked.connect(self._add_technician)
        self.customer_name = QLineEdit()
        self.customer_phone = QLineEdit()
        self.complaint = QPlainTextEdit()
        self.complaint.setMaximumHeight(70)
        self.lamps = QLineEdit()
        self.driving = QLineEdit()
        self.frequency = QComboBox()
        self.frequency.addItem("—", "")
        for value in FAULT_FREQUENCIES:
            self.frequency.addItem(tr(f"session.frequency.{value}"), value)
        self.environment = QLineEdit()
        self.odometer = QSpinBox()
        self.odometer.setRange(0, 9_999_999)
        self.odometer.setSpecialValueText("—")

        form = QFormLayout()
        form.addRow(tr("session.vehicle"), QLabel(_vehicle_label(vehicle)))
        form.addRow(tr("session.technician"), self.technician_combo)
        form.addRow("", self.add_tech_button)
        form.addRow(tr("session.customer_name"), self.customer_name)
        form.addRow(tr("session.customer_phone"), self.customer_phone)
        form.addRow(tr("session.complaint"), self.complaint)
        form.addRow(tr("session.lamps"), self.lamps)
        form.addRow(tr("session.driving"), self.driving)
        form.addRow(tr("session.frequency"), self.frequency)
        form.addRow(tr("session.environment"), self.environment)
        form.addRow(tr("session.odometer"), self.odometer)
        if is_training:
            banner = QLabel(tr("session.training_note"))
            banner.setStyleSheet("color:#b54708;font-weight:bold;")
            form.addRow(banner)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("session.start"))
        self.buttons.accepted.connect(self.start)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.buttons)
        self.resize(460, 560)

    def _add_technician(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        name, ok = QInputDialog.getText(self, tr("session.add_technician"), tr("session.technician_name"))
        if ok and name.strip():
            tech_id = self.service.add_technician(name.strip())
            self.technician_combo.addItem(name.strip(), tech_id)
            self.technician_combo.setCurrentIndex(self.technician_combo.findData(tech_id))

    def start(self) -> None:
        self.session_id = self.service.start_session(
            self.vehicle.id,
            technician_id=self.technician_combo.currentData(),
            is_training=self.is_training,
            customer_name=self.customer_name.text().strip(),
            customer_phone=self.customer_phone.text().strip(),
            complaint=self.complaint.toPlainText().strip(),
            warning_lamps_reported=self.lamps.text().strip(),
            driving_conditions=self.driving.text().strip(),
            fault_frequency=self.frequency.currentData() or "",
            environmental_conditions=self.environment.text().strip(),
            odometer_km=self.odometer.value() or None,
        ).id
        self.accept()


def _vehicle_label(vehicle: VehicleData) -> str:
    parts = [vehicle.make, vehicle.model, vehicle.registration or (vehicle.vin or "")]
    return " · ".join(p for p in parts if p) or tr("session.vehicle_unnamed")
