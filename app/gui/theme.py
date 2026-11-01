"""Dark and light themes with large, workshop-friendly controls, built from the design tokens.

Look: "Liquid Glass" trial — translucent frosted cards over a soft backdrop, capsule buttons, system-style accent.
The palette holds solid colours (dialogs, native parts); the stylesheet below styles every widget from the tokens.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from app.core.config import Theme
from app.gui.design import tokens as tk

ASSETS_DIR = Path(__file__).resolve().parent / "design" / "assets"

MIN_CONTROL_HEIGHT_PX = 44
BASE_FONT_POINT_SIZE = 11
# Preferred UI fonts (first available wins); all cover French accents.
FONT_FAMILIES = ["SF Pro Text", "Segoe UI Variable Text", "Segoe UI", "Noto Sans", "DejaVu Sans", "Arial"]

_COLORS: dict[Theme, dict[QPalette.ColorRole, str]] = {
    Theme.DARK: {
        QPalette.ColorRole.Window: "#14161b",
        QPalette.ColorRole.WindowText: "#f5f5f7",
        QPalette.ColorRole.Base: "#1c1e24",
        QPalette.ColorRole.AlternateBase: "#22252c",
        QPalette.ColorRole.Text: "#f5f5f7",
        QPalette.ColorRole.Button: "#2a2d35",
        QPalette.ColorRole.ButtonText: "#f5f5f7",
        QPalette.ColorRole.Highlight: "#0a84ff",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: "#2a2d35",
        QPalette.ColorRole.ToolTipText: "#f5f5f7",
        QPalette.ColorRole.PlaceholderText: "#8e8e93",
    },
    Theme.LIGHT: {
        QPalette.ColorRole.Window: "#eef1f6",
        QPalette.ColorRole.WindowText: "#1d1d1f",
        QPalette.ColorRole.Base: "#ffffff",
        QPalette.ColorRole.AlternateBase: "#f4f5f8",
        QPalette.ColorRole.Text: "#1d1d1f",
        QPalette.ColorRole.Button: "#ffffff",
        QPalette.ColorRole.ButtonText: "#1d1d1f",
        QPalette.ColorRole.Highlight: "#007aff",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: "#ffffff",
        QPalette.ColorRole.ToolTipText: "#1d1d1f",
        QPalette.ColorRole.PlaceholderText: "#8e8e93",
    },
}


def build_stylesheet(t: tk.Tokens) -> str:
    h = MIN_CONTROL_HEIGHT_PX
    chevron = (ASSETS_DIR / t.chevron).as_posix()
    return f"""
QWidget {{ color: {t.text}; }}
QMainWindow {{ background: {t.backdrop_top}; }}
QDialog {{ background: {t.window}; }}
QToolTip {{ background: {t.glass_strong}; color: {t.text}; border: 1px solid {t.glass_border};
    border-radius: 8px; padding: 6px 8px; }}

/* ---- surfaces ---- */
QTabWidget::pane {{ border: none; background: transparent; }}
QStackedWidget, QTabWidget > QWidget, QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; }}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:vertical {{ height: 10px; }}
QSplitter::handle:horizontal {{ width: 10px; }}
QGroupBox, QFrame#glassCard {{
    background: {t.glass};
    border: 1px solid {t.glass_border};
    border-top-color: {t.glass_highlight};
    border-radius: {tk.RADIUS_CARD}px;
}}
QGroupBox {{ margin-top: 30px; padding: 14px 14px 12px 14px; font-weight: 600; }}
QGroupBox::title {{
    subcontrol-origin: margin; subcontrol-position: top left; left: 6px; top: 2px;
    padding: 0 4px; color: {t.text}; font-size: {tk.FONT_HEADLINE_PT}pt; font-weight: 600;
}}
QGroupBox QLabel {{ background: transparent; font-weight: 400; }}
QFrame#sidebar, QFrame#statusStrip {{
    background: {t.glass_strong};
    border: 1px solid {t.glass_border};
    border-top-color: {t.glass_highlight};
    border-radius: {tk.RADIUS_CARD}px;
}}
QStatusBar {{ background: transparent; border: none; }}
QStatusBar::item {{ border: none; }}
QMenuBar {{ background: transparent; padding: 2px 6px; }}
QMenuBar::item {{ padding: 4px 10px; border-radius: 6px; background: transparent; }}
QMenuBar::item:selected {{ background: {t.hover}; }}
QMenu {{ background: {t.glass_strong}; border: 1px solid {t.glass_border}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {t.accent}; color: {t.accent_text}; }}

/* ---- controls: 44 px workshop height, capsules ---- */
QPushButton, QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
    min-height: {h}px;
    padding: 0 16px;
}}
QPushButton {{
    background: {t.input};
    border: 1px solid {t.glass_border};
    border-radius: {tk.RADIUS_CAPSULE}px;
    font-weight: 600;
}}
QPushButton:hover {{ background: {t.hover}; }}
QPushButton:pressed {{ background: {t.pressed}; }}
QPushButton:disabled {{ color: {t.text_tertiary}; }}
QPushButton[primary="true"] {{ background: {t.accent}; color: {t.accent_text}; border: none; }}
QPushButton[primary="true"]:hover {{ background: {t.accent}; border: 2px solid {t.accent_soft}; }}
QPushButton[destructive="true"] {{ background: {t.red}; color: #ffffff; border: none; }}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
    background: {t.input};
    border: 1px solid {t.separator};
    border-radius: {tk.RADIUS_CONTROL}px;
    selection-background-color: {t.accent};
}}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{ border: 2px solid {t.accent}; }}
QComboBox::drop-down {{ border: none; width: 30px; }}
QComboBox::down-arrow {{ image: url({chevron}); width: 12px; height: 12px; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    border: none; width: 22px; background: transparent; }}

