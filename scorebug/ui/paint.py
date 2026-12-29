"""Every pixel ScoreBug draws, as plain functions of (painter, rect, data, ctx).

The same code paints the windows and the PNGs made by tools/render_shots.py.
All layout numbers are in design units at scale 1.0 and go through ``ctx.u``.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPen)

from ..details import Details
from ..leagues import LEAGUES
from ..model import Game, ScoreEvent, State, Team
from . import theme

# design units at scale 1.0
BAR_H = 56
CELL_W = 226
CELL_MAX_CONTENT = 250
TAB_W = 82
PIN_W = 22                         # the gold strip with a star, before pinned games
SLANT = 12
BUG_W = 500
BUG_PANEL = (BUG_W - 120) / 2      # each team's side of the bug
BUG_H = 96


@dataclass
class TextCheck:
    text: str
    width: float        # width actually drawn
    slot: float         # width available
    shrink: float       # 1.0 = drawn at design size
    elided: bool


@dataclass
class Ctx:
    """Everything a paint function may need besides the game itself."""
    s: float = 1.0                  # user scale
    dpr: float = 1.0                # device pixels per logical pixel
    use_24h: bool = False
    show_odds: bool = False
    logos: "LogoCache | None" = None
    delayed: frozenset = frozenset()     # league keys whose scores are old
    checks: list | None = None           # set to [] to record every text slot
    today: date | None = None            # None = the real local date

    def u(self, value: float) -> float:
        return value * self.s

    def font(self, weight: str, px: float, spacing: float = 0.0) -> QFont:
        return theme.font(weight, px * self.s, spacing * self.s)


def qc(color, alpha: float = 1.0) -> QColor:
    c = QColor(color)
    if alpha < 1.0:
        c.setAlphaF(alpha)
    return c


# =================================================================== text
_RUNS = re.compile(r"\d|\D+")


def _layout(text: str, font: QFont) -> tuple[list[tuple[str, float, float]], float]:
    """Split into runs; each figure gets an equal slot so numbers never jiggle."""
    fm = QFontMetricsF(font)
    slot = theme.digit_width(font) + font.letterSpacing()
    runs, x = [], 0.0
    for part in _RUNS.findall(text):
        if part.isdigit():
            runs.append((part, x + (slot - fm.horizontalAdvance(part)) / 2, slot))
            x += slot
        else:
            w = fm.horizontalAdvance(part)
            runs.append((part, x, w))
            x += w
    return runs, x


def text_width(text: str, font: QFont) -> float:
    return _layout(text, font)[1]


def draw_text(p: QPainter, rect: QRectF, text: str, font: QFont, color, ctx: Ctx,
              align: str = "left", min_fit: float = 0.72) -> float:
    """Draw one line, vertically centred on its capital height.

    Text too wide for the slot is set smaller, and elided only as a last resort,
    so nothing ever spills out. Returns the width drawn.
    """
    if not text:
        return 0.0
    f = font
    runs, width = _layout(text, f)
    size = font.pixelSize()
    while width > rect.width() + 0.5 and f.pixelSize() > max(6, size * min_fit):
        f = QFont(f)
        f.setPixelSize(f.pixelSize() - 1)
        runs, width = _layout(text, f)
    elided = False
    if width > rect.width() + 0.5:
        elided, cut = True, text
        while cut and width > rect.width() + 0.5:
            cut = cut[:-1]
            runs, width = _layout(cut.rstrip() + "…", f)
    if ctx.checks is not None:
        ctx.checks.append(TextCheck(text, width, rect.width(), f.pixelSize() / size, elided))
    x = rect.left()
    if align == "center":
        x += (rect.width() - width) / 2
    elif align == "right":
        x = rect.right() - width
    baseline = rect.center().y() + QFontMetricsF(f).capHeight() / 2
    p.setFont(f)
    p.setPen(qc(color))
    for part, offset, _ in runs:
        p.drawText(QPointF(x + offset, baseline), part)
    return width


def box(x: float, cy: float, w: float, h: float) -> QRectF:
    """A rect from its left edge and vertical centre."""
    return QRectF(x, cy - h / 2, w, h)


def wrap_lines(text: str, font: QFont, width: float, limit: int) -> list[str]:
    fm = QFontMetricsF(font)
    lines, current = [], ""
    words = text.split()
    for i, word in enumerate(words):
        trial = f"{current} {word}".strip()
        if current and text_width(trial, font) > width:
            if len(lines) == limit - 1:
                rest = " ".join([current] + words[i:])
                return lines + [fm.elidedText(rest, Qt.TextElideMode.ElideRight, int(width - 4))]
            lines.append(current)
            current = word
        else:
            current = trial
    return lines + [current] if current else lines


_CHANNEL_WORDS = (("FANDUEL SPORTS NETWORK", "FDSN"), ("SPECTRUM SPORTSNET", "SPECTRUM SN"),
                  ("BALLY SPORTS", "BALLY"), ("NBC SPORTS", "NBCS"), ("SPORTSNET", "SN"),
                  ("PRIME VIDEO", "PRIME"), ("NETWORK", "NET"))


def channel_name(text: str, font: QFont, width: float) -> str:
    """A channel name that fits: known long forms shortened, then whole words dropped."""
    name = text.upper()
    for long, short in _CHANNEL_WORDS:
        if text_width(name, font) <= width:
            return name
        name = name.replace(long, short)
    words = name.split()
    while len(words) > 1 and text_width(" ".join(words), font) > width:
        words.pop()
    return " ".join(words)


# =================================================================== logos
class LogoCache:
    """Team logos from a LogoStore, trimmed and smooth-scaled to device pixels."""

    def __init__(self, store=None):
        self.store = store
        self._source: dict[str, QImage] = {}
        self._scaled: dict[tuple[str, int], QImage] = {}
        self._hidden: dict[tuple[str, str], tuple[bool, float]] = {}

    def forget(self, url: str) -> None:
        self._source.pop(url, None)
        for cache in (self._scaled, self._hidden):
            for key in [k for k in cache if k[0] == url]:
                del cache[key]

    def clear_scaled(self) -> None:
        self._scaled.clear()

    def source(self, url: str) -> QImage | None:
        if not url or self.store is None:
            return None
        image = self._source.get(url)
        if image is None:
            path = self.store.get(url)
            if path is None:
                return None
            image = QImage(str(path))
            if image.isNull():
                reject = getattr(self.store, "reject", None)
                if reject:                  # delete it; it is fetched again later
                    reject(url)
                return None
            image = _trim(image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied))
            self._source[url] = image
        return image

    def image(self, url: str, pixels: int) -> QImage | None:
        """The logo fitted inside a square of ``pixels`` device pixels."""
        source = self.source(url)
        if source is None:
            return None
        key = (url, pixels)
        if key not in self._scaled:
            self._scaled[key] = source.scaled(
                pixels, pixels, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
        return self._scaled[key]

    def visibility(self, url: str, background: QColor) -> tuple[bool, float]:
        """(would this logo disappear into the background, its mean luminance)."""
        key = (url, background.name())
        if key not in self._hidden:
            small = self.source(url).scaled(32, 32, Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation)
            small = small.convertToFormat(QImage.Format.Format_ARGB32)
            bg = theme.luminance(background)
            total = weak = lum_sum = 0.0
            for y in range(small.height()):
                for x in range(small.width()):
                    c = small.pixelColor(x, y)
                    a = c.alphaF()
                    if a < 0.3:
                        continue
                    lum = theme.luminance(c)
                    total += a
                    lum_sum += a * lum
                    if (max(lum, bg) + 0.05) / (min(lum, bg) + 0.05) < 1.6:
                        weak += a
            self._hidden[key] = (total > 0 and weak / total > 0.55,
                                 lum_sum / total if total else 0.0)
        return self._hidden[key]


def _trim(image: QImage) -> QImage:
    """Cut away transparent padding so every logo gets the same optical size."""
    w, h = image.width(), image.height()
    alpha = image.convertToFormat(QImage.Format.Format_Alpha8)
    stride, data = alpha.bytesPerLine(), bytes(alpha.constBits())
    low = bytes(1 if v > 12 else 0 for v in range(256))
    rows = [data[y * stride:y * stride + w].translate(low) for y in range(h)]
    used = [y for y, row in enumerate(rows) if 1 in row]
    if not used:
        return image
    left = min(rows[y].find(1) for y in used)
    right = max(rows[y].rfind(1) for y in used)
    return image.copy(left, used[0], right - left + 1, used[-1] - used[0] + 1)


def draw_logo(p: QPainter, rect: QRectF, team: Team, background: QColor, ctx: Ctx,
              opacity: float = 1.0) -> None:
    """The team's logo, kept visible on ``background``; a badge if there is none."""
    pixels = max(1, round(rect.width() * ctx.dpr))
    image = ctx.logos.image(team.logo_url, pixels) if ctx.logos else None
    p.save()
    p.setOpacity(p.opacity() * opacity)
    if image is None:
        _draw_badge(p, rect, team, background, ctx)
    else:
        hidden, lum = ctx.logos.visibility(team.logo_url, background)
        if hidden:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(qc("#FFFFFF", 0.93) if lum < 0.3 else qc("#0B0F13", 0.90))
            p.drawEllipse(rect)
            inset = rect.width() * 0.11
            rect = rect.adjusted(inset, inset, -inset, -inset)
            image = ctx.logos.image(team.logo_url, max(1, round(rect.width() * ctx.dpr)))
        w, h = image.width() / ctx.dpr, image.height() / ctx.dpr
        # snap to the device pixel grid so the scaled logo is not resampled again
        x = round((rect.center().x() - w / 2) * ctx.dpr) / ctx.dpr
        y = round((rect.center().y() - h / 2) * ctx.dpr) / ctx.dpr
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRectF(x, y, w, h), image)
    p.restore()


