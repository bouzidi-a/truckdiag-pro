"""Schematic pinout of a diagnostic connector, plus the pin table.

The drawing is schematic only: pin positions are not to scale, the technician must check the letters moulded on
the connector face. OEM-defined / unverified pins are drawn with a dashed purple ring ("verify with OEM wiring
diagram"); pins used by the selected cable are highlighted with the colour of their worst finding.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from app.communication.connectors.model import DiagnosticConnector, SignalClass
from app.communication.connectors.validation import Severity
from app.gui.connector_texts import (
    OK_COLOR,
    SEVERITY_COLORS,
    SIGNAL_COLORS,
    pin_function,
    signal_class_name,
    verification_text,
)
from app.i18n import tr

PIN_RADIUS = 15.0
_PIN_COLUMNS = ("pinout.col.pin", "pinout.col.function", "pinout.col.channel", "pinout.col.verification")


class PinoutDrawing(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.connector: DiagnosticConnector | None = None
        self.used: dict[str, Severity | None] = {}  # pin -> worst finding (None = used, no finding)
        self._positions: dict[str, QPointF] = {}
        self.setMouseTracking(True)
        self.setMinimumSize(220, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(260, 220)

    def set_connector(self, connector: DiagnosticConnector | None) -> None:
        self.connector = connector
        self.used = {}
        self.update()

    def set_used_pins(self, used: dict[str, Severity | None]) -> None:
        self.used = dict(used)
        self.update()

    def _layout(self) -> dict[str, QPointF]:
        positions: dict[str, QPointF] = {}
        if self.connector is None or not self.connector.pin_map:
            return positions
        pins = [p.pin for p in self.connector.pin_map]
        cx, cy = self.width() / 2, self.height() / 2
        if len(pins) == 9:
            # Schematic 9-pin round layout: A in the centre, B … J clockwise around it.
            radius = min(self.width(), self.height()) / 2 - PIN_RADIUS - 14
            positions[pins[0]] = QPointF(cx, cy)
            for index, pin in enumerate(pins[1:]):
                angle = -math.pi / 2 + index * 2 * math.pi / 8
                positions[pin] = QPointF(cx + radius * math.cos(angle), cy + radius * math.sin(angle))
        else:
            per_row = math.ceil(len(pins) / 2)
            step = (self.width() - 2 * PIN_RADIUS - 20) / max(per_row - 1, 1)
            for index, pin in enumerate(pins):
                row, column = divmod(index, per_row)
                x = 10 + PIN_RADIUS + column * step + (step / 2 if row else 0)
                positions[pin] = QPointF(x, cy + (row - 0.5) * 3 * PIN_RADIUS)
        return positions

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        text_color = self.palette().windowText().color()
        self._positions = self._layout()
        if not self._positions:
            painter.setPen(text_color)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, tr("pinout.no_pinout"))
            painter.end()
            return
        assert self.connector is not None
        if len(self._positions) == 9:
            outline = min(self.width(), self.height()) / 2 - 4
            painter.setPen(QPen(text_color, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(self.width() / 2, self.height() / 2), outline, outline)
        for pin in self.connector.pin_map:
            center = self._positions[pin.pin]
            fill = QColor(SIGNAL_COLORS[pin.signal_class])
            painter.setBrush(fill)
            if pin.pin in self.used:
                severity = self.used[pin.pin]
                ring = QColor(SEVERITY_COLORS[severity] if severity is not None else OK_COLOR)
                painter.setPen(QPen(ring, 4))
                painter.drawEllipse(center, PIN_RADIUS + 4, PIN_RADIUS + 4)
            pen = QPen(QColor(SIGNAL_COLORS[SignalClass.OEM_DEFINED]) if pin.needs_oem_verification else text_color, 2)
            if pin.needs_oem_verification:
                pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawEllipse(center, PIN_RADIUS, PIN_RADIUS)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(QRectF(center.x() - PIN_RADIUS, center.y() - PIN_RADIUS, 2 * PIN_RADIUS, 2 * PIN_RADIUS),
                             Qt.AlignmentFlag.AlignCenter, pin.pin)
        painter.end()

    def pin_at(self, point: QPointF) -> str | None:
        for pin, center in self._positions.items():
            if (point - center).manhattanLength() <= 2 * PIN_RADIUS:
                return pin
        return None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        pin_id = self.pin_at(event.position())
        if pin_id is None or self.connector is None:
            QToolTip.hideText()
            return
        pin = self.connector.pin(pin_id)
        assert pin is not None
        QToolTip.showText(event.globalPosition().toPoint(), tooltip_for(pin_id, self.connector), self)


def tooltip_for(pin_id: str, connector: DiagnosticConnector) -> str:
    pin = connector.pin(pin_id)
    assert pin is not None
    return tr("pinout.tooltip", pin=pin.pin, function=pin_function(pin), signal=signal_class_name(pin.signal_class),
              verification=verification_text(pin))


class PinoutDiagram(QWidget):
    """Drawing + schematic note + pin table."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.drawing = PinoutDrawing()
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName("pinoutNote")
        self.table = QTableWidget(0, len(_PIN_COLUMNS))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.drawing, 2)
        layout.addWidget(self.note)
        layout.addWidget(self.table, 3)
        self.retranslate_ui()

    @property
    def connector(self) -> DiagnosticConnector | None:
        return self.drawing.connector

    def set_connector(self, connector: DiagnosticConnector | None) -> None:
        self.drawing.set_connector(connector)
        self._fill_table()

    def set_used_pins(self, used: dict[str, Severity | None]) -> None:
        self.drawing.set_used_pins(used)

    def _fill_table(self) -> None:
        pins = self.connector.pin_map if self.connector else ()
        self.table.setRowCount(len(pins))
        for row, pin in enumerate(pins):
            values = (pin.pin, pin_function(pin), pin.channel or "—", verification_text(pin))
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if pin.needs_oem_verification:
                    item.setForeground(QColor(SEVERITY_COLORS[Severity.WARNING]))
                self.table.setItem(row, column, item)

    def retranslate_ui(self) -> None:
        self.note.setText(tr("pinout.schematic_note"))
        self.table.setHorizontalHeaderLabels([tr(key) for key in _PIN_COLUMNS])
        self._fill_table()
        self.drawing.update()
