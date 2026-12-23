"""The "My teams" card: last result, next game, start time and channel."""
from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ..leagues import LEAGUES
from ..model import Game
from ..teams import TeamCard, side_of
from . import paint, theme

WIDTH, HEAD, ROW, FOOT = 520, 36, 74, 24
MOST = 9                            # rows; more would not fit a small screen
_MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def when(start: datetime | None, ctx: paint.Ctx) -> str:
    """"TONIGHT", "TODAY", "SAT" within the week, or "JAN 1"."""
    if start is None:
        return ""
    local = start.astimezone()
    away = (local.date() - (ctx.today or date.today())).days
    if away == 0:
        return "TONIGHT" if local.hour >= 17 else "TODAY"
    if away in (1, -1):
        return "TOMORROW" if away > 0 else "YESTERDAY"
    if -6 <= away <= 6:
        return paint.day_word(start, ctx)
    return f"{_MONTHS[local.month - 1]} {local.day}"


def clock(start: datetime, ctx: paint.Ctx) -> str:
    local = start.astimezone()
    if ctx.use_24h:
        return f"{local.hour:02d}:{local.minute:02d}"
    return f"{local.hour % 12 or 12}:{local.minute:02d} {'PM' if local.hour >= 12 else 'AM'}"


def rival(game: Game, abbr: str) -> str:
    """"vs STL" at home, "@ FLA" away."""
    return f"@ {game.home.abbr}" if side_of(game, abbr) == "away" else f"vs {game.away.abbr}"


def result(game: Game, abbr: str) -> tuple[str, str]:
    """("W", "5-2/OT"): my team's score first."""
    side = side_of(game, abbr)
    mine, theirs = (game.away_score, game.home_score) if side == "away" \
        else (game.home_score, game.away_score)
    if mine is None or theirs is None:
        return "", ""
    letter = "T" if not game.winner else "W" if game.winner == side else "L"
    extra = game.status.upper().partition("/")[2]
    return letter, f"{mine}-{theirs}" + (f" {extra}" if extra and extra != "9" else "")


def card_size(count: int, ctx: paint.Ctx) -> tuple[int, int]:
    rows = min(count, MOST)
    return round(ctx.u(WIDTH)), round(ctx.u(HEAD + ROW * max(1, rows) + FOOT))


def close_rect(ctx: paint.Ctx) -> QRectF:
    u = ctx.u
    return QRectF(u(WIDTH - 31), u(8), u(20), u(20))


def paint_card(p: QPainter, cards: list[TeamCard], ctx: paint.Ctx, busy: bool = False,
               hover: str = "") -> None:
    u = ctx.u
    w, h = card_size(len(cards), ctx)
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    outline = QPainterPath()
    outline.addRoundedRect(QRectF(0, 0, w, h), u(7), u(7))
    p.setClipPath(outline)
    p.fillRect(QRectF(0, 0, w, h), paint.qc("#10161C"))
    head = QRectF(0, 0, w, u(HEAD))
    p.fillRect(head, paint.qc("#1A222A"))
    p.fillRect(QRectF(0, 0, u(5), u(HEAD)), paint.qc(theme.GOLD))
    paint.draw_text(p, paint.box(u(16), u(HEAD / 2), u(200), u(24)), "MY TEAMS",
                    ctx.font("bold", 21, 1.2), theme.TEXT, ctx)
    if busy:
        paint.draw_text(p, paint.box(u(220), u(HEAD / 2), u(WIDTH - 264), u(20)), "UPDATING",
                        ctx.font("semibold", 14, 1.2), theme.DIM, ctx, "right")
    c, a = close_rect(ctx).center(), u(4.5)
    p.setPen(QPen(paint.qc(theme.TEXT if hover == "close" else theme.DIM), u(1.8)))
    p.drawLine(QPointF(c.x() - a, c.y() - a), QPointF(c.x() + a, c.y() + a))
    p.drawLine(QPointF(c.x() - a, c.y() + a), QPointF(c.x() + a, c.y() - a))
    if not cards:
        paint.draw_text(p, paint.box(u(16), u(HEAD + ROW / 2), w - u(32), u(24)),
                        "Pick your favourite teams in Settings.", ctx.font("medium", 18),
                        theme.TEXT, ctx)
    for i, card in enumerate(cards[:MOST]):
        _paint_row(p, QRectF(0, u(HEAD + ROW * i), w, u(ROW)), card, ctx,
                   hover == card.key and card.live is not None)
    foot = "Times are for this computer. Channels are the ones ESPN lists for the US."
    if len(cards) > MOST:
        foot = f"{len(cards) - MOST} more not shown. " + foot
    paint.draw_text(p, paint.box(u(16), h - u(FOOT / 2), w - u(32), u(16)), foot,
                    ctx.font("medium", 13), theme.DIM, ctx)
    p.setClipping(False)
    p.setPen(QPen(paint.qc("#FFFFFF", 0.16), max(1.0, u(1))))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), u(7), u(7))
    p.restore()