def _draw_badge(p: QPainter, rect: QRectF, team: Team, background: QColor, ctx: Ctx) -> None:
    bg, fg = theme.text_on(team.color)
    if theme.distance(bg, background) < 90:      # badge sitting on its own colour
        bg = theme.mix(bg, "#000000" if fg.lightness() > 128 else "#FFFFFF", 0.34)
    ring = theme.mix(bg, "#FFFFFF", 0.55)
    stroke = max(1.0, rect.width() / 22)
    p.setPen(QPen(ring, stroke))
    p.setBrush(bg)
    r = rect.adjusted(stroke / 2, stroke / 2, -stroke / 2, -stroke / 2)
    p.drawEllipse(r)
    abbr = team.abbr[:5]
    size = rect.width() * {1: 0.56, 2: 0.56, 3: 0.48, 4: 0.40}.get(len(abbr), 0.33)
    checks, ctx.checks = ctx.checks, None
    draw_text(p, r.adjusted(stroke, 0, -stroke, 0), abbr, theme.font("bold", size), fg, ctx,
              "center", min_fit=0.6)
    ctx.checks = checks


# =================================================================== small marks
def triangle(p: QPainter, x: float, cy: float, size: float, color, direction: int = -1) -> None:
    """A pointer whose tip faces ``direction`` (-1 left, +1 right)."""
    path = QPainterPath()
    tip, base = (x, x + size * 0.8) if direction < 0 else (x + size * 0.8, x)
    path.moveTo(tip, cy)
    path.lineTo(base, cy - size / 2)
    path.lineTo(base, cy + size / 2)
    path.closeSubpath()
    p.fillPath(path, qc(color))


def dot(p: QPainter, cx: float, cy: float, r: float, color) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(qc(color))
    p.drawEllipse(QPointF(cx, cy), r, r)


def diamond(p: QPainter, cx: float, cy: float, half: float, bases, ctx: Ctx) -> None:
    """Three bases; ``half`` is the half-diagonal of one base. Occupied ones are gold."""
    step = half + ctx.u(max(1.0, half / ctx.s * 0.24))
    spots = ((cx + step, cy + step / 2), (cx, cy - step / 2), (cx - step, cy + step / 2))
    for on, (x, y) in zip(bases, spots):
        path = QPainterPath()
        path.moveTo(x, y - half)
        path.lineTo(x + half, y)
        path.lineTo(x, y + half)
        path.lineTo(x - half, y)
        path.closeSubpath()
        p.fillPath(path, qc(theme.GOLD) if on else qc("#47525D"))


def outs_dots(p: QPainter, x: float, cy: float, r: float, outs: int, gap: float) -> None:
    for i in range(3):
        dot(p, x + r + i * (2 * r + gap), cy, r, theme.GOLD if i < outs else "#47525D")


