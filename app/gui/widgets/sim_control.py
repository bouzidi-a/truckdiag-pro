""""Simulator control" panel (stage 05): play / pause / speed of the running training scenario, and fault
injection at runtime. Shown only while the simulator is connected with a scenario — it can never act on a real
truck (the runner lives on the simulator's private bus)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import Qt

from app.i18n import tr
from app.services.audit import AuditCategory, AuditService
from app.simulation.encoding import ENCODINGS
from app.simulation.runner import SPEEDS, ScenarioRunner

INJECTION_TYPES = (
    "add_dtc", "make_previously_active", "increment_oc", "out_of_range", "open_circuit", "short_to_ground",
    "short_to_battery", "low_supply_voltage", "communication_failure", "stale_pgn", "bus_errors", "bus_off",
)
# Which form fields each injection type uses.
FIELDS: dict[str, tuple[str, ...]] = {
    "add_dtc": ("ecu", "spn", "fmi"),
    "make_previously_active": ("ecu", "spn", "fmi"),
    "increment_oc": ("ecu", "spn", "fmi"),
    "out_of_range": ("signal", "value"),
    "open_circuit": ("ecu", "signal", "spn", "fmi"),
    "short_to_ground": ("ecu", "signal", "spn", "fmi"),
    "short_to_battery": ("ecu", "signal", "spn", "fmi"),
    "low_supply_voltage": ("value",),
    "communication_failure": ("ecu",),
    "stale_pgn": ("ecu", "pgn"),
    "bus_errors": (),
    "bus_off": (),
}
DEFAULT_FMI = {"open_circuit": 5, "short_to_ground": 4, "short_to_battery": 3}
CONDITION_TYPES = set(INJECTION_TYPES) - {"add_dtc", "make_previously_active", "increment_oc"}


def build_injection(kind: str, values: dict[str, Any], intermittent: tuple[float, float] | None = None) -> dict:
    """Injection as a plain dict (validated by the runner) from the form values."""
    fields = FIELDS[kind]
    injection: dict[str, Any] = {"type": kind}
    if "ecu" in fields:
        injection["ecu"] = values["ecu"]
    if "signal" in fields:
        injection["signal"] = values["signal"]
    if "pgn" in fields:
        injection["pgn"] = values["pgn"]
    if kind == "add_dtc":
        injection["dtc"] = {"spn": values["spn"], "fmi": values["fmi"]}
    elif kind in ("make_previously_active", "increment_oc"):
        injection.update(spn=values["spn"], fmi=values["fmi"])
    elif kind in DEFAULT_FMI:
        injection["dtc"] = {"spn": values["spn"], "fmi": values["fmi"]}
    elif kind == "out_of_range":
        injection["value"] = values["value"]
    elif kind == "low_supply_voltage":
        injection["volts"] = values["value"]
    if intermittent is not None and kind in CONDITION_TYPES:
        return {"type": "intermittent", "condition": injection, "on_s": intermittent[0], "off_s": intermittent[1]}
    return injection


class SimControlPanel(QGroupBox):
    def __init__(self, runner: Callable[[], ScenarioRunner | None], audit: AuditService,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._runner = runner
        self._audit = audit
        self.play_button = QPushButton()
        self.play_button.clicked.connect(self.toggle_pause)
        self.speed_combo = QComboBox()
        for speed in SPEEDS:
            self.speed_combo.addItem(f"×{speed:g}", speed)
        self.speed_combo.setCurrentIndex(self.speed_combo.findData(1.0))
        self.speed_combo.currentIndexChanged.connect(self._speed_changed)
        self.time_label = QLabel()
        transport = QHBoxLayout()
        transport.addWidget(self.play_button)
        transport.addWidget(self.speed_combo)
        transport.addWidget(self.time_label, 1)

        self.type_combo = QComboBox()
        for kind in INJECTION_TYPES:
            self.type_combo.addItem("", kind)
        self.type_combo.currentIndexChanged.connect(self._type_changed)
        self.ecu_combo = QComboBox()
        self.signal_combo = QComboBox()
        for name in ENCODINGS:
            self.signal_combo.addItem("", name)
        self.pgn_combo = QComboBox()
        for pgn in sorted({e.pgn for e in ENCODINGS.values()}):
            self.pgn_combo.addItem(str(pgn), pgn)
        self.spn_spin = QSpinBox()
        self.spn_spin.setRange(0, 0x7FFFF)
        self.spn_spin.setValue(102)
        self.fmi_spin = QSpinBox()
        self.fmi_spin.setRange(0, 31)
        self.value_spin = QDoubleSpinBox()
        self.value_spin.setRange(-300.0, 9000.0)
        self.value_spin.setDecimals(1)
        self.value_spin.setValue(17.0)
        self.intermittent_check = QCheckBox()
        self.on_spin = QDoubleSpinBox()
        self.off_spin = QDoubleSpinBox()
        for spin, value in ((self.on_spin, 2.0), (self.off_spin, 3.0)):
            spin.setRange(0.5, 600.0)
            spin.setValue(value)
        self.inject_button = QPushButton()
        self.inject_button.setProperty("primary", True)
        self.inject_button.clicked.connect(self.inject)
        self.active_list = QListWidget()
        self.remove_button = QPushButton()
        self.remove_button.clicked.connect(self.remove_selected)
        self.status = QLabel()
        self.status.setWordWrap(True)

        self._labels = {key: QLabel() for key in ("type", "ecu", "signal", "pgn", "spn", "fmi", "value", "on", "off")}
        self.form = QFormLayout()
        self.form.addRow(self._labels["type"], self.type_combo)
        self._rows: dict[str, QWidget] = {"ecu": self.ecu_combo, "signal": self.signal_combo, "pgn": self.pgn_combo,
                                          "spn": self.spn_spin, "fmi": self.fmi_spin, "value": self.value_spin}
        for key, widget in self._rows.items():
            self.form.addRow(self._labels[key], widget)
        self.form.addRow(self.intermittent_check)
        intermittent = QHBoxLayout()
        intermittent.addWidget(self._labels["on"])
        intermittent.addWidget(self.on_spin)
        intermittent.addWidget(self._labels["off"])
        intermittent.addWidget(self.off_spin)
        self.form.addRow(intermittent)

        layout = QVBoxLayout(self)
        layout.addLayout(transport)
        layout.addLayout(self.form)
        layout.addWidget(self.inject_button)
        layout.addWidget(self.status)
        layout.addWidget(self.active_list, 1)
        layout.addWidget(self.remove_button)
        self.retranslate_ui()
        self._type_changed()

    @property
    def runner(self) -> ScenarioRunner | None:
        return self._runner()

    def set_ecus(self, keys: list[str]) -> None:
        current = self.ecu_combo.currentData()
        self.ecu_combo.clear()
        for key in keys:
            self.ecu_combo.addItem(tr(f"sim_control.ecu.{key}") if key in ("engine", "transmission", "ebs", "body", "air")
                                   else key, key)
        if current is not None:
            self.ecu_combo.setCurrentIndex(max(0, self.ecu_combo.findData(current)))

    def _type_changed(self) -> None:
        kind = self.type_combo.currentData()
        fields = FIELDS.get(kind, ())
        for key, widget in self._rows.items():
            self.form.setRowVisible(widget, key in fields)
        if kind in DEFAULT_FMI:
            self.fmi_spin.setValue(DEFAULT_FMI[kind])
        self.intermittent_check.setEnabled(kind in CONDITION_TYPES)

    def form_values(self) -> dict[str, Any]:
        return {"ecu": self.ecu_combo.currentData(), "signal": self.signal_combo.currentData(),
                "pgn": self.pgn_combo.currentData(), "spn": self.spn_spin.value(), "fmi": self.fmi_spin.value(),
                "value": self.value_spin.value()}

    def inject(self) -> int | None:
        runner = self.runner
        if runner is None:
            return None
        kind = self.type_combo.currentData()
        intermittent = (self.on_spin.value(), self.off_spin.value()) if self.intermittent_check.isChecked() else None
        injection = build_injection(kind, self.form_values(), intermittent)
        try:
            injection_id = runner.inject(injection)
        except (ValueError, KeyError) as exc:
            self.status.setText(tr("sim_control.invalid", error=str(exc).splitlines()[0]))
            return None
        self._audit.record(AuditCategory.USER_ACTION, "simulator_injection",
                           {"scenario_id": runner.scenario.scenario_id, "injection": injection,
                            "sim_time_s": round(runner.sim_time, 1)})
        self.status.setText(tr("sim_control.injected", kind=tr(f"sim_control.type.{kind}")))
        self.refresh()
        return injection_id

    def remove_selected(self) -> None:
        runner, item = self.runner, self.active_list.currentItem()
        if runner is None or item is None:
            return
        injection_id = item.data(Qt.ItemDataRole.UserRole)
        runner.remove(injection_id)
        self._audit.record(AuditCategory.USER_ACTION, "simulator_injection_removed",
                           {"scenario_id": runner.scenario.scenario_id, "injection_id": injection_id})
        self.refresh()

    def toggle_pause(self) -> None:
        runner = self.runner
        if runner is None:
            return
        runner.resume() if runner.paused else runner.pause()
        self._audit.record(AuditCategory.USER_ACTION, "simulator_paused" if runner.paused else "simulator_resumed",
                           {"sim_time_s": round(runner.sim_time, 1)})
        self.refresh()

    def _speed_changed(self) -> None:
        runner = self.runner
        if runner is not None:
            runner.set_speed(self.speed_combo.currentData())
            self._audit.record(AuditCategory.USER_ACTION, "simulator_speed", {"speed": runner.speed})

    def refresh(self) -> None:
        runner = self.runner
        self.setEnabled(runner is not None)
        if runner is None:
            self.time_label.clear()
            self.active_list.clear()
            return
        self.play_button.setText(tr("sim_control.play") if runner.paused else tr("sim_control.pause"))
        self.time_label.setText(tr("sim_control.time", seconds=f"{runner.sim_time:.0f}"))
        items = [(entry.id, entry.injection) for entry in runner.active_injections()]
        texts = [tr("sim_control.active_item", id=i, kind=tr(f"sim_control.type.{_kind(inj)}"),
                    target=_target(inj)) for i, inj in items]
        if [self.active_list.item(n).text() for n in range(self.active_list.count())] != texts:
            self.active_list.clear()
            for (injection_id, _), text in zip(items, texts, strict=True):
                item = QListWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, injection_id)
                self.active_list.addItem(item)

    def retranslate_ui(self) -> None:
        self.setTitle(tr("sim_control.title"))
        for key, label in self._labels.items():
            label.setText(tr(f"sim_control.field.{key}"))
        for index, kind in enumerate(INJECTION_TYPES):
            self.type_combo.setItemText(index, tr(f"sim_control.type.{kind}"))
        for index in range(self.signal_combo.count()):
            self.signal_combo.setItemText(index, tr(f"signal.{self.signal_combo.itemData(index)}"))
        self.intermittent_check.setText(tr("sim_control.intermittent"))
        self.inject_button.setText(tr("sim_control.inject"))
        self.remove_button.setText(tr("sim_control.remove"))
        self.refresh()


def _kind(injection: object) -> str:
    kind = getattr(injection, "type", "")
    return _kind(injection.condition) if kind == "intermittent" else kind  # type: ignore[attr-defined]


def _target(injection: object) -> str:
    if getattr(injection, "type", "") == "intermittent":
        return _target(injection.condition) + " ~"  # type: ignore[attr-defined]
    parts = [getattr(injection, name, None) for name in ("ecu", "signal")]
    if getattr(injection, "volts", None) is not None:
        parts.append(f"{injection.volts:g} V")  # type: ignore[attr-defined]
    return " / ".join(str(p) for p in parts if p) or "—"
