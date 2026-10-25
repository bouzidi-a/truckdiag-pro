"""Dark and light themes with large, workshop-friendly controls."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from app.core.config import Theme

MIN_CONTROL_HEIGHT_PX = 44
BASE_FONT_POINT_SIZE = 11
# Preferred UI fonts (first available wins); all cover French accents.
FONT_FAMILIES = ["Segoe UI", "Noto Sans", "DejaVu Sans", "Arial"]

_COLORS: dict[Theme, dict[QPalette.ColorRole, str]] = {
    Theme.DARK: {
        QPalette.ColorRole.Window: "#1f2329",
        QPalette.ColorRole.WindowText: "#e6e8eb",
        QPalette.ColorRole.Base: "#15181c",
        QPalette.ColorRole.AlternateBase: "#262b32",
        QPalette.ColorRole.Text: "#e6e8eb",
        QPalette.ColorRole.Button: "#2c323a",
        QPalette.ColorRole.ButtonText: "#e6e8eb",
        QPalette.ColorRole.Highlight: "#2f7dd1",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: "#2c323a",
        QPalette.ColorRole.ToolTipText: "#e6e8eb",
        QPalette.ColorRole.PlaceholderText: "#8a929c",
    },
    Theme.LIGHT: {
        QPalette.ColorRole.Window: "#f3f4f6",
        QPalette.ColorRole.WindowText: "#1b1f24",
        QPalette.ColorRole.Base: "#ffffff",
        QPalette.ColorRole.AlternateBase: "#eceef1",
        QPalette.ColorRole.Text: "#1b1f24",
        QPalette.ColorRole.Button: "#e4e7eb",
        QPalette.ColorRole.ButtonText: "#1b1f24",
        QPalette.ColorRole.Highlight: "#1f6fc4",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: "#ffffff",
        QPalette.ColorRole.ToolTipText: "#1b1f24",
        QPalette.ColorRole.PlaceholderText: "#6b7280",
    },
}

_STYLESHEET = f"""
QPushButton, QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
    min-height: {MIN_CONTROL_HEIGHT_PX}px;
    padding: 0 12px;
}}
QTabBar::tab {{
    min-height: {MIN_CONTROL_HEIGHT_PX}px;
    padding: 0 14px;
}}
QLabel#modeIndicator {{
    font-weight: bold;
    padding: 4px 10px;
    border-radius: 4px;
    background: #6b7280;
    color: #ffffff;
}}
QLabel#placeholderTitle {{
    font-size: 18pt;
    font-weight: bold;
}}
"""


def build_palette(theme: Theme) -> QPalette:
    palette = QPalette()
    for role, color in _COLORS[Theme(theme)].items():
        palette.setColor(role, QColor(color))
    return palette


def apply_theme(app: QApplication, theme: Theme) -> None:
    app.setStyle("Fusion")
    app.setPalette(build_palette(theme))
    font = QFont(app.font())
    font.setFamilies([*FONT_FAMILIES, font.family()])
    font.setPointSize(BASE_FONT_POINT_SIZE)
    app.setFont(font)
    app.setStyleSheet(_STYLESHEET)