def pill(p: QPainter, cx: float, cy: float, text: str, font: QFont, fg, bg, ctx: Ctx,
         max_width: float, height: float) -> None:
    pad = ctx.u(5)
    w = min(max_width, text_width(text, font) + 2 * pad)
    r = QRectF(cx - w / 2, cy - height / 2, w, height)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(qc(bg))
    p.drawRoundedRect(r, ctx.u(2), ctx.u(2))
    draw_text(p, r.adjusted(pad - 1, 0, -pad + 1, 0), text, font, fg, ctx, "center")


# =================================================================== words
def day_word(start: datetime | None, ctx: Ctx) -> str:
    """'' for today, a weekday within the week, otherwise month/day."""
    if start is None:
        return ""
    local = start.astimezone()
    away = (local.date() - (ctx.today or date.today())).days
    if away == 0:
        return ""
    if -6 <= away <= 6:
        return ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")[local.weekday()]
    return f"{local.month}/{local.day}"


def start_time(game: Game, ctx: Ctx) -> str:
    """When a game that has not started will start, in local time."""
    day = day_word(game.start, ctx)
    word = game.status.upper()
    if word == "DELAY":
        return "DELAY"
    if word or game.start is None:        # "TBD" and anything unexpected
        return f"{day} {word or 'TBD'}".strip()
    local = game.start.astimezone()
    if ctx.use_24h:
        clock = f"{local.hour:02d}:{local.minute:02d}"
    else:
        clock = f"{local.hour % 12 or 12}:{local.minute:02d} {'PM' if local.hour >= 12 else 'AM'}"
    return f"{day} {clock}".strip()


def final_words(game: Game, ctx: Ctx) -> tuple[str, str]:
    """(result, extra line). A final from before yesterday says which day."""
    word = game.status.upper() or "FINAL"
    day = day_word(game.start, ctx)
    old = game.start is not None and \
        ((ctx.today or date.today()) - game.start.astimezone().date()).days > 1
    if old and word == "FINAL":
        return f"FINAL {day}", ""
    return word, day if old else ""


def status_words(game: Game) -> str:
    return {"HALF": "HALFTIME", "PPD": "POSTPONED", "CANC": "CANCELLED",
            "SUSP": "SUSPENDED", "SO": "SHOOTOUT"}.get(game.status.upper(), game.status.upper())


def situation_kind(game: Game) -> str:
    """Which live detail this game has to show: down, bases, power or ''."""
    if game.state is not State.LIVE:
        return ""
    sit = game.situation
    sport = LEAGUES[game.league].sport if game.league in LEAGUES else ""
    if sport == "football" and sit.down_distance:
        return "down"
    if sport == "baseball" and sit.outs is not None:
        return "bases"
    if sport == "hockey" and sit.power_play:
        return "power"
    return ""


def _possession(game: Game) -> str:
    sport = LEAGUES[game.league].sport if game.league in LEAGUES else ""
    if game.state is State.LIVE and sport == "football":
        return game.situation.possession
    return ""


# =================================================================== bar
def paint_bar_background(p: QPainter, rect: QRectF, ctx: Ctx, edge: str = "bottom") -> None:
    g = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    g.setColorAt(0, qc(theme.BAR_TOP))
    g.setColorAt(1, qc(theme.BAR_BOTTOM))
    p.fillRect(rect, g)
    line = max(1.0, ctx.u(1))
    y = rect.top() if edge == "bottom" else rect.bottom() - line
    p.fillRect(QRectF(rect.left(), y, rect.width(), line), qc("#3A4651"))


