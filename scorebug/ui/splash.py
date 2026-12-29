"""The scoring animation: across the screen for my games, on the score bug for others."""
from __future__ import annotations

import logging
import sys
import time

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QWidget

from ..model import Game, ScoreEvent
from . import paint, theme
from .bar import keep_on_top

log = logging.getLogger(__name__)

SCREEN_SECONDS, BUG_SECONDS = 10.0, 3.0
SWEEP = 0.45                    # seconds for the colours to cross, in and out
FRAME_MS = 16
WAITING = 2                     # splashes that may queue up
HORN = theme.FONT_DIR.parent / "horn.wav"
HORN_FOR = ("GOAL", "TOUCHDOWN", "HOME RUN")


def deserves_splash(event: ScoreEvent) -> bool:
    """A named score. The point after a touchdown has no name, nor has a basket."""
    return bool(event.side and event.label)


def scorer(event: ScoreEvent):
    return event.game.away if event.side == "away" else event.game.home


def sound_horn() -> None:
    """Play the horn without waiting for it."""
    if sys.platform != "win32":
        return
    import winsound
    try:
        winsound.PlaySound(str(HORN), winsound.SND_FILENAME | winsound.SND_ASYNC
                           | winsound.SND_NODEFAULT)
    except RuntimeError:                # no sound device
        log.info("could not play the horn")


def silence() -> None:
    if sys.platform == "win32":
        import winsound
        try:
            winsound.PlaySound(None, 0)
        except RuntimeError:
            pass


class Splash:
    """One animation, drawn once into two pictures that are then only moved about."""

    def __init__(self, event: ScoreEvent, width: float, height: float, ctx: paint.Ctx,
                 seconds: float, line: str = ""):
        self.event, self.seconds, self.line = event, seconds, line
        self.w, self.h = width, height
        team = scorer(event)
        own = team.color
        if theme.contrast(own, theme.BAR_TOP) < 1.4:    # navy and black hardly show
            own = theme.chip_color(own, team.alt_color).name()
        self.bg, self.fg = theme.text_on(own)
        second = theme.chip_color(team.alt_color, "#FFFFFF")
        self.stripes = (second if theme.distance(second, self.bg) > theme.TOO_ALIKE
                        else self.fg, paint.qc(theme.GOLD))
        self.band = self._picture(ctx, lambda p: self._paint_band(p, team, ctx))
        self.words = self._picture(ctx, lambda p: self._paint_words(p, team, event.game, ctx))

    def _picture(self, ctx: paint.Ctx, draw) -> QPixmap:
        pix = QPixmap(max(1, round(self.w * ctx.dpr)), max(1, round(self.h * ctx.dpr)))
        pix.setDevicePixelRatio(ctx.dpr)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHints(QPainter.RenderHint.Antialiasing
                         | QPainter.RenderHint.TextAntialiasing)
        draw(p)
        p.end()
        return pix

    def _paint_band(self, p: QPainter, team, ctx: paint.Ctx) -> None:
        w, h = self.w, self.h
        shade = "#000000" if self.fg.lightness() > 128 else "#FFFFFF"
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0, self.bg)
        g.setColorAt(1, theme.mix(self.bg, shade, 0.32))
        p.fillRect(QRectF(0, 0, w, h), g)
        x = -h
        while x < w + h:                # quiet diagonal lines
            p.fillPath(self._slab(x, x + h * 0.16), paint.qc(shade, 0.07))
            x += h * 0.42
        for x in (w * 0.11, w * 0.89):  # the logo again, very large and faint
            size = h * 1.5
            if w > h * 7:
                paint.draw_logo(p, paint.box(x - size / 2, h / 2, size, size), team, self.bg,
                                ctx, 0.16)
        line = max(1.0, h * 0.03)
        p.fillRect(QRectF(0, 0, w, line), paint.qc(theme.GOLD))
        p.fillRect(QRectF(0, h - line, w, line), paint.qc(theme.GOLD))

    def _paint_words(self, p: QPainter, team, game: Game, ctx: paint.Ctx) -> None:
        w, h = self.w, self.h
        name = (team.full_name or team.name).upper()
        if game.replay:
            name = f"REPLAY   •   {name}"
        score = f"{game.away.abbr} {game.away_score}   {game.home.abbr} {game.home_score}"
        if status := paint.status_words(game):
            score += f"   •   {status}"
        fonts = theme.font("bold", h * 0.17, h * 0.012), theme.font("bold", h * 0.45, h * 0.02), \
            theme.font("semibold", h * 0.19, h * 0.006)
        # who scored takes the place of the score, which joins the team's name
        texts = (f"{name}   •   {score}", self.event.label, self.line) if self.line \
            else (name, self.event.label, score)
        logo, gap = h * 0.74, h * 0.16
        room = min(w - logo - gap - h * 0.5, h * (6.6 if self.line else 5.2))
        wide = min(room, max(paint.text_width(t, f) for t, f in zip(texts, fonts)))
        x = (w - logo - gap - wide) / 2
        paint.draw_logo(p, paint.box(x, h / 2, logo, logo), team, self.bg, ctx)
        soft = theme.dim_on(self.bg, self.fg, 0.12)
        for text, font, cy, color in zip(texts, fonts, (0.18, 0.49, 0.83),
                                         (soft, self.fg, self.fg)):
            paint.draw_text(p, paint.box(x + logo + gap, h * cy, wide, h * 0.4), text, font,
                            color, ctx, min_fit=0.5)

    def _slab(self, left: float, right: float) -> QPainterPath:
        """A piece of the band with slanted ends."""
        lean = self.h * 0.35
        path = QPainterPath(QPointF(left + lean, 0))
        for x, y in ((right + lean, 0), (right, self.h), (left, self.h)):
            path.lineTo(x, y)
        path.closeSubpath()
        return path

    def paint(self, p: QPainter, t: float) -> None:
        """Draw the moment ``t`` seconds after the start."""
        w, h = self.w, self.h
        lean, edge = h * 0.35, h * 0.16
        reach = w + lean + 3 * edge

        def crossing(since: float) -> float:
            part = min(1.0, max(0.0, since / SWEEP))
            return -lean - 2 * edge + reach * (1 - (1 - part) ** 3)

        head, tail = crossing(t), crossing(t - (self.seconds - SWEEP))
        if t < self.seconds - SWEEP:
            tail = -lean - 2 * edge - 1
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform)
        for i, color in enumerate(self.stripes):        # ahead of the colours, and behind
            for x in (head, tail - 3 * edge):
                p.fillPath(self._slab(x + i * edge, x + (i + 0.7) * edge), color)
        p.setClipPath(self._slab(tail, head), Qt.ClipOperation.IntersectClip)
        p.drawPixmap(0, 0, self.band)
        shine = (t % 1.7) / 1.0 * (w + 4 * h) - 2 * h
        light = paint.qc("#FFFFFF", 0.13)
        p.fillPath(self._slab(shine, shine + h * 0.5), light)
        p.fillPath(self._slab(shine + h * 0.62, shine + h * 0.72), light)
        since = t - SWEEP * 0.55
        if since > 0:                                   # the words land with a thump
            part = min(1.0, since / 0.22)
            scale = 1 + 0.55 * (1 - part) ** 2
            p.setOpacity(part)
            p.translate(w / 2, h / 2)
            p.scale(scale, scale)
            p.translate(-w / 2, -h / 2)
            p.drawPixmap(0, 0, self.words)
        p.restore()