/* ---- segmented control (inner view switchers) ---- */
QTabWidget#segmentedHost::pane {{ border: none; background: transparent; top: 6px; }}
QTabBar#segmented {{ background: transparent; }}
QTabBar#segmented::tab {{
    background: {t.glass_strong}; color: {t.text}; border: 1px solid {t.glass_border};
    min-height: 34px; padding: 0 22px; margin: 0; font-weight: 600;
}}
QTabBar#segmented::tab:first {{ border-top-left-radius: 10px; border-bottom-left-radius: 10px; }}
QTabBar#segmented::tab:last {{ border-top-right-radius: 10px; border-bottom-right-radius: 10px; }}
QTabBar#segmented::tab:only-one {{ border-radius: 10px; }}
QTabBar#segmented::tab:selected {{ background: {t.accent}; color: {t.accent_text}; border-color: {t.accent}; }}
QTabBar#segmented::tab:hover:!selected {{ background: {t.input}; }}
QComboBox QAbstractItemView {{
    background: {t.glass_strong}; border: 1px solid {t.glass_border}; border-radius: 10px;
    selection-background-color: {t.accent}; selection-color: {t.accent_text}; padding: 4px; outline: none;
}}
QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 20px; height: 20px; border-radius: 6px; border: 1px solid {t.separator};
    background: {t.input}; }}
QCheckBox::indicator:checked {{ background: {t.accent}; border-color: {t.accent}; }}

/* ---- tables ---- */
QTableView, QTableWidget {{
    background: transparent;
    alternate-background-color: {t.hover};
    border: none;
    gridline-color: transparent;
    selection-background-color: {t.accent_soft};
    selection-color: {t.text};
    outline: none;
}}
QTableView::item {{ padding: 0 8px; border: none; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
    background: transparent; color: {t.text_secondary}; border: none;
    border-bottom: 1px solid {t.separator}; padding: 6px 8px; font-weight: 600; font-size: {tk.FONT_CAPTION_PT + 1}pt;
}}
QTableCornerButton::section {{ background: transparent; border: none; }}

/* ---- scroll bars: thin, rounded ---- */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {t.pressed}; border-radius: 3px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: {t.text_tertiary}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: none; border: none; width: 0; height: 0; }}

/* ---- typography roles ---- */
QLabel {{ background: transparent; }}
QLabel#placeholderTitle, QLabel#pageTitle {{ font-size: {tk.FONT_TITLE_PT}pt; font-weight: 700; }}
QLabel#secondary, QLabel#caption {{ color: {t.text_secondary}; }}
QLabel#caption {{ font-size: {tk.FONT_CAPTION_PT}pt; font-weight: 600; }}
QLabel#statusValue {{ font-size: {tk.FONT_STAT_PT}pt; font-weight: 600; }}
QLabel#statusName {{ color: {t.text_secondary}; font-size: {tk.FONT_CAPTION_PT + 1}pt; }}
QLabel#busWarnings[alert="true"] {{
    background: {t.red}; color: #ffffff; padding: 6px 12px; border-radius: 10px; font-weight: 600; }}
QLabel#busWarnings[alert="false"] {{ color: {t.green}; font-weight: 600; }}

/* ---- mode pill (status bar) ---- */
QLabel#modeIndicator {{
    font-weight: 700; padding: 5px 14px; border-radius: 13px; color: #ffffff; background: {t.gray};
}}
QLabel#modeIndicator[mode="simulation"] {{ background: {t.indigo}; }}
QLabel#modeIndicator[mode="listen_only"] {{ background: {t.green}; }}

/* ---- sidebar ---- */
QLabel#sidebarTitle {{ font-size: 15pt; font-weight: 700; }}
QLabel#sidebarGroup {{ color: {t.text_tertiary}; font-size: {tk.FONT_CAPTION_PT}pt; font-weight: 700;
    padding: 10px 12px 2px 12px; }}
QPushButton#navItem {{
    background: transparent; border: none; border-radius: {tk.RADIUS_CONTROL}px;
    text-align: left; padding: 0 12px 0 44px; font-weight: 500; min-height: 38px;
}}
QPushButton#navItem:hover {{ background: {t.hover}; }}
QPushButton#navItem:checked {{ color: {t.accent_text}; font-weight: 600; background: transparent; }}
QWidget#navPill {{ background: {t.accent}; border-radius: {tk.RADIUS_CONTROL}px; }}
"""


def build_palette(theme: Theme) -> QPalette:
    palette = QPalette()
    for role, color in _COLORS[Theme(theme)].items():
        palette.setColor(role, QColor(color))
    return palette


def apply_theme(app: QApplication, theme: Theme) -> None:
    tk.set_current(theme)
    app.setStyle("Fusion")
    app.setPalette(build_palette(theme))
    font = QFont(app.font())
    font.setFamilies([*FONT_FAMILIES, font.family()])
    font.setPointSize(BASE_FONT_POINT_SIZE)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    app.setFont(font)
    app.setStyleSheet(build_stylesheet(tk.current()))