def paint_tab(p: QPainter, rect: QRectF, label: str, ctx: Ctx, note: str = "",
              warn: bool = False, mark: bool = False) -> None:
    """League tab: white on red with a slanted right edge."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    slant = ctx.u(SLANT)
    path = QPainterPath()
    path.moveTo(rect.left(), rect.top())
    path.lineTo(rect.right(), rect.top())
    path.lineTo(rect.right() - slant, rect.bottom())
    path.lineTo(rect.left(), rect.bottom())
    path.closeSubpath()
    g = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    g.setColorAt(0, qc("#F0103A"))
    g.setColorAt(1, qc("#BC0023"))
    p.fillPath(path, g)
    p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), max(1.0, ctx.u(1))),
               qc("#FFFFFF", 0.28))
    note = "DELAYED" if warn else note
    inner = QRectF(rect.left() + ctx.u(6), rect.top(), rect.width() - slant - ctx.u(8), rect.height())
    big = ctx.font("bold", 27, 0.6)
    cy = rect.center().y() - (ctx.u(7) if note else 0)
    draw_text(p, box(inner.left(), cy, inner.width(), ctx.u(28)), label, big, "#FFFFFF", ctx,
              "center")
    if note:
        ny = rect.center().y() + ctx.u(14)
        font = ctx.font("bold", 12, 0.6)
        if warn:
            pill(p, inner.center().x(), ny, note, font, theme.INK, theme.GOLD, ctx,
                 inner.width() + ctx.u(4), ctx.u(14))
        else:
            draw_text(p, box(inner.left(), ny, inner.width(), ctx.u(14)), note, font,
                      "#FFFFFF", ctx, "center")
    if mark:          # another followed league can't be reached and has nothing to show
        dot(p, rect.left() + ctx.u(7), rect.top() + ctx.u(8), ctx.u(4.5), theme.INK)
        dot(p, rect.left() + ctx.u(7), rect.top() + ctx.u(8), ctx.u(3), theme.GOLD)
    p.restore()


def paint_cell(p: QPainter, rect: QRectF, game: Game, ctx: Ctx, selected: bool = False) -> None:
    """One game on the bottom line: two team rows and a status column."""
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    u = ctx.u
    width = min(rect.width(), u(CELL_MAX_CONTENT))
    left = rect.left() + round((rect.width() - width) / 2)
    right = left + width
    rows = (rect.top() + u(16.5), rect.top() + u(40))
    live = game.state is State.LIVE
    stale = live and game.league in ctx.delayed
    winner = game.winner
    possession = _possession(game)
    background = qc(theme.BAR_BOTTOM)

    score_right = right - u(99)
    figures = ctx.font("bold", 25)
    widest = max(text_width(str(v), figures) for v in (game.away_score or 0,
                                                       game.home_score or 0))
    for side, team, score, cy in (("away", game.away, game.away_score, rows[0]),
                                  ("home", game.home, game.home_score, rows[1])):
        lost = bool(winner) and side != winner
        color = theme.DIM if lost else theme.TEXT
        if team.rank:                       # the rank stands where the colour bar would
            draw_text(p, box(left + u(1), cy + u(1), u(12), u(14)), str(team.rank),
                      ctx.font("semibold", 12), theme.DIM, ctx, "center")
        else:
            p.fillRect(QRectF(left + u(6), cy - u(9.5), u(4), u(19)),
                       theme.chip_color(team.color, team.alt_color))
        draw_logo(p, box(left + u(14), cy, u(21), u(21)), team, background, ctx,
                  0.62 if lost else 1.0)

        x = left + u(39)
        show_record = game.state in (State.PRE, State.OFF) or score is None
        limit = score_right - x - (u(35) if show_record else widest + u(3))
        if possession == side:
            limit = min(limit, score_right - x - widest - u(12))
        used = draw_text(p, box(x, cy, limit, u(22)), team.abbr,
                         ctx.font("bold", 21, 0.2), color, ctx)
        if possession == side:
            triangle(p, x + used + u(3), cy, u(8), theme.GOLD)

        if show_record:
            start = x + used + u(5)
            draw_text(p, box(start, cy + u(0.5), score_right + u(5) - start, u(18)), team.record,
                      ctx.font("medium", 15), theme.DIM, ctx, "right")
        else:
            draw_text(p, box(score_right - widest, cy, widest + 0.5, u(26)), str(score),
                      figures, color, ctx, "right")
        if winner == side:
            triangle(p, score_right + u(3.5), cy, u(8), theme.TEXT)

    hair = max(1.0, u(1))
    p.fillRect(QRectF(right - u(87), rect.top() + u(9), hair, rect.height() - u(18)),
               qc(theme.CELL_LINE))
    _paint_status(p, right - u(83), u(78), rows, game, ctx, stale)

    p.fillRect(QRectF(rect.right() - hair, rect.top() + u(6), hair, rect.height() - u(12)),
               qc("#35414C"))
    if selected:
        p.fillRect(QRectF(rect.left(), rect.bottom() - u(3), rect.width() - hair, u(3)),
                   qc(theme.GOLD))
    p.restore()


def _paint_status(p: QPainter, x: float, w: float, rows, game: Game, ctx: Ctx,
                  stale: bool) -> None:
    u = ctx.u
    cx = x + w / 2
    top, bottom = rows[0], rows[1] - u(1)
    main = ctx.font("semibold", 17, 0.2)
    small = ctx.font("semibold", 14, 0.3)
    line2 = box(x, bottom, w, u(17))

    if game.state is State.LIVE:
        text = status_words(game) or "LIVE"
        lead = u(10)
        tw = min(text_width(text, main), w - lead)
        start = cx - (tw + lead) / 2
        dot(p, start + u(3), top, u(3), theme.GOLD if stale else theme.LIVE_RED)
        draw_text(p, box(start + lead, top, w - lead if tw >= w - lead else tw + 1, u(20)),
                  text, main, theme.TEXT, ctx)
        kind = "stale" if stale else situation_kind(game)
        sit = game.situation
        if kind == "stale":
            draw_text(p, line2, "DELAYED", ctx.font("bold", 14, 0.8), theme.GOLD, ctx, "center")
        elif kind == "down":
            label = sit.down_distance.upper()
            if sit.red_zone:
                pill(p, cx, bottom, label, ctx.font("bold", 14, 0.3), "#FFFFFF", theme.LIVE_RED,
                     ctx, w, u(17))
            else:
                draw_text(p, line2, label, ctx.font("bold", 15, 0.3), theme.GOLD, ctx, "center")
        elif kind == "bases":
            _paint_count(p, cx, bottom, game, ctx)
        elif kind == "power":
            team = game.away if sit.power_play == "away" else game.home
            pill(p, cx, bottom, f"PP  {team.abbr}", ctx.font("bold", 14, 0.4), theme.INK,
                 theme.GOLD, ctx, w, u(17))
        else:
            draw_text(p, line2, channel_name(game.broadcast, small, w), small, theme.DIM, ctx,
                      "center")
    elif game.state is State.PRE:
        draw_text(p, box(x, top, w, u(20)), start_time(game, ctx), main, theme.TEXT, ctx, "center")
        second, font = channel_name(game.broadcast, small, w), small
        if ctx.show_odds and game.odds:
            second, font = game.odds.split("  ")[0], ctx.font("semibold", 14, 0.2)
        draw_text(p, line2, second, font, theme.DIM, ctx, "center")
    elif game.state is State.FINAL:
        result, when = final_words(game, ctx)
        draw_text(p, box(x, top, w, u(20)), result, main, theme.TEXT, ctx, "center")
        second = when or (game.note.upper() if len(game.note) <= 16 else "")
        draw_text(p, line2, second, small, theme.DIM, ctx, "center")
    else:
        draw_text(p, box(x, top, w, u(20)), status_words(game), main, theme.GOLD, ctx, "center")
        second = day_word(game.start, ctx) or channel_name(game.broadcast, small, w)
        draw_text(p, line2, second, small, theme.DIM, ctx, "center")


def _paint_count(p: QPainter, cx: float, cy: float, game: Game, ctx: Ctx) -> None:
    """Bases, balls-strikes and outs in one small group."""
    u = ctx.u
    sit = game.situation
    count = f"{sit.balls}-{sit.strikes}" if sit.balls is not None and sit.strikes is not None else ""
    font = ctx.font("bold", 15, 0.2)
    cw = text_width(count, font) if count else 0.0
    total = u(20) + u(6) + (cw + u(6) if count else 0) + u(19)
    x = cx - total / 2
    diamond(p, x + u(10), cy, u(5), sit.bases, ctx)
    x += u(26)
    if count:
        draw_text(p, box(x, cy, cw + 1, u(16)), count, font, theme.TEXT, ctx)
        x += cw + u(6)
    outs_dots(p, x, cy, u(2.5), sit.outs or 0, u(2))


def paint_alert(p: QPainter, rect: QRectF, event: ScoreEvent, ctx: Ctx,
                game: Game | None = None) -> None:
    """The cell filled with the scoring team's colour for a few seconds."""
    game, u = game or event.game, ctx.u
    if not event.side:
        _paint_close(p, rect, event, ctx, game)
        return
    scorer = game.away if event.side == "away" else game.home
    # a navy or black team would hardly show on the dark strip: use its other colour
    own = scorer.color
    if theme.contrast(own, theme.BAR_TOP) < 1.4:
        own = theme.chip_color(own, scorer.alt_color)
    bg, fg = theme.text_on(own)
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    p.setClipRect(rect)
    g = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    g.setColorAt(0, bg)
    g.setColorAt(1, theme.mix(bg, "#000000" if fg.lightness() > 128 else "#FFFFFF", 0.22))
    p.fillRect(rect, g)
    accent = theme.GOLD if theme.contrast(theme.GOLD, bg) >= 3 else fg.name()
    p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), u(3)), qc(accent))
    width = min(rect.width(), u(CELL_MAX_CONTENT))
    left = rect.left() + (rect.width() - width) / 2
    draw_logo(p, box(left + u(11), rect.center().y(), u(38), u(38)), scorer, bg, ctx)
    tx = left + u(59)
    tw = width - u(67)
    draw_text(p, box(tx, rect.top() + u(20), tw, u(24)), event.label or "SCORE",
              ctx.font("bold", 26, 1.2), fg, ctx)
    line = f"{game.away.abbr} {game.away_score}   {game.home.abbr} {game.home_score}"
    draw_text(p, box(tx, rect.top() + u(42), tw, u(18)), line, ctx.font("semibold", 17, 0.4),
              fg, ctx)
    p.restore()


