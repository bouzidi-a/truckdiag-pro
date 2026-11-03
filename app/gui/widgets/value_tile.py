"""Large dashboard tile: name, value, unit and a status line (stage 06), readable from 1–2 m.

A stale value is greyed with its age and never looks current; a missing one shows "—" with the reason; an error /
not-available / out-of-range value says so plainly.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy, QVBoxLayout, QWidget

from app.gui.design.glass import GlassCard
from app.i18n import tr
from app.protocols.j1939.signals import SignalStatus
from app.services.live_decoder import LiveSignal

VALUE_POINT_SIZE = 30
TEXT_POINT_SIZE = 17  # tiles that show words (interface name, connection) rather than numbers
STATUS_COLORS = {
    SignalStatus.OK: "",
    SignalStatus.OUT_OF_RANGE: "#b54708",
    SignalStatus.STALE: "#8a929c",
    SignalStatus.MISSING: "#8a929c",
    SignalStatus.NOT_AVAILABLE: "#8a929c",
    SignalStatus.ERROR: "#b42318",
}


def status_text(signal: LiveSignal) -> str:
    if signal.status is SignalStatus.STALE:
        return tr("live.status.stale_age", seconds=f"{signal.age_s or 0:.0f}")
    if signal.status is SignalStatus.MISSING:
        return tr("live.status.missing_reason")
    return tr(f"live.status.{signal.status.value}")


def value_text(signal: LiveSignal) -> str:
    if signal.value is None or signal.status in (SignalStatus.MISSING, SignalStatus.ERROR, SignalStatus.NOT_AVAILABLE):
        return "—"
    shown, _unit = signal.definition.display(signal.value)
    return f"{shown:.{signal.definition.decimals}f}"


class ValueTile(GlassCard):
    def __init__(self, title_key: str, compact: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.title_key = title_key
        self.title = QLabel()
        self.title.setObjectName("secondary")
        self.value = QLabel("—")
        self.value.setObjectName("tileValue")
        font = self.value.font()
        font.setPointSize(TEXT_POINT_SIZE if compact else VALUE_POINT_SIZE)
        font.setBold(True)
        self.value.setFont(font)
        self.unit = QLabel()
        self.status = QLabel()
        self.status.setWordWrap(True)
        for label in (self.title, self.value, self.unit, self.status):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.addWidget(self.title)
        layout.addWidget(self.value)
        layout.addWidget(self.unit)
        layout.addWidget(self.status)
        self.setMinimumHeight(150)
        self.retranslate_ui()

    def set_text(self, value: str, unit: str = "", status: str = "", color: str = "") -> None:
        self.value.setText(value)
        self.unit.setText(unit)
        self.status.setText(status)
        self.value.setStyleSheet(f"color:{color};" if color else "")
        self.status.setStyleSheet(f"color:{color};" if color else "")

    def set_signal(self, signal: LiveSignal | None) -> None:
        if signal is None:
            self.set_text("—", "", tr("live.status.not_defined"), STATUS_COLORS[SignalStatus.MISSING])
            return
        _, unit = signal.definition.display(0.0)
        status = status_text(signal) if signal.status is not SignalStatus.OK else ""
        self.set_text(value_text(signal), unit, status, STATUS_COLORS[signal.status])

    def retranslate_ui(self) -> None:
        self.title.setText(tr(self.title_key))
