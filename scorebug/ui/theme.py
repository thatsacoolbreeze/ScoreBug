"""Colours, fonts and the contrast rules (design spec section 4)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF

BAR_TOP = "#161D24"
BAR_BOTTOM = "#0E1318"
CELL_LINE = "#2A343D"
TEXT = "#F4F7F9"
DIM = "#93A1AD"
LIVE_RED = "#E4002B"
GOLD = "#FFC72C"
INK = "#0B0F13"          # dark text for very light team colours
PANEL = "#0E1318"

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
WEIGHTS = {"medium": "Medium", "semibold": "SemiBold", "bold": "Bold"}
_families: dict[str, tuple[str, str]] = {}


def load_fonts() -> None:
    """Register the bundled Barlow Condensed files. Needs a QGuiApplication."""
    if _families:
        return
    for key, suffix in WEIGHTS.items():
        font_id = QFontDatabase.addApplicationFont(str(FONT_DIR / f"BarlowCondensed-{suffix}.ttf"))
        names = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
        # names[-1] is the most specific family ("Barlow Condensed SemiBold")
        _families[key] = (names[-1] if names else "Arial Narrow", suffix)


@lru_cache(maxsize=256)
def _font(weight: str, px: int, spacing: float) -> QFont:
    load_fonts()
    family, style = _families[weight]
    font = QFont(family)
    font.setWeight({"medium": QFont.Weight.Medium, "semibold": QFont.Weight.DemiBold,
                    "bold": QFont.Weight.Bold}[weight])
    font.setPixelSize(px)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return font


def font(weight: str, px: float, spacing: float = 0.0) -> QFont:
    return QFont(_font(weight, max(6, round(px)), round(spacing, 2)))


@lru_cache(maxsize=256)
def _digit_width(key: str) -> float:
    f = QFont()
    f.fromString(key)
    fm = QFontMetricsF(f)
    return max(fm.horizontalAdvance(d) for d in "0123456789")


def digit_width(f: QFont) -> float:
    """Width of one fixed figure slot, so a changing score never moves."""
    return _digit_width(f.toString())


# ---------------------------------------------------------------- contrast
def _channel(value: float) -> float:
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def luminance(color: str | QColor) -> float:
    c = QColor(color)
    return 0.2126 * _channel(c.redF()) + 0.7152 * _channel(c.greenF()) + 0.0722 * _channel(c.blueF())


def contrast(a: str | QColor, b: str | QColor) -> float:
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def mix(a: str | QColor, b: str | QColor, t: float) -> QColor:
    x, y = QColor(a), QColor(b)
    return QColor(round(x.red() + (y.red() - x.red()) * t),
                  round(x.green() + (y.green() - x.green()) * t),
                  round(x.blue() + (y.blue() - x.blue()) * t))


@lru_cache(maxsize=512)
def _text_on(color: str) -> tuple[str, str]:
    white = "#FFFFFF"
    if contrast(white, color) >= 4.5:
        return QColor(color).name(), white
    # Very light colours (yellow, white, silver) keep their colour and take dark text.
    if contrast(white, color) < 2.6 and contrast(INK, color) >= 4.5:
        return QColor(color).name(), INK
    # Mid colours (orange, teal) are darkened only as far as white text needs.
    for step in range(1, 101):
        shade = mix(color, "#000000", step / 100)
        if contrast(white, shade) >= 4.5:
            return shade.name(), white
    return "#000000", white


def text_on(color: str) -> tuple[QColor, QColor]:
    """(background, text) for a team colour: the text reaches at least 4.5:1."""
    bg, fg = _text_on(QColor(color).name())
    return QColor(bg), QColor(fg)


def dim_on(background: str | QColor, text: str | QColor, amount: float) -> QColor:
    """``text`` faded toward its background, but never below 4.5:1."""
    for step in range(round(amount * 100), 0, -2):
        shade = mix(text, background, step / 100)
        if contrast(shade, background) >= 4.5:
            return shade
    return QColor(text)


def distance(a: str | QColor, b: str | QColor) -> float:
    """Perceptual-ish RGB distance (0 to about 765)."""
    x, y = QColor(a), QColor(b)
    rm = (x.red() + y.red()) / 2
    dr, dg, db = x.red() - y.red(), x.green() - y.green(), x.blue() - y.blue()
    return ((2 + rm / 256) * dr * dr + 4 * dg * dg + (2 + (255 - rm) / 256) * db * db) ** 0.5


TOO_ALIKE = 110.0


def matchup_colors(away_color: str, away_alt: str, home_color: str) -> tuple[str, str]:
    """The two panel colours; the away side gives way when they are too alike."""
    if distance(text_on(away_color)[0], text_on(home_color)[0]) >= TOO_ALIKE:
        return away_color, home_color
    home_bg = text_on(home_color)[0]
    if distance(text_on(away_alt)[0], home_bg) >= TOO_ALIKE:
        return away_alt, home_color
    for target in ("#000000", "#8A96A3"):
        shade = mix(away_color, target, 0.6)
        if distance(text_on(shade.name())[0], home_bg) >= TOO_ALIKE:
            return shade.name(), home_color
    return "#3A4650", home_color


def chip_color(color: str, alt: str) -> QColor:
    """Team colour for a slim bar on the dark strip: must not vanish into it."""
    if contrast(color, BAR_TOP) >= 1.7:
        return QColor(color)
    if contrast(alt, BAR_TOP) >= 2.5:
        return QColor(alt)
    for step in range(1, 11):
        shade = mix(color, "#FFFFFF", step / 10)
        if contrast(shade, BAR_TOP) >= 1.9:
            return shade
    return QColor(DIM)