def _paint_close(p: QPainter, rect: QRectF, event: ScoreEvent, ctx: Ctx, game: Game) -> None:
    """A close finish belongs to neither team, so the cell turns gold."""
    u = ctx.u
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    p.fillRect(rect, qc(theme.GOLD))
    x, w = rect.left() + u(8), rect.width() - u(16)
    draw_text(p, box(x, rect.top() + u(17), w, u(22)), event.label,
              ctx.font("bold", 23, 1.0), theme.INK, ctx, "center")
    line = f"{game.away.abbr} {game.away_score}  {game.home.abbr} {game.home_score}  " \
           f"{status_words(game)}"
    draw_text(p, box(x, rect.top() + u(40), w, u(20)), line, ctx.font("bold", 19, 0.2),
              theme.INK, ctx, "center")
    p.restore()


def paint_pin_strip(p: QPainter, rect: QRectF, ctx: Ctx) -> None:
    """Marks the games that stay at the front of the bar: a star on gold."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.fillRect(rect, qc(theme.GOLD))
    c, star = rect.center(), QPainterPath()
    for i in range(10):
        r = ctx.u(7.5 if i % 2 == 0 else 3.2)
        point = QPointF(c.x() + r * math.sin(i * math.pi / 5), c.y() - r * math.cos(i * math.pi / 5))
        star.moveTo(point) if i == 0 else star.lineTo(point)
    star.closeSubpath()
    p.fillPath(star, qc(theme.INK))
    p.restore()


def paint_message(p: QPainter, rect: QRectF, text: str, ctx: Ctx, warn: bool = False) -> None:
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    font = ctx.font("semibold", 21, 0.5)
    x = rect.left() + ctx.u(18)
    if warn:
        dot(p, x + ctx.u(5), rect.center().y(), ctx.u(5), theme.GOLD)
        x += ctx.u(20)
    draw_text(p, box(x, rect.center().y(), rect.right() - x - ctx.u(12), ctx.u(26)), text, font,
              theme.TEXT, ctx)
    p.restore()


def paint_filler(p: QPainter, rect: QRectF, text: str, ctx: Ctx) -> None:
    """Quiet label in the space a short page leaves at the right."""
    if rect.width() < ctx.u(150):
        return
    p.save()
    p.setRenderHints(QPainter.RenderHint.TextAntialiasing)
    draw_text(p, box(rect.left() + ctx.u(12), rect.center().y(), rect.width() - ctx.u(28), ctx.u(20)),
              text, ctx.font("semibold", 16, 1.4), "#5D6B78", ctx, "right")
    p.restore()


CONTROLS = ("prev", "next", "settings", "hide")


def control_rects(bar: QRectF, ctx: Ctx) -> dict[str, QRectF]:
    size, gap = ctx.u(32), ctx.u(4)
    x = bar.right() - ctx.u(8) - len(CONTROLS) * size - (len(CONTROLS) - 1) * gap
    y = bar.center().y() - size / 2
    return {name: QRectF(x + i * (size + gap), y, size, size) for i, name in enumerate(CONTROLS)}


def paint_controls(p: QPainter, bar: QRectF, ctx: Ctx, hot: str = "") -> None:
    """Buttons shown while the mouse is over the bar."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rects = control_rects(bar, ctx)
    first = rects[CONTROLS[0]].left()
    fade = QRectF(first - ctx.u(48), bar.top() + ctx.u(1), bar.right() - first + ctx.u(48),
                  bar.height() - ctx.u(1))
    g = QLinearGradient(fade.topLeft(), fade.topRight())
    g.setColorAt(0, qc("#0E1318", 0.0))
    g.setColorAt(min(0.9, ctx.u(44) / fade.width()), qc("#0E1318", 0.96))
    g.setColorAt(1, qc("#0E1318", 0.98))
    p.fillRect(fade, g)
    for name, r in rects.items():
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(qc(theme.LIVE_RED if name == hot == "hide" else
                      "#3B4854" if name == hot else "#222B34"))
        p.drawRoundedRect(r, ctx.u(4), ctx.u(4))
        c = r.center()
        pen = QPen(qc(theme.TEXT), ctx.u(2.2))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        a = ctx.u(5)
        if name in ("prev", "next"):
            d = -1 if name == "prev" else 1
            path = QPainterPath(QPointF(c.x() - d * a / 2, c.y() - a))
            path.lineTo(c.x() + d * a / 2, c.y())
            path.lineTo(c.x() - d * a / 2, c.y() + a)
            p.drawPath(path)
        elif name == "hide":
            p.drawLine(QPointF(c.x() - a, c.y() - a), QPointF(c.x() + a, c.y() + a))
            p.drawLine(QPointF(c.x() - a, c.y() + a), QPointF(c.x() + a, c.y() - a))
        else:   # settings: a gear
            p.drawEllipse(c, ctx.u(4.6), ctx.u(4.6))
            for i in range(8):
                t = math.pi * i / 4
                p.drawLine(QPointF(c.x() + math.cos(t) * ctx.u(6), c.y() + math.sin(t) * ctx.u(6)),
                           QPointF(c.x() + math.cos(t) * ctx.u(8), c.y() + math.sin(t) * ctx.u(8)))
    p.restore()


