"""Design tokens: the only place where colours, radii, spacing, type sizes and motion timings are defined.

Style: a "Liquid Glass"-like look (translucent frosted surfaces over a soft colour backdrop, capsule controls,
system-style accent colours). Qt cannot blur what is behind a widget portably, so glass is imitated with
translucent fills, a light top highlight and a blurred backdrop painted by ``GlassBackdrop``.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import Theme


@dataclass(frozen=True)
class Tokens:
    # base
    window: str  # solid fallback behind the backdrop
    text: str
    text_secondary: str
    text_tertiary: str
    accent: str
    accent_text: str
    accent_soft: str  # translucent accent for selections
    # glass surfaces (rgba)
    glass: str  # cards
    glass_strong: str  # sidebar, status bar, inputs
    glass_border: str
    glass_highlight: str  # 1 px top edge light
    hover: str
    pressed: str
    separator: str
    input: str
    # status colours
    red: str
    orange: str
    green: str
    indigo: str
    gray: str
    # backdrop blobs (colour, relative x, relative y, relative radius)
    blobs: tuple[tuple[str, float, float, float], ...]
    backdrop_top: str
    backdrop_bottom: str
    chevron: str  # file in app/gui/design/assets


# Shared metrics
RADIUS_CARD = 18
RADIUS_CONTROL = 12
RADIUS_CAPSULE = 22  # half of the 44 px workshop control height: a full capsule
SPACING = 16
SIDEBAR_WIDTH = 248
FONT_TITLE_PT = 22
FONT_HEADLINE_PT = 13
FONT_CAPTION_PT = 9
FONT_STAT_PT = 17
MOTION_FAST_MS = 160
MOTION_MEDIUM_MS = 260

LIGHT = Tokens(
    window="#eef1f6",
    text="#1d1d1f",
    text_secondary="rgba(29, 29, 31, 0.62)",
    text_tertiary="rgba(29, 29, 31, 0.40)",
    accent="#007aff",
    accent_text="#ffffff",
    accent_soft="rgba(0, 122, 255, 0.16)",
    glass="rgba(255, 255, 255, 0.58)",
    glass_strong="rgba(255, 255, 255, 0.72)",
    glass_border="rgba(255, 255, 255, 0.85)",
    glass_highlight="rgba(255, 255, 255, 0.95)",
    hover="rgba(0, 0, 0, 0.05)",
    pressed="rgba(0, 0, 0, 0.10)",
    separator="rgba(0, 0, 0, 0.08)",
    input="rgba(255, 255, 255, 0.80)",
    red="#ff3b30",
    orange="#ff9500",
    green="#34c759",
    indigo="#5856d6",
    gray="#8e8e93",
    blobs=(
        ("#a5c8ff", 0.10, 0.15, 0.45),
        ("#ffd1e8", 0.85, 0.10, 0.40),
        ("#c9f2e3", 0.70, 0.85, 0.50),
        ("#e3d9ff", 0.25, 0.90, 0.40),
    ),
    backdrop_top="#f5f7fb",
    backdrop_bottom="#e7ebf3",
    chevron="chevron-light.svg",
)

DARK = Tokens(
    window="#14161b",
    text="#f5f5f7",
    text_secondary="rgba(245, 245, 247, 0.64)",
    text_tertiary="rgba(245, 245, 247, 0.40)",
    accent="#0a84ff",
    accent_text="#ffffff",
    accent_soft="rgba(10, 132, 255, 0.28)",
    glass="rgba(44, 46, 54, 0.55)",
    glass_strong="rgba(36, 38, 46, 0.72)",
    glass_border="rgba(255, 255, 255, 0.10)",
    glass_highlight="rgba(255, 255, 255, 0.16)",
    hover="rgba(255, 255, 255, 0.07)",
    pressed="rgba(255, 255, 255, 0.12)",
    separator="rgba(255, 255, 255, 0.08)",
    input="rgba(255, 255, 255, 0.07)",
    red="#ff453a",
    orange="#ff9f0a",
    green="#30d158",
    indigo="#5e5ce6",
    gray="#8e8e93",
    blobs=(
        ("#1d3f7a", 0.10, 0.15, 0.50),
        ("#4a2350", 0.85, 0.10, 0.45),
        ("#123f3a", 0.70, 0.85, 0.50),
        ("#2b2a5e", 0.25, 0.90, 0.45),
    ),
    backdrop_top="#171a21",
    backdrop_bottom="#0e1014",
    chevron="chevron-dark.svg",
)

_BY_THEME = {Theme.LIGHT: LIGHT, Theme.DARK: DARK}
_current: Tokens = DARK


def tokens_for(theme: Theme) -> Tokens:
    return _BY_THEME[Theme(theme)]


def set_current(theme: Theme) -> None:
    global _current
    _current = tokens_for(theme)


def current() -> Tokens:
    return _current