class SplashWindow(QWidget):
    """Lies over a screen without ever taking a click, a key or the focus."""

    def __init__(self, ctx_source):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus
                         | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWindowTitle("ScoreBug score")
        self._ctx_source = ctx_source
        self._queue: list[tuple[ScoreEvent, object, bool, str]] = []
        self.splash: Splash | None = None
        self._began = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_MS)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)

    def play(self, event: ScoreEvent, screen, horn: bool = False, line: str = "") -> None:
        self._queue = (self._queue + [(event, screen, horn, line)])[-WAITING:]
        if self.splash is None:
            self._next()

    def _next(self) -> None:
        if not self._queue:
            self.stop()
            return
        event, screen, horn, line = self._queue.pop(0)
        area = screen.geometry()
        height = round(min(300, max(150, area.height() * 0.2)))
        self.setScreen(screen)
        self.setGeometry(QRect(area.left(), area.top() + round(area.height() * 0.4 - height / 2),
                               area.width(), height))
        ctx = self._ctx_source()
        ctx.dpr = screen.devicePixelRatio()
        self.splash = Splash(event, self.width(), self.height(), ctx, SCREEN_SECONDS, line)
        self._began = time.monotonic()
        self.show()
        keep_on_top(self)
        self._timer.start()
        if horn:
            sound_horn()

    def _tick(self) -> None:
        if time.monotonic() - self._began >= SCREEN_SECONDS:
            self._next()
        self.update()

    def drop(self, gone) -> None:
        """Take away a score that was called back, shown or still in the queue."""
        self._queue = [q for q in self._queue if not gone(q[0])]
        if self.splash and gone(self.splash.event):
            silence()
            self._next()

    def stop(self) -> None:
        self._timer.stop()
        self._queue.clear()
        self.splash = None
        self.hide()

    def paintEvent(self, event) -> None:
        if self.splash:
            p = QPainter(self)
            self.splash.paint(p, time.monotonic() - self._began)
            p.end()