# =================================================================== score bug
def _line_columns(game: Game) -> list[str]:
    lg = LEAGUES[game.league]
    n = max(lg.periods, len(game.away_line), len(game.home_line))
    if lg.sport == "baseball":
        return [str(i + 1) for i in range(n)]
    if game.league == "NCAAM":
        base = ["1ST", "2ND"]
    else:
        base = [str(i + 1) for i in range(lg.periods)]
    extra = n - lg.periods
    if extra <= 0:
        return base
    over = ["OT"] if extra == 1 else [f"OT{i + 1}" for i in range(extra)]
    if lg.sport == "hockey" and game.status.upper().endswith(("SO", "SHOOTOUT")):
        over = ["OT"] * (extra - 1) + ["SO"]
    return base + over


def _drawer_texts(game: Game, ctx: Ctx) -> tuple[str, str]:
    """(line of facts, sentence about the game)."""
    facts = [game.broadcast.upper(), game.note.upper(), game.odds if ctx.show_odds else ""]
    if game.state is State.LIVE and game.situation.ball_on:
        facts.append(f"BALL ON {game.situation.ball_on}")
    if game.state is State.LIVE:
        story = game.situation.last_play or game.headline
    elif game.state is State.PRE:
        story = game.headline or f"{game.away.full_name or game.away.name} at " \
                                 f"{game.home.full_name or game.home.name}"
    else:
        story = game.headline or game.situation.last_play
    return "   •   ".join(f for f in facts if f), story


def _players(details: Details | None) -> int:
    return max(len(details.away), len(details.home)) if details else 0


def _details_height(details: Details | None) -> float:
    if not details:
        return 0.0
    rows, plays = _players(details), len(details.scoring)
    return (26 + 20 * rows if rows else 0) + (26 + 20 * plays if plays else 0) + 2


def _drawer_height(game: Game, ctx: Ctx, details: Details | None = None) -> float:
    facts, story = _drawer_texts(game, ctx)
    h = 8.0
    if game.away_line or game.home_line:
        h += 16 + 2 * 22 + 6
    if facts:
        h += 18
    if story:
        h += 18 * len(wrap_lines(story, ctx.font("medium", 16), ctx.u(BUG_W - 28), 2)) + 2
    return max(h + 6, 34) + _details_height(details)


def bug_size(game: Game, ctx: Ctx, drawer: bool, details: Details | None = None) -> tuple[int, int]:
    h = BUG_H + (_drawer_height(game, ctx, details) if drawer else 0)
    return round(ctx.u(BUG_W)), round(ctx.u(h))


def bug_hit_rects(ctx: Ctx) -> dict[str, QRectF]:
    u = ctx.u
    return {"close": QRectF(u(BUG_W - 22), u(4), u(18), u(18)),
            "toggle": QRectF(u(BUG_W / 2 - 34), u(BUG_H - 17), u(68), u(17))}


def paint_bug(p: QPainter, game: Game, ctx: Ctx, drawer: bool = False, hover: bool = False,
              alert: ScoreEvent | None = None, details: Details | None = None) -> None:
    """The floating score bug, top-left at (0, 0)."""
    u = ctx.u
    w, h = bug_size(game, ctx, drawer, details)
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    outline = QPainterPath()
    outline.addRoundedRect(QRectF(0, 0, w, h), u(7), u(7))
    p.setClipPath(outline)
    p.fillRect(QRectF(0, 0, w, h), qc(theme.PANEL))

    away_c, home_c = theme.matchup_colors(game.away.color, game.away.alt_color, game.home.color)
    side, far = u(BUG_PANEL), u(BUG_PANEL + 120)
    _paint_panel(p, QRectF(0, 0, side, u(BUG_H)), game, "away", away_c, ctx, alert)
    _paint_panel(p, QRectF(far, 0, w - far, u(BUG_H)), game, "home", home_c, ctx, alert)
    _paint_centre(p, QRectF(side, 0, far - side, u(BUG_H)), game, ctx, drawer, alert)

    if drawer:
        _paint_drawer(p, QRectF(0, u(BUG_H), w, h - u(BUG_H)), game, ctx, details)

    p.setClipping(False)
    p.setPen(QPen(qc("#FFFFFF", 0.16), max(1.0, u(1))))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), u(7), u(7))
    if hover:
        r = bug_hit_rects(ctx)["close"]
        dot(p, r.center().x(), r.center().y(), r.width() / 2, qc("#05080A", 0.85))
        p.setPen(QPen(qc(theme.TEXT), u(1.7)))
        a = u(3.6)
        c = r.center()
        p.drawLine(QPointF(c.x() - a, c.y() - a), QPointF(c.x() + a, c.y() + a))
        p.drawLine(QPointF(c.x() - a, c.y() + a), QPointF(c.x() + a, c.y() - a))
    p.restore()


