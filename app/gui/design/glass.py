"""Glass surfaces: the blurred colour backdrop, glass cards and the sidebar with its sliding selection pill."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPaintEvent, QPixmap, QRadialGradient
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.gui.design import tokens as tk

_BACKDROP_SCALE = 8  # paint the blobs at 1/8 size, then scale up smoothly: a cheap, soft blur


class GlassBackdrop(QWidget):
    """Window background: vertical gradient plus large soft colour blobs (what the glass appears to blur)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self._cache: QPixmap | None = None
        self._cache_key: tuple[QSize, tk.Tokens] | None = None

    def refresh_theme(self) -> None:
        self._cache = None
        self.update()

    def _render(self, size: QSize, t: tk.Tokens) -> QPixmap:
        small = QSize(max(1, size.width() // _BACKDROP_SCALE), max(1, size.height() // _BACKDROP_SCALE))
        pixmap = QPixmap(small)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        gradient = QLinearGradient(0, 0, 0, small.height())
        gradient.setColorAt(0, QColor(t.backdrop_top))
        gradient.setColorAt(1, QColor(t.backdrop_bottom))
        painter.fillRect(pixmap.rect(), gradient)
        diagonal = (small.width() ** 2 + small.height() ** 2) ** 0.5
        for color, rx, ry, rr in t.blobs:
            center = QPointF(rx * small.width(), ry * small.height())
            radius = rr * diagonal
            blob = QRadialGradient(center, radius)
            inner, outer = QColor(color), QColor(color)
            inner.setAlpha(230)
            outer.setAlpha(0)
            blob.setColorAt(0, inner)
            blob.setColorAt(1, outer)
            painter.fillRect(pixmap.rect(), blob)
        painter.end()
        return pixmap.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        t = tk.current()
        key = (self.size(), t)
        if self._cache is None or self._cache_key != key:
            self._cache = self._render(self.size(), t)
            self._cache_key = key
        QPainter(self).drawPixmap(0, 0, self._cache)


class GlassCard(QFrame):
    """A frosted panel. Styled by the stylesheet (object name ``glassCard``)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("glassCard")


class NavIcon(QWidget):
    """Small rounded tile with a letter, coloured per section (sidebar icon)."""

    def __init__(self, color: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.color = color
        self.letter = ""
        self.setFixedSize(26, 26)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 7, 7)
        gradient = QLinearGradient(0, 0, 0, self.height())
        top = QColor(self.color)
        gradient.setColorAt(0, top.lighter(118))
        gradient.setColorAt(1, top)
        painter.fillPath(path, gradient)
        font = QFont(self.font())
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.letter)


class Sidebar(QFrame):
    """Glass sidebar: grouped navigation buttons with a selection pill that slides between items."""

    current_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(tk.SIDEBAR_WIDTH)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(10, 16, 10, 12)
        self._layout.setSpacing(2)
        self.title = QLabel()
        self.title.setObjectName("sidebarTitle")
        self.subtitle = QLabel()
        self.subtitle.setObjectName("caption")
        header = QVBoxLayout()
        header.setContentsMargins(12, 0, 12, 10)
        header.setSpacing(0)
        header.addWidget(self.title)
        header.addWidget(self.subtitle)
        self._layout.addLayout(header)
        self._pill = QWidget(self)
        self._pill.setObjectName("navPill")
        self._pill.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._pill.hide()
        self._pill.lower()
        self._animation = QPropertyAnimation(self._pill, b"geometry", self)
        self._animation.setDuration(tk.MOTION_MEDIUM_MS)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        self.icons: dict[str, NavIcon] = {}
        self.group_labels: dict[str, QLabel] = {}
        self._current: str | None = None

    def add_group(self, key: str) -> None:
        label = QLabel()
        label.setObjectName("sidebarGroup")
        self.group_labels[key] = label
        self._layout.addWidget(label)

    def add_item(self, key: str, color: str) -> None:
        button = QPushButton()
        button.setObjectName("navItem")
        button.setCheckable(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        icon = NavIcon(color, button)
        icon.move(8, 6)
        button.clicked.connect(lambda _checked=False, k=key: self.set_current(k, user=True))
        self._group.addButton(button)
        self.buttons[key] = button
        self.icons[key] = icon
        self._layout.addWidget(button)

    def add_stretch(self) -> None:
        self._layout.addStretch(1)

    def set_texts(self, texts: Callable[[str], str]) -> None:
        for key, button in self.buttons.items():
            text = texts(key)
            button.setText(text)
            self.icons[key].letter = text.replace("&&", "&")[:1].upper()
            self.icons[key].update()

    @property
    def current(self) -> str | None:
        return self._current

    def set_current(self, key: str, user: bool = False, animate: bool = True) -> None:
        button = self.buttons[key]
        button.setChecked(True)
        changed = key != self._current
        self._current = key
        self._move_pill(animate and self._pill.isVisible())
        if changed and user:
            self.current_changed.emit(key)

    def _move_pill(self, animate: bool) -> None:
        if self._current is None:
            return
        target = self.buttons[self._current].geometry()
        if target.isEmpty():
            return  # not laid out yet; resizeEvent places it
        self._pill.show()
        self._pill.lower()
        if animate:
            self._animation.stop()
            self._animation.setStartValue(self._pill.geometry())
            self._animation.setEndValue(QRect(target))
            self._animation.start()
        else:
            self._pill.setGeometry(target)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._move_pill(animate=False)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._move_pill(animate=False)
