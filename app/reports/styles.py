"""Report styles (stage 12): A4 page geometry, the embedded font family and the paragraph/table styles."""

from __future__ import annotations

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, StyleSheet1
from reportlab.lib.units import mm

from app.reports.fonts import FAMILY, register_fonts

PAGE_SIZE = A4
MARGIN = 16 * mm

INK = colors.HexColor("#1d1d1f")
MUTED = colors.HexColor("#6b7280")
RULE = colors.HexColor("#d0d5dd")
HEAD_BG = colors.HexColor("#1f6fc4")
ACTIVE = colors.HexColor("#b42318")
PREVIOUS = colors.HexColor("#b54708")

SEVERITY_COLORS = {
    "safety-critical": colors.HexColor("#b42318"),
    "critical": colors.HexColor("#b42318"),
    "warning": colors.HexColor("#b54708"),
    "informational": colors.HexColor("#1f6fc4"),
}


def build_styles() -> StyleSheet1:
    base = register_fonts()
    bold = f"{base}-Bold"
    italic = f"{base}-Italic"
    sheet = StyleSheet1()
    sheet.add(ParagraphStyle("Body", fontName=base, fontSize=9, leading=12, textColor=INK, alignment=TA_LEFT))
    sheet.add(ParagraphStyle("Small", fontName=base, fontSize=7.5, leading=10, textColor=MUTED))
    sheet.add(ParagraphStyle("Title", fontName=bold, fontSize=18, leading=22, textColor=INK))
    sheet.add(ParagraphStyle("Workshop", fontName=bold, fontSize=12, leading=15, textColor=INK))
    sheet.add(ParagraphStyle("Section", fontName=bold, fontSize=11, leading=14, textColor=HEAD_BG,
                             spaceBefore=8, spaceAfter=3))
    sheet.add(ParagraphStyle("Cell", fontName=base, fontSize=8, leading=10, textColor=INK))
    sheet.add(ParagraphStyle("CellBold", fontName=bold, fontSize=8, leading=10, textColor=INK))
    sheet.add(ParagraphStyle("CellHead", fontName=bold, fontSize=8, leading=10, textColor=colors.white))
    sheet.add(ParagraphStyle("Disclaimer", fontName=italic, fontSize=8, leading=11, textColor=MUTED))
    sheet.add(ParagraphStyle("Center", fontName=base, fontSize=9, leading=12, textColor=INK, alignment=TA_CENTER))
    sheet.add(ParagraphStyle("Watermark", fontName=bold, fontSize=40, textColor=colors.Color(0.85, 0.2, 0.2, 0.18),
                             alignment=TA_CENTER))
    return sheet


def family() -> str:
    return FAMILY