def _paint_panel(p: QPainter, rect: QRectF, game: Game, side: str, color: str, ctx: Ctx,
                 alert: ScoreEvent | None) -> None:
    u = ctx.u
    away = side == "away"
    team = game.away if away else game.home
    score = game.away_score if away else game.home_score
    bg, fg = theme.text_on(color)
    light_text = fg.lightness() > 128
    g = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    # shade away from the text colour, so contrast only ever improves
    g.setColorAt(0, bg)
    g.setColorAt(1, theme.mix(bg, "#000000" if light_text else "#FFFFFF", 0.26))
    p.fillRect(rect, g)
    if not light_text:          # a highlight would take contrast away from white text
        sheen = QLinearGradient(rect.topLeft(), QPointF(rect.left(), rect.center().y()))
        sheen.setColorAt(0, qc("#FFFFFF", 0.12))
        sheen.setColorAt(1, qc("#FFFFFF", 0.0))
        p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), rect.height() / 2), sheen)

    def at(x: float, width: float) -> float:
        """Left edge of a slot, mirrored for the home side."""
        return rect.left() + (u(x) if away else rect.width() - u(x) - u(width))

    # a shaded well at the outer edge keeps any logo apart from its own colour
    well = QLinearGradient(QPointF(rect.left() if away else rect.right(), 0),
                           QPointF(rect.left() + u(76) if away else rect.right() - u(76), 0))
    well.setColorAt(0, qc("#000000" if light_text else "#FFFFFF", 0.26))
    well.setColorAt(1, qc("#000000" if light_text else "#FFFFFF", 0.0))
    p.fillRect(QRectF(rect.left() if away else rect.right() - u(76), rect.top(), u(76),
                      rect.height()), well)

    draw_logo(p, box(at(8, 44), rect.center().y(), u(44), u(44)), team, bg, ctx)

    align = "left" if away else "right"
    col = 57
    # both sides use one figure size; a three-digit game gets the smaller one
    wide = max(game.away_score or 0, game.home_score or 0) >= 100
    size = 45 if wide else 57
    slot_x, slot_w = (122, 67) if wide else (123, 62)
    name_w = slot_x - col - 1
    if score is None or game.state is State.PRE:
        name_w = BUG_PANEL - col - 6
    soft = theme.dim_on(bg, fg, 0.18)
    draw_text(p, box(at(col, name_w), u(33), u(name_w), u(30)), team.abbr,
              ctx.font("bold", 29, 0.3), fg, ctx, align)
    record = f"#{team.rank}  {team.record}" if team.rank else team.record
    draw_text(p, box(at(col, name_w), u(56), u(name_w), u(16)), record,
              ctx.font("semibold", 15, 0.2), soft, ctx, align)

    sport = LEAGUES[game.league].sport
    sit = game.situation
    timeouts = sit.away_timeouts if away else sit.home_timeouts
    if sport == "football" and game.state is State.LIVE and timeouts is not None:
        for i in range(3):
            x = at(col + i * 15, 11) if away else at(col + (2 - i) * 15, 11)
            used = i >= timeouts
            p.fillRect(QRectF(x, u(72), u(11), u(3.5)), qc(fg, 0.25 if used else 1.0))

    if score is not None and game.state is not State.PRE:
        winner = game.winner
        lost = bool(winner) and winner != side
        draw_text(p, box(at(slot_x, slot_w), rect.center().y(), u(slot_w), u(56)), str(score),
                  ctx.font("bold", size), theme.dim_on(bg, fg, 0.30) if lost else fg, ctx,
                  "center")

    if _possession(game) == side:
        p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), u(4)), qc(theme.GOLD))
    if situation_kind(game) == "power" and sit.power_play == side:
        strip = QRectF(rect.left(), rect.bottom() - u(15), rect.width(), u(15))
        p.fillRect(strip, qc(theme.GOLD))
        draw_text(p, strip, "POWER PLAY", ctx.font("bold", 13, 1.6), theme.INK, ctx, "center")
    if alert is not None and alert.side == side:
        p.setPen(QPen(qc(theme.GOLD), u(3)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(rect.adjusted(u(1.5), u(1.5), -u(1.5), -u(1.5)))


def _paint_centre(p: QPainter, rect: QRectF, game: Game, ctx: Ctx, drawer: bool,
                  alert: ScoreEvent | None) -> None:
    u = ctx.u
    cx = rect.center().x()
    g = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    g.setColorAt(0, qc("#1B232B"))
    g.setColorAt(1, qc("#0B0F13"))
    p.fillRect(rect, g)
    x, w = rect.left() + u(6), rect.width() - u(12)

    def line(cy, text, weight, px, color, spacing=0.3, height=20):
        draw_text(p, box(x, u(cy), w, u(height)), text, ctx.font(weight, px, spacing), color, ctx,
                  "center")

    stale = game.league in ctx.delayed
    live = game.state is State.LIVE
    channel = channel_name(game.broadcast, ctx.font("semibold", 16, 0.3), w)
    kind = situation_kind(game)
    sit = game.situation
    if game.state is State.PRE:
        when = start_time(game, ctx)
        # with a day in front it is too long for the big figures
        line(28, when, "bold", 27 if len(when) <= 8 else 23, theme.TEXT, height=28)
        line(53, channel, "semibold", 16, theme.DIM)
        if ctx.show_odds and game.odds and not stale:
            line(70, game.odds.split("  ")[0], "semibold", 15, theme.DIM)
    elif game.state is State.OFF:
        line(36, status_words(game), "bold", 21, theme.GOLD, height=24)
        line(52, channel, "semibold", 15, theme.DIM)
    else:
        title = status_words(game) or ("LIVE" if live else "FINAL")
        result, when = final_words(game, ctx)
        top = 24 if (live and (kind in ("down", "bases") or alert)) else 34
        if game.state is State.FINAL:
            line(36, result, "bold", 27, theme.TEXT, height=28)
            line(60, when or game.note.upper(), "semibold", 14, theme.DIM)
        else:
            font = ctx.font("bold", 26, 0.3)
            tw = min(text_width(title, font), w - u(12))
            start = cx - (tw + u(11)) / 2
            dot(p, start + u(3.5), u(top), u(3.5), theme.GOLD if stale else theme.LIVE_RED)
            draw_text(p, box(start + u(11), u(top), tw + 1, u(28)), title, font, theme.TEXT, ctx)
        if live and alert is not None:
            pill(p, cx, u(50), alert.label or "SCORE", ctx.font("bold", 18, 1.0), theme.INK,
                 theme.GOLD, ctx, w, u(23))
        elif live and kind == "down":
            label = sit.down_distance.upper()
            pill(p, cx, u(49), label, ctx.font("bold", 19, 0.4),
                 "#FFFFFF" if sit.red_zone else theme.INK,
                 theme.LIVE_RED if sit.red_zone else theme.GOLD, ctx, w, u(23))
            line(69, "RED ZONE" if sit.red_zone else
                 (f"ON {sit.ball_on}" if sit.ball_on else ""), "semibold", 14, theme.DIM, 0.8, 15)
        elif live and kind == "bases":
            diamond(p, cx - u(25), u(52), u(10.5), sit.bases, ctx)
            if sit.balls is not None and sit.strikes is not None:
                draw_text(p, box(cx + u(6), u(47), u(46), u(22)), f"{sit.balls}-{sit.strikes}",
                          ctx.font("bold", 23, 0.4), theme.TEXT, ctx, "center")
            outs_dots(p, cx + u(14), u(65), u(4), sit.outs or 0, u(3))
        elif live and not stale:          # a power play is shown on the team's panel
            line(58, channel, "semibold", 16, theme.DIM)
    if game.replay:
        strip = QRectF(rect.left(), rect.top(), rect.width(), u(13))
        p.fillRect(strip, qc(theme.GOLD))
        draw_text(p, strip, "REPLAY", ctx.font("bold", 12, 2.2), theme.INK, ctx, "center")
    if stale:
        pill(p, cx, u(72), "DELAYED", ctx.font("bold", 13, 0.8), theme.INK, theme.GOLD, ctx,
             w, u(15))

    # drawer toggle
    pen = QPen(qc(theme.DIM), u(2))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    cy, d = u(BUG_H - 9), -1 if drawer else 1
    path = QPainterPath(QPointF(cx - u(7), cy - d * u(2.5)))
    path.lineTo(cx, cy + d * u(2.5))
    path.lineTo(cx + u(7), cy - d * u(2.5))
    p.drawPath(path)


def _paint_drawer(p: QPainter, rect: QRectF, game: Game, ctx: Ctx,
                  details: Details | None = None) -> None:
    u = ctx.u
    p.fillRect(rect, qc("#10161C"))
    p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), max(1.0, u(1))), qc("#38444F"))
    y = rect.top() + u(8)
    if game.away_line or game.home_line:
        labels = _line_columns(game)
        total_w = 40
        first, last = 96.0, BUG_W - 14 - total_w - 8
        step = min(46.0, (last - first) / len(labels))
        xs = [last - step * (len(labels) - i) for i in range(len(labels))]
        head = ctx.font("semibold", 14, 0.4)
        for x, label in zip(xs, labels):
            draw_text(p, box(u(x), y + u(7), u(step), u(15)), label, head, theme.DIM, ctx, "center")
        total_x = u(BUG_W - 14 - total_w)
        draw_text(p, box(total_x, y + u(7), u(total_w), u(15)),
                  "R" if LEAGUES[game.league].sport == "baseball" else "T", head, theme.DIM, ctx,
                  "center")
        y += u(16)
        p.fillRect(QRectF(total_x, y, u(total_w), u(44)), qc("#1E2730"))
        for team, line, score in ((game.away, game.away_line, game.away_score),
                                  (game.home, game.home_line, game.home_score)):
            cy = y + u(11)
            p.fillRect(QRectF(u(14), y, rect.width() - u(28), max(1.0, u(1))), qc(theme.CELL_LINE))
            p.fillRect(QRectF(u(14), cy - u(8), u(4), u(16)),
                       theme.chip_color(team.color, team.alt_color))
            draw_text(p, box(u(25), cy, u(62), u(18)), team.abbr, ctx.font("bold", 18, 0.3),
                      theme.TEXT, ctx)
            for i, x in enumerate(xs):
                value = line[i] if i < len(line) else "–"
                draw_text(p, box(u(x), cy, u(step), u(18)), value, ctx.font("semibold", 17),
                          theme.TEXT if i < len(line) else "#55626E", ctx, "center")
            draw_text(p, box(total_x, cy, u(total_w), u(20)), "" if score is None else str(score),
                      ctx.font("bold", 21), theme.TEXT, ctx, "center")
            y += u(22)
        y += u(6)
    facts, story = _drawer_texts(game, ctx)
    width = rect.width() - u(28)
    if facts:
        draw_text(p, box(u(14), y + u(8), width, u(16)), facts, ctx.font("semibold", 14, 0.5),
                  theme.DIM, ctx)
        y += u(18)
    if story:
        font = ctx.font("medium", 16)
        for text in wrap_lines(story, font, width, 2):
            draw_text(p, box(u(14), y + u(10), width, u(18)), text, font, theme.TEXT, ctx)
            y += u(18)
    if details:
        _paint_details(p, QRectF(rect.left(), rect.bottom() - u(_details_height(details)),
                                 rect.width(), u(_details_height(details))), game, details, ctx)