def _paint_row(p: QPainter, rect: QRectF, card: TeamCard, ctx: paint.Ctx, hot: bool) -> None:
    u, y = ctx.u, rect.top()
    league, _, abbr = card.key.partition(":")
    team = card.team
    if hot:
        p.fillRect(rect, paint.qc("#1D2730"))
    p.fillRect(QRectF(0, rect.bottom() - max(1.0, u(1)), rect.width(), max(1.0, u(1))),
               paint.qc(theme.CELL_LINE))
    if team:
        p.fillRect(QRectF(0, y, u(5), rect.height() - u(1)),
                   theme.chip_color(team.color, team.alt_color))
        paint.draw_logo(p, paint.box(u(16), rect.center().y(), u(46), u(46)), team,
                        paint.qc("#10161C"), ctx)
    name = team.name if team else abbr
    paint.draw_text(p, paint.box(u(74), y + u(27), u(142), u(24)), name.upper(),
                    ctx.font("bold", 22, 0.3), theme.TEXT, ctx)
    label = LEAGUES[league].label
    paint.draw_text(p, paint.box(u(74), y + u(49), u(142), u(18)),
                    f"{label}   {card.record}".strip(), ctx.font("semibold", 15, 0.3), theme.DIM, ctx)
    small, big, mid = ctx.font("semibold", 13, 1.0), ctx.font("bold", 20, 0.2), \
        ctx.font("semibold", 15, 0.2)

    def column(x: float, width: float, title: str, main: str, extra: str, color=theme.TEXT,
               title_color=theme.DIM) -> None:
        for text, font, cy, shade in ((title, small, 15, title_color), (main, big, 35, color),
                                      (extra, mid, 56, theme.DIM)):
            paint.draw_text(p, paint.box(u(x), y + u(cy), u(width), u(24)), text, font, shade, ctx)

    if card.problem and not (card.live or card.last or card.next):
        lines = paint.wrap_lines(card.problem, ctx.font("medium", 16), u(WIDTH - 240), 2)
        for i, line in enumerate(lines):
            paint.draw_text(p, paint.box(u(226), rect.center().y() + u(20 * i - 10 * (len(lines) - 1)),
                                         u(WIDTH - 240), u(20)), line, ctx.font("medium", 16),
                            theme.DIM, ctx)
        return
    if card.last:
        letter, score = result(card.last, abbr)
        color = {"W": "#6FD08C", "L": "#FF8A80"}.get(letter, theme.TEXT)
        column(226, 126, f"LAST  {when(card.last.start, ctx)}", f"{letter} {score}".strip(),
               rival(card.last, abbr), color)
    if card.live:
        g = card.live
        score = f"{g.away.abbr} {g.away_score or 0}  {g.home.abbr} {g.home_score or 0}"
        column(364, 144, "LIVE", score, paint.status_words(g), title_color="#FF6B7F")
    elif card.next:
        g = card.next
        time_ = "TIME TBD" if g.status.upper() == "TBD" else \
            g.status.upper() or clock(g.start, ctx)
        channel = paint.channel_name(g.broadcast, mid, u(80))
        column(364, 144, f"NEXT  {when(g.start, ctx)}", time_,
               "   ".join(t for t in (rival(g, abbr), channel) if t))
    else:
        column(364, 144, "NEXT", "–", "Not scheduled yet")


class TeamsWindow(QWidget):
    game_clicked = Signal(str)

    def __init__(self, ctx_source, area_source):
        """``area_source()`` gives (free area of the bar's screen, bar at the top?)."""
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setWindowTitle("ScoreBug my teams")
        self._ctx_source, self._area_source = ctx_source, area_source
        self.cards: list[TeamCard] = []
        self.busy = False
        self._hover = ""

    def ctx(self) -> paint.Ctx:
        ctx = self._ctx_source()
        ctx.dpr = self.devicePixelRatioF()
        return ctx

    def set_cards(self, cards: list[TeamCard], busy: bool) -> None:
        if (cards, busy) != (self.cards, self.busy):
            self.cards, self.busy = cards, busy
            self.place()

    def place(self) -> None:
        """In the corner of the free area that is next to the start of the bar."""
        width, height = card_size(len(self.cards), self.ctx())
        area, top = self._area_source()
        self.setFixedSize(width, height)
        self.move(QPoint(area.left() + 12, area.top() + 12 if top
                         else max(area.top(), area.top() + area.height() - height - 12)))
        self.update()

    def _at(self, pos: QPointF) -> str:
        ctx = self.ctx()
        if close_rect(ctx).adjusted(-4, -4, 4, 4).contains(pos):
            return "close"
        row = int((pos.y() - ctx.u(HEAD)) // ctx.u(ROW))
        return self.cards[row].key if 0 <= row < min(len(self.cards), MOST) else ""

    def mouseMoveEvent(self, event) -> None:
        hover = self._at(event.position())
        card = next((c for c in self.cards if c.key == hover), None)
        self.setCursor(Qt.CursorShape.PointingHandCursor
                       if hover == "close" or card and card.live else Qt.CursorShape.ArrowCursor)
        if hover != self._hover:
            self._hover = hover
            self.update()

    def leaveEvent(self, event) -> None:
        self._hover = ""
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        at = self._at(event.position())
        card = next((c for c in self.cards if c.key == at), None)
        if at == "close":
            self.hide()
        elif card and card.live:
            self.game_clicked.emit(card.live.key)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        paint_card(p, self.cards, self.ctx(), self.busy, self._hover)
        p.end()
