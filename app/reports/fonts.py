"""Report fonts (stage 12).

A TrueType family is embedded (subset) in every PDF so French accents render correctly and the layout does not
depend on viewer fonts. We register Bitstream Vera, which ships with ReportLab (freely redistributable) and covers
the Latin text the reports need. A fuller font (DejaVu / Noto) can be dropped into ``app/reports/fonts/`` later
for scripts Vera does not cover (e.g. Arabic, D12); see ``_USER_FONTS``.
"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.fonts import addMapping
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

FAMILY = "TruckSans"
_FONTS_DIR = Path(__file__).resolve().parent / "fonts"

# Bitstream Vera variants bundled with ReportLab (found on its TTFSearchPath by file name).
_VERA = {"normal": "Vera.ttf", "bold": "VeraBd.ttf", "italic": "VeraIt.ttf", "boldItalic": "VeraBI.ttf"}

# Optional user-supplied fuller fonts (same four styles) take precedence if present.
_USER_FONTS = {"normal": "DejaVuSans.ttf", "bold": "DejaVuSans-Bold.ttf",
               "italic": "DejaVuSans-Oblique.ttf", "boldItalic": "DejaVuSans-BoldOblique.ttf"}

_registered = False


def _font_path(file_name: str) -> str:
    """Prefer a user font in app/reports/fonts/, else let ReportLab find its bundled Vera by name."""
    local = _FONTS_DIR / file_name
    return str(local) if local.exists() else file_name


def register_fonts() -> str:
    """Register the report font family once and return its base name."""
    global _registered
    if _registered:
        return FAMILY
    use_user = all((_FONTS_DIR / name).exists() for name in _USER_FONTS.values())
    files = _USER_FONTS if use_user else _VERA
    names = {"normal": FAMILY, "bold": f"{FAMILY}-Bold", "italic": f"{FAMILY}-Italic",
             "boldItalic": f"{FAMILY}-BoldItalic"}
    for style, file_name in files.items():
        pdfmetrics.registerFont(TTFont(names[style], _font_path(file_name)))
    addMapping(FAMILY, 0, 0, names["normal"])
    addMapping(FAMILY, 1, 0, names["bold"])
    addMapping(FAMILY, 0, 1, names["italic"])
    addMapping(FAMILY, 1, 1, names["boldItalic"])
    _registered = True
    return FAMILY