def _paint_details(p: QPainter, rect: QRectF, game: Game, details: Details, ctx: Ctx) -> None:
    """Each team's best players side by side, then who scored, newest first."""
    u, y = ctx.u, rect.top()
    head, name, value = ctx.font("semibold", 13, 1.1), ctx.font("semibold", 16), \
        ctx.font("medium", 15)

    def heading(text: str, note: str = "") -> None:
        nonlocal y
        p.fillRect(QRectF(rect.left() + u(14), y, rect.width() - u(28), max(1.0, u(1))),
                   qc(theme.CELL_LINE))
        draw_text(p, box(rect.left() + u(14), y + u(14), u(200), u(16)), text, head, theme.GOLD, ctx)
        draw_text(p, box(rect.right() - u(214), y + u(14), u(200), u(16)), note, head, theme.DIM,
                  ctx, "right")
        y += u(26)

    if rows := _players(details):
        heading("PLAYERS")
        for x, people, team in ((14, details.away, game.away), (257, details.home, game.home)):
            left = rect.left() + u(x)
            p.fillRect(QRectF(left, y - u(1), u(4), u(20 * rows - 2)),
                       theme.chip_color(team.color, team.alt_color))
            for i, who in enumerate(people):
                cy = y + u(20 * i + 8)
                draw_text(p, box(left + u(10), cy, u(36), u(16)), who.label, head, theme.DIM, ctx)
                draw_text(p, box(left + u(48), cy, u(76), u(18)), who.name, name, theme.TEXT, ctx)
                draw_text(p, box(left + u(129), cy, u(99), u(18)), who.value, value, theme.TEXT, ctx)
        y += u(20 * rows)
    if details.scoring:
        heading("SCORING", f"{details.more} EARLIER" if details.more else "")
        for play in details.scoring:
            team, cy = game.away if play.side == "away" else game.home, y + u(8)
            p.fillRect(QRectF(rect.left() + u(14), cy - u(7), u(4), u(14)),
                       theme.chip_color(team.color, team.alt_color))
            draw_text(p, box(rect.left() + u(24), cy, u(66), u(16)), play.when, ctx.font("semibold", 14),
                      theme.DIM, ctx)
            draw_text(p, box(rect.left() + u(94), cy, u(BUG_W - 94 - 66), u(18)), play.text, name,
                      theme.TEXT, ctx)
            draw_text(p, box(rect.right() - u(64), cy, u(50), u(18)), play.score, ctx.font("bold", 16),
                      theme.TEXT, ctx, "right")
            y += u(20)
