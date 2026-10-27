"""Data-path diagram: Truck ECUs → CAN bus → connector → adapter cable → diagnostic interface → PC application.

Grey when not connected, green when connected; a segment found faulty by a connection test is drawn red.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from app.gui.connector_texts import OK_COLOR, SEVERITY_COLORS
from app.communication.connectors.validation import Severity
from app.i18n import tr
from app.services.connector_tests import PathSegment

SEGMENTS = tuple(PathSegment)
IDLE_COLOR = "#8a929c"


class DataPathDiagram(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.connected = False
        self.broken: PathSegment | None = None
        self.connector_label = ""
        self.setMinimumHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(900, 72)

    def set_state(self, connected: bool, broken: PathSegment | None = None) -> None:
        self.connected, self.broken = connected, broken
        self.update()

    def set_connector_label(self, text: str) -> None:
        self.connector_label = text
        self.update()

    def segment_text(self, segment: PathSegment) -> str:
        if segment is PathSegment.CONNECTOR and self.connector_label:
            return self.connector_label
        return tr(f"path.{segment.value}")

    def segment_color(self, segment: PathSegment) -> str:
        if segment is self.broken:
            return SEVERITY_COLORS[Severity.DANGER]
        return OK_COLOR if self.connected else IDLE_COLOR

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        count = len(SEGMENTS)
        gap = 22.0
        width = (self.width() - gap * (count - 1) - 2) / count
        height = self.height() - 8.0
        text_color = self.palette().windowText().color()
        for index, segment in enumerate(SEGMENTS):
            x = 1 + index * (width + gap)
            rect = QRectF(x, 4, width, height)
            color = QColor(self.segment_color(segment))
            painter.setPen(QPen(color, 3 if segment is self.broken else 2))
            fill = QColor(color)
            fill.setAlpha(40)
            painter.setBrush(fill)
            painter.drawRoundedRect(rect, 8, 8)
            painter.setPen(text_color)
            painter.drawText(rect.adjusted(4, 2, -4, -2), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                             self.segment_text(segment))
            if index < count - 1:
                arrow_color = QColor(self.segment_color(SEGMENTS[index + 1]) if self.broken is SEGMENTS[index + 1]
                                     else self.segment_color(segment))
                painter.setPen(QPen(arrow_color, 2))
                y = 4 + height / 2
                start, end = x + width + 3, x + width + gap - 3
                painter.drawLine(int(start), int(y), int(end), int(y))
                painter.drawLine(int(end), int(y), int(end - 6), int(y - 5))
                painter.drawLine(int(end), int(y), int(end - 6), int(y + 5))
        painter.end()
