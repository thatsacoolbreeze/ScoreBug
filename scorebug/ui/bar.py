"""The bottom line.

``BarModel`` holds what is on the strip and paints it; it has no window, so the
tests and screenshot tool drive it directly. ``BarWidget`` adds the window, the
timers and the mouse.
"""
from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from PySide6.QtCore import QElapsedTimer, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from ..leagues import LEAGUES
from ..model import Game, ScoreEvent, Snapshot, State
from ..settings import Settings
from ..slate import PIN_MOST, order_games, pin_games, select_games
from . import paint, theme

FLIP_SECONDS = 0.35
HOLD_SECONDS = 15.0         # how long a mouse that lies still holds the page
ALERT_SECONDS = 4.0
ALERT_PATIENCE = 20.0       # how long a scoring alert waits for its page
CLOSE_SECONDS = 8.0
CLOSE_PATIENCE = 90.0       # a close finish is worth a full turn of the bar
SCROLL_SPEEDS = (30, 60, 90, 120, 150)   # design units per second for speed 1 to 5
# Each repaint of a full-width window costs the same however little changed, so
# the strip is redrawn about 30 times a second, a whole number of pixels further.
SCROLL_FRAME_MS = 33


def stale_after(league: str) -> timedelta:
    return timedelta(seconds=LEAGUES[league].stale_after)


def delayed_leagues(snapshot: Snapshot, now: datetime | None = None) -> frozenset:
    """Leagues with a live game whose last good fetch is too old (spec 3)."""
    now = now or datetime.now(timezone.utc)
    live = {g.league for g in snapshot.games if g.state is State.LIVE}
    return frozenset(s.league for s in snapshot.leagues
                     if s.league in live and s.updated and now - s.updated > stale_after(s.league))


def score_taken_back(event: ScoreEvent, game: Game) -> bool:
    """True if the score has since dropped below what the alert announced."""
    if not event.side:
        return False
    now = getattr(game, f"{event.side}_score")
    then = getattr(event.game, f"{event.side}_score")
    return then is not None and (now is None or now < then)


def empty_message(snapshot: Snapshot | None, leagues, day: str) -> tuple[str, bool]:
    """(what to say when there is no game to show, is it a fault)."""
    if snapshot is None:
        return "Loading scores…", False
    if any(s.failing for s in snapshot.leagues):
        return "Can't reach the score feed, retrying", True
    if not snapshot.leagues or any(s.updated is None for s in snapshot.leagues):
        return "Loading scores…", False
    names = ", ".join(LEAGUES[k].label for k in leagues if k in LEAGUES)
    when = {"today": "today", "yesterday": "yesterday", "tomorrow": "tomorrow"}.get(day, "today")
    return f"No {names} games {when}", False


@dataclass(frozen=True)
class Page:
    league: str
    index: int                  # page number within the league
    keys: tuple[str, ...]
    cell_w: float


@dataclass(frozen=True)
class Item:
    """One piece of the strip: a league tab or a game."""
    kind: str                   # "tab" | "cell"
    league: str
    key: str
    x: float
    w: float


class BarModel:
    def __init__(self, settings: Settings, logos: paint.LogoCache | None = None,
                 clock=time.monotonic):
        self.settings = settings
        self.logos = logos
        self.clock = clock
        self.width = 1280.0
        self.dpr = 1.0
        self.snapshot: Snapshot | None = None
        self.games: dict[str, Game] = {}
        self.order: dict[str, list[str]] = {}
        self.pinned: list[str] = []     # games that never leave the front of the bar
        self.pages: list[Page] = []
        self.page = 0
        self.belt: list[Item] = []      # the pieces on and around the screen
        self.belt_width = 0.0           # length of one whole turn of the leagues
        self._ghosts: dict[str, Game] = {}      # gone from the feed, still on screen
        self.offset = 0.0
        self.delayed: frozenset = frozenset()
        self.alerts: dict[str, list] = {}       # key -> [event, shown_until | None, born]
        self.selected: frozenset = frozenset()  # games whose score bug is open
        self.logo_generation = 0
        self.today: date | None = None
        self._date = date.today()
        self._cache: dict[str, tuple[tuple, QPixmap]] = {}
        self._tabs: dict[str, tuple[tuple, QPixmap]] = {}
        self.renders = 0                        # cells painted, for tests

    # ------------------------------------------------------------- basics
    @property
    def height(self) -> int:
        return round(paint.BAR_H * self.settings.scale)

    @property
    def scrolling(self) -> bool:
        return self.settings.motion == "scroll"

    def ctx(self) -> paint.Ctx:
        s = self.settings
        return paint.Ctx(s=s.scale, dpr=self.dpr, use_24h=s.use_24h, show_odds=s.show_odds,
                         logos=self.logos, delayed=self.delayed, today=self.today)

    def u(self, value: float) -> float:
        return value * self.settings.scale

    @property
    def mine(self) -> list[str]:
        """Favourite teams and followed games, as slate.py takes them."""
        return self.settings.favourites + self.settings.followed

    @property
    def pin_width(self) -> float:
        """Room taken by the pinned games. Pages and scrolling start after it."""
        if not self.pinned:
            return 0.0
        return round(self.u(paint.PIN_W)) + len(self.pinned) * round(self.u(paint.CELL_W))

    @property
    def view_width(self) -> float:
        return self.width - self.pin_width

    def _pin_room(self) -> int:
        """Always leave two games' room for everything else."""
        fit = (self.width - self.u(paint.PIN_W + paint.TAB_W)) // self.u(paint.CELL_W)
        return min(PIN_MOST, max(0, int(fit) - 2))

    def _choose_pins(self) -> None:
        games = [g for g in self.games.values() if g.league in self.settings.leagues]
        self.pinned = pin_games(games, self.settings.favourites, self.settings.followed,
                                self._pin_room(), self.pinned)

    def current(self) -> Page | None:
        return self.pages[self.page] if self.pages else None

    # ------------------------------------------------------------- data
    def set_size(self, width: float, dpr: float = 1.0) -> None:
        if (width, dpr) != (self.width, self.dpr):
            if dpr != self.dpr and self.logos:
                self.logos.clear_scaled()
            self.width, self.dpr = width, dpr
            if self.snapshot is not None:
                self.apply(Snapshot(self.snapshot.games, self.snapshot.leagues))  # room for pins
            else:
                self.layout()

    def apply(self, snapshot: Snapshot) -> None:
        """Take new data without moving the reader's place."""
        first = self.snapshot is None
        old = self.games
        self.snapshot = snapshot
        self.games = {g.key: g for g in snapshot.games}
        on_belt = {i.key for i in self.belt}
        self._ghosts = {k: g for k, g in {**self._ghosts, **old}.items()
                        if k in on_belt and k not in self.games}
        self.delayed = delayed_leagues(snapshot)
        self._choose_pins()
        for league in self.settings.leagues:
            games = [g for g in snapshot.games if g.league == league and g.key not in self.pinned]
            shown = [k for k in self.order.get(league, [])
                     if k in self.games and k not in self.pinned]
            picked = select_games(league, games, self.mine, keep=shown)
            keys = [g.key for g in picked]
            # games already there stay in their places; newcomers join at the end
            chosen = set(keys)
            kept = [k for k in shown if k in chosen]
            self.order[league] = kept + [k for k in keys if k not in set(kept)]
        for event in snapshot.events:
            if self.settings.score_alerts or not event.side:
                self.alerts[event.game.key] = [event, None, self.clock()]
        for key, (event, _, _) in list(self.alerts.items()):
            if key in self.games and score_taken_back(event, self.games[key]):
                del self.alerts[key]
        self.layout(hold=not first)

    def refresh_delayed(self) -> bool:
        if self.snapshot is None:
            return False
        delayed = delayed_leagues(self.snapshot)
        changed, self.delayed = delayed != self.delayed, delayed
        return changed

    def apply_settings(self) -> None:
        """After the user changes settings: re-choose, re-order, re-lay out."""
        self.order.clear()
        self.pinned = []
        self._cache.clear()
        self.belt, self.offset, self._ghosts = [], 0.0, {}
        s = self.settings
        self.alerts = {k: a for k, a in self.alerts.items()
                       if (s.score_alerts if a[0].side else s.close_alerts)}
        if self.logos:
            self.logos.clear_scaled()
        snapshot, self.snapshot = self.snapshot, None
        if snapshot:
            self.apply(Snapshot(snapshot.games, snapshot.leagues, ()))
        else:
            self.layout()

    def logo_ready(self, url: str) -> None:
        if self.logos:
            self.logos.forget(url)
        self.logo_generation += 1
        self._cache.clear()

    def resort(self, league: str) -> None:
        """Bring one league back into spec order; only done as it comes on screen."""
        keys = [k for k in self.order.get(league, []) if k in self.games]
        ordered = order_games([self.games[k] for k in keys], self.mine)
        self.order[league] = [g.key for g in ordered]

    def out_of_order(self) -> bool:
        """Would the page on screen be arranged differently if it were sorted now?"""
        page = self.current()
        if page is None:
            return False
        keys = [k for k in self.order.get(page.league, []) if k in self.games]
        games = [self.games[k] for k in keys]
        return [g.key for g in order_games(games, self.mine)] != keys

    def message(self) -> tuple[str, bool]:
        return empty_message(self.snapshot, self.settings.leagues, self.settings.day)

    # ------------------------------------------------------------- layout
    def _league_keys(self) -> list[tuple[str, list[str]]]:
        out = []
        for league in self.settings.leagues:
            keys = [k for k in self.order.get(league, []) if k in self.games]
            if keys:
                out.append((league, keys))
        return out

    def layout(self, hold: bool = False) -> None:
        """``hold`` keeps the games on the visible page exactly where they are."""
        self._layout_pages(hold)
        self.belt_width = sum(self._item_width(kind) for kind, _, _ in self._sequence())
        self._fill()
        keep = {i.key for i in self.belt} | set(self.games)
        for key in [k for k in self._cache if k not in keep]:
            del self._cache[key]

    def _layout_pages(self, hold: bool = False) -> None:
        before = self.current()
        avail = max(self.view_width - self.u(paint.TAB_W), self.u(paint.CELL_W))
        fit = max(1, int(avail // self.u(paint.CELL_W)))
        pages: list[Page] = []
        held = None
        for league, keys in self._league_keys():
            cell = avail / fit
            if len(keys) < fit and avail / len(keys) <= 1.35 * self.u(paint.CELL_W):
                cell = avail / len(keys)
            chunks = [(keys[i:i + fit], cell) for i in range(0, len(keys), fit)]
            anchor = next((k for k in before.keys if k in keys), None) \
                if hold and before and before.league == league else None
            if anchor:
                # the visible page starts at the same game, with cells the same width
                start = keys.index(anchor)
                room = max(1, int((avail + 0.5) // before.cell_w))
                head = [(keys[i:min(i + fit, start)], cell) for i in range(0, start, fit)]
                rest = keys[start + room:]
                held = len(pages) + len(head)
                chunks = head + [(keys[start:start + room], before.cell_w)] \
                    + [(rest[i:i + fit], cell) for i in range(0, len(rest), fit)]
            for n, (chunk, width) in enumerate(chunks):
                pages.append(Page(league, n, tuple(chunk), width))
        self.pages = pages
        if held is not None:
            self.page = held
        elif not pages or before is None:
            self.page = 0
        else:
            same = [i for i, p in enumerate(pages) if p.league == before.league]
            self.page = same[min(before.index, len(same) - 1)] if same \
                else min(self.page, len(pages) - 1)

    # The scrolling strip is a stream: a piece is chosen as it comes on at the
    # edge and never changes place afterwards, so a new order can only ever
    # arrive from off screen.
    def _sequence(self) -> list[tuple[str, str, str]]:
        out = []
        for league, keys in self._league_keys():
            out.append(("tab", league, f"tab:{league}"))
            out.extend(("cell", league, key) for key in keys)
        return out

    def _item_width(self, kind: str) -> float:
        return self.u(paint.TAB_W if kind == "tab" else paint.CELL_W)

    def _neighbour(self, step: int) -> tuple[str, str, str]:
        """What belongs after (step 1) or before (step -1) the end of the stream."""
        sequence = self._sequence()
        where = {key: i for i, (_, _, key) in enumerate(sequence)}
        stream = reversed(self.belt) if step > 0 else iter(self.belt)
        at = next((where[i.key] for i in stream if i.key in where), None)
        if at is None:
            return sequence[0]
        if step > 0 and at == len(sequence) - 1:       # a new turn starts freshly sorted
            for league in self.settings.leagues:
                self.resort(league)
            return self._sequence()[0]
        return sequence[(at + step) % len(sequence)]

    def _fill(self) -> None:
        """Make the stream cover the screen, and forget what is long gone."""
        if not self.belt_width:
            self.belt = []
            return
        if not self.belt:
            kind, league, key = self._sequence()[0]
            self.belt = [Item(kind, league, key, self.offset, self._item_width(kind))]
        while self.belt[-1].x + self.belt[-1].w < self.offset + self.view_width:
            kind, league, key = self._neighbour(1)
            x = self.belt[-1].x + self.belt[-1].w
            self.belt.append(Item(kind, league, key, x, self._item_width(kind)))
        while self.belt[0].x > self.offset:
            kind, league, key = self._neighbour(-1)
            w = self._item_width(kind)
            self.belt.insert(0, Item(kind, league, key, self.belt[0].x - w, w))
        while len(self.belt) > 1 and self.belt[0].x + self.belt[0].w <= self.offset - self.width:
            del self.belt[0]
        while len(self.belt) > 1 and self.belt[-1].x >= self.offset + 2 * self.width:
            del self.belt[-1]

    # ------------------------------------------------------------- movement
    def next_page(self, step: int = 1) -> None:
        if not self.pages:
            return
        here = self.pages[self.page]
        target = (self.page + step) % len(self.pages)
        league, index = self.pages[target].league, self.pages[target].index
        if league != here.league or index == 0:        # sorted as it comes on screen
            self.resort(league)
            self.page = target
            self._layout_pages()
            self.page = next((i for i, p in enumerate(self.pages)
                              if (p.league, p.index) == (league, index)),
                             min(target, len(self.pages) - 1))
        else:
            self.page = target

    def go_to(self, key: str) -> None:
        """Turn to the page with this game."""
        page = next((p for p in self.pages if key in p.keys), None)
        here = self.current()
        if page is None or here is None:
            return
        if page.league != here.league:
            self.resort(page.league)
            self._layout_pages()
        self.page = next(i for i, p in enumerate(self.pages) if key in p.keys)

    def scroll(self, distance: float) -> None:
        if self.belt_width:
            self.offset += distance
            self._fill()

    def scroll_step(self) -> float:
        """Distance per frame: whole device pixels, so the motion is even."""
        speed = self.u(SCROLL_SPEEDS[self.settings.scroll_speed - 1])
        return max(1, round(speed * self.dpr * SCROLL_FRAME_MS / 1000)) / self.dpr

    # ------------------------------------------------------------- alerts
    def visible_keys(self) -> set[str]:
        if not self.scrolling:
            page = self.current()
            return set(self.pinned) | (set(page.keys) if page else set())
        return set(self.pinned) | {item.key for item, x in self._belt_positions() if item.kind == "cell"}

    def tick_alerts(self) -> bool:
        """Start, and retire, the score alerts. True if anything changed."""
        if not self.alerts:
            return False
        now, visible, changed = self.clock(), self.visible_keys(), False
        for key, entry in list(self.alerts.items()):
            event, until, born = entry
            close = not event.side
            patience = CLOSE_PATIENCE if close else ALERT_PATIENCE
            if key not in self.games or (until is not None and now >= until) \
                    or (until is None and now - born > patience) \
                    or (close and self.games[key].state is not State.LIVE):
                del self.alerts[key]
                changed = True
            elif until is None and key in visible:
                entry[1] = now + (CLOSE_SECONDS if close else ALERT_SECONDS)
                changed = True
        return changed

    def close_waiting(self) -> str:
        """A close game on another page, once nothing on this one is being announced."""
        visible = self.visible_keys()
        if any(until is not None and key in visible for key, (_, until, _) in self.alerts.items()):
            return ""
        paged = {k for p in self.pages for k in p.keys}
        return next((key for key, (event, until, _) in self.alerts.items()
                     if until is None and not event.side and key in paged - visible), "")

    def alert_for(self, key: str) -> ScoreEvent | None:
        entry = self.alerts.get(key)
        return entry[0] if entry and entry[1] is not None else None

    # ------------------------------------------------------------- painting
    def _cell(self, key: str, width: int) -> QPixmap:
        game = self.games.get(key) or self._ghosts[key]
        alert = self.alert_for(key)
        s = self.settings
        signature = (game, alert, game.league in self.delayed, width, self.height, self.dpr,
                     s.use_24h, s.show_odds, key in self.selected, self.logo_generation,
                     self._date)
        cached = self._cache.get(key)
        if cached and cached[0] == signature:
            return cached[1]
        pix = self._blank(width, self.height)
        p = QPainter(pix)
        rect = QRectF(0, 0, width, self.height)
        if alert:
            paint.paint_alert(p, rect, alert, self.ctx(), game)
        else:
            paint.paint_cell(p, rect, game, self.ctx(), key in self.selected)
        p.end()
        self.renders += 1
        self._cache[key] = (signature, pix)
        return pix

    def _blank(self, width: float, height: float) -> QPixmap:
        pix = QPixmap(max(1, round(width * self.dpr)), max(1, round(height * self.dpr)))
        pix.setDevicePixelRatio(self.dpr)
        pix.fill(Qt.GlobalColor.transparent)
        return pix

    def _snap(self, x: float) -> float:
        return round(x * self.dpr) / self.dpr

    def cell_rects(self) -> list[tuple[str, QRectF]]:
        """Where each game is, for drawing and for clicks. Pinned games come first."""
        h = self.height
        pins = self.pin_rects()
        if self.scrolling:
            view = QRectF(self.pin_width, 0, self.view_width, h)
            return pins + [(i.key, QRectF(x, 0, i.w, h) & view)
                           for i, x in self._belt_positions() if i.kind == "cell"]
        return pins + self._page_rects()

    def pin_rects(self) -> list[tuple[str, QRectF]]:
        cell = round(self.u(paint.CELL_W))
        start = round(self.u(paint.PIN_W))
        return [(key, QRectF(start + i * cell, 0, cell, self.height))
                for i, key in enumerate(self.pinned)]

    def _page_rects(self) -> list[tuple[str, QRectF]]:
        h, page = self.height, self.current()
        if page is None:
            return []
        start = self.pin_width + self.u(paint.TAB_W)
        edges = [round(start + i * page.cell_w) for i in range(len(page.keys) + 1)]
        return [(key, QRectF(edges[i], 0, edges[i + 1] - edges[i], h))
                for i, key in enumerate(page.keys)]

    def _belt_positions(self):
        """Every piece of the stream that is on screen, with where it is drawn."""
        self._fill()
        for item in self.belt:
            x = self.pin_width + item.x - self.offset
            if x + item.w > self.pin_width and x < self.width:
                yield item, x

    def _day_note(self) -> str:
        return "" if self.settings.day == "today" else self.settings.day.upper()

    def _paint_tab(self, p: QPainter, x: float, league: str) -> None:
        signature = (self.settings.scale, self.dpr, self._day_note(), league in self.delayed,
                     bool(self.unreachable()))
        cached = self._tabs.get(league)
        if not cached or cached[0] != signature:
            pix = self._blank(self.u(paint.TAB_W), self.height)
            painter = QPainter(pix)
            paint.paint_tab(painter, QRectF(0, 0, self.u(paint.TAB_W), self.height),
                            LEAGUES[league].label, self.ctx(), *signature[2:])
            painter.end()
            cached = self._tabs[league] = (signature, pix)
        p.drawPixmap(QPointF(x, 0), cached[1])

    def unreachable(self) -> list[str]:
        """Followed leagues that are failing and have nothing on the bar."""
        have = {g.league for g in self.games.values()}
        return [LEAGUES[s.league].label for s in (self.snapshot.leagues if self.snapshot else ())
                if s.failing and s.league not in have and s.league in self.settings.leagues]

    def _filler_text(self) -> tuple[str, bool]:
        lost = self.unreachable()
        if lost:
            return f"Can't reach {', '.join(lost)}, retrying", True
        day = (self.today or date.today()) + timedelta(
            days={"yesterday": -1, "tomorrow": 1}.get(self.settings.day, 0))
        return f"{day:%A, %B} {day.day}".upper(), False

    def render(self, p: QPainter) -> None:
        """Paint the whole strip as it is now."""
        self._date = self.today or date.today()     # once per frame, not per cell
        ctx = self.ctx()
        full = QRectF(0, 0, self.width, self.height)
        paint.paint_bar_background(p, full, ctx, self.settings.edge)
        self.render_pins(p)
        left = self.pin_width
        if not self.pages and self.pinned:      # every game there is has been pinned
            paint.paint_filler(p, QRectF(left, 0, self.width - left, self.height),
                               self._filler_text()[0], ctx)
            return
        if not self.pages:
            tab = self.u(paint.TAB_W)
            keys = [k for k in self.settings.leagues if k in LEAGUES]
            label = LEAGUES[keys[0]].label if len(keys) == 1 else "LIVE"
            text, fault = self.message()
            paint.paint_tab(p, QRectF(0, 0, tab, self.height), "SCORES" if label == "LIVE" else label,
                            ctx, self._day_note())
            paint.paint_message(p, QRectF(tab, 0, self.width - tab, self.height), text, ctx, fault)
            return
        if self.scrolling:
            p.save()
            if left:
                p.setClipRect(QRectF(left, 0, self.view_width, self.height))
            for item, x in self._belt_positions():
                x = self._snap(x)
                if item.kind == "tab":
                    self._paint_tab(p, x, item.league)
                else:
                    p.drawPixmap(QPointF(x, 0), self._cell(item.key, round(item.w)))
            p.restore()
            return
        page = self.current()
        end = left + self.u(paint.TAB_W)
        for key, rect in self._page_rects():
            p.drawPixmap(rect.topLeft(), self._cell(key, int(rect.width())))
            end = rect.right()
        self._paint_tab(p, left, page.league)
        text, warn = self._filler_text()
        space = QRectF(end, 0, self.width - end, self.height)
        if warn:
            paint.paint_message(p, space, text, ctx, True)
        else:
            paint.paint_filler(p, space, text, ctx)

    def render_pins(self, p: QPainter) -> None:
        if not self.pinned:
            return
        paint.paint_pin_strip(p, QRectF(0, 0, round(self.u(paint.PIN_W)), self.height), self.ctx())
        for key, rect in self.pin_rects():
            p.drawPixmap(rect.topLeft(), self._cell(key, int(rect.width())))

    def page_pixmap(self) -> QPixmap:
        pix = self._blank(self.width, self.height)
        p = QPainter(pix)
        self.render(p)
        p.end()
        return pix


# ====================================================================== window
class BarWidget(QWidget):
    game_clicked = Signal(str)
    menu_requested = Signal(QPoint)
    settings_requested = Signal()
    teams_requested = Signal()
    hide_requested = Signal()

    def __init__(self, model: BarModel):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setWindowTitle("ScoreBug")
        self.model = model
        self.paused = False
        self._hover = False
        self._resting = False                   # the mouse is over the bar, but forgotten
        self._pointer, self._touched = QPoint(), 0.0
        self._hot = ""
        self._flip_from: QPixmap | None = None
        self._flip_to: QPixmap | None = None
        self._flip_dir = 1
        self._wheel = 0
        self._pending: Snapshot | None = None

        self._page_timer = QTimer(self)
        self._page_timer.setSingleShot(True)
        self._page_timer.timeout.connect(lambda: self.flip(1))
        self._anim = QTimer(self)
        self._anim.setTimerType(Qt.TimerType.PreciseTimer)
        self._anim.setInterval(16)
        self._anim.timeout.connect(self._frame)
        self._elapsed = QElapsedTimer()
        self._last = 0.0
        self._hover_timer = QTimer(self)
        self._hover_timer.setInterval(500)
        self._hover_timer.timeout.connect(self._check_pointer)
        self._alert_timer = QTimer(self)
        self._alert_timer.setInterval(250)
        self._alert_timer.timeout.connect(self._check_alerts)

    # ------------------------------------------------------------- data
    def apply_snapshot(self, snapshot: Snapshot) -> None:
        if self._flip_from is not None:       # never change a page mid-flip
            if self._pending is not None and self._pending.events:
                snapshot = Snapshot(snapshot.games, snapshot.leagues,
                                    self._pending.events + snapshot.events)
            self._pending = snapshot
            return
        self.model.apply(snapshot)
        self._check_alerts()
        self._sync_timers()
        self.update()

    def refresh_view(self) -> None:
        self._end_flip()
        self._sync_timers()
        self.update()

    def set_selected(self, keys: frozenset) -> None:
        if keys != self.model.selected:
            self.model.selected = keys
            self.update()

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        self._sync_timers()

    # ------------------------------------------------------------- timers
    def _moving(self) -> bool:
        return self.isVisible() and not self.paused \
            and (not self._hover or self._resting)

    def _sync_timers(self) -> None:
        """Run only the timers that have something to do."""
        model = self.model
        flipping = self._flip_from is not None
        scrolling = model.scrolling and bool(model.belt) and self._moving()
        if flipping or scrolling:
            self._anim.setInterval(16 if flipping else SCROLL_FRAME_MS)
            if not self._anim.isActive():
                self._elapsed.restart()
                self._last = 0.0
                self._anim.start()
        else:
            self._anim.stop()
        paging = not model.scrolling and self._moving() and not flipping \
            and (len(model.pages) > 1 or model.out_of_order())
        if not paging:
            self._page_timer.stop()
        elif not self._page_timer.isActive():
            self._page_timer.start(model.settings.page_seconds * 1000)
        if model.alerts and self.isVisible():
            if not self._alert_timer.isActive():
                self._alert_timer.start()
        else:
            self._alert_timer.stop()

    def _check_alerts(self) -> None:
        if self.model.tick_alerts() and self._flip_from is None:
            self.update()
        if not self.model.alerts:
            self._alert_timer.stop()
        elif self._moving() and not self.model.scrolling and self._flip_from is None \
                and (key := self.model.close_waiting()):
            self.flip(1, key)

    def flip(self, step: int, key: str = "") -> None:
        """Turn the page, or go straight to the one with ``key`` on it."""
        model = self.model
        if model.scrolling:
            model.scroll(step * model.u(paint.CELL_W))
            self.update()
            return
        if self._flip_from is not None or not (len(model.pages) > 1 or model.out_of_order()):
            return
        self._page_timer.stop()
        self._flip_from = model.page_pixmap()
        model.go_to(key) if key else model.next_page(step)
        model.tick_alerts()
        self._flip_to = model.page_pixmap()
        self._flip_dir = 1 if step >= 0 else -1
        self._elapsed.restart()
        self._last = 0.0
        self._anim.setInterval(16)
        self._anim.start()
        self.update()

    def _end_flip(self) -> None:
        if self._flip_from is None:
            return
        self._flip_from = self._flip_to = None
        pending, self._pending = self._pending, None
        if pending is not None:
            self.model.apply(pending)
            self._check_alerts()

    def _frame(self) -> None:
        now = self._elapsed.nsecsElapsed() / 1e9
        if self._flip_from is not None:
            if now >= FLIP_SECONDS:
                self._end_flip()
                self._sync_timers()
        elif self.model.scrolling:
            # Elapsed time sets the distance, counted in whole frames so timer
            # jitter cannot make uneven steps; a stall is not a jump.
            frame = SCROLL_FRAME_MS / 1000
            frames = round((now - self._last) / frame)
            if frames < 1:
                return
            self.model.scroll(min(frames, 3) * self.model.scroll_step())
            self._last = now if frames > 3 else self._last + frames * frame
        self.update()

    # ------------------------------------------------------------- window
    def place(self, area: QRect) -> None:
        """Sit inside the screen's free area, so the taskbar is never covered."""
        h = self.model.height
        y = area.top() if self.model.settings.edge == "top" else area.top() + area.height() - h
        self.setGeometry(area.left(), y, area.width(), h)
        self.setFixedSize(area.width(), h)
        self.move(area.left(), y)
        self.model.set_size(area.width(), self.devicePixelRatioF())
        self.refresh_view()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._hover = self._resting = False
        self._sync_timers()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._end_flip()
        self._page_timer.stop()
        self._anim.stop()
        self._alert_timer.stop()
        self._hover_timer.stop()

    def paintEvent(self, event) -> None:
        model = self.model
        if model.dpr != self.devicePixelRatioF():
            model.set_size(model.width, self.devicePixelRatioF())
        p = QPainter(self)
        if self._flip_from is not None:
            t = min(1.0, self._elapsed.nsecsElapsed() / 1e9 / FLIP_SECONDS)
            eased = t * t * (3 - 2 * t)
            shift = round(eased * self.height() * model.dpr) / model.dpr
            ctx = model.ctx()
            paint.paint_bar_background(p, QRectF(self.rect()), ctx, model.settings.edge)
            p.save()
            p.setClipRect(QRectF(model.pin_width, 0, model.view_width, self.height()))
            p.drawPixmap(QPointF(0, -self._flip_dir * shift), self._flip_from)
            p.drawPixmap(QPointF(0, self._flip_dir * (self.height() - shift)), self._flip_to)
            p.restore()
            model.render_pins(p)
        else:
            model.render(p)
        if self._hover:
            paint.paint_controls(p, QRectF(self.rect()), model.ctx(), self._hot)
        p.end()

    # ------------------------------------------------------------- mouse
    def _control_at(self, pos: QPointF) -> str:
        rects = paint.control_rects(QRectF(self.rect()), self.model.ctx())
        return next((n for n, r in rects.items() if r.contains(pos)), "")

    def _on_star(self, pos: QPointF) -> bool:
        return bool(self.model.pinned) and pos.x() < self.model.u(paint.PIN_W)

    def key_at(self, pos: QPointF) -> str:
        return next((k for k, r in self.model.cell_rects() if r.contains(pos)), "")

    def enterEvent(self, event) -> None:
        self._hover = True
        self._touch()
        self._hover_timer.start()
        self._sync_timers()
        self.update()

    def _touch(self) -> None:
        """The mouse is in use: hold the page from now."""
        self._pointer, self._touched = QCursor.pos(), self.model.clock()
        if self._resting:
            self._resting = False
            self._sync_timers()

    def _check_pointer(self) -> None:
        """Windows does not always say that the mouse has left, and a mouse may be
        left lying on the bar. Neither may stop the pages for good."""
        pos = QCursor.pos()
        if pos != self._pointer:
            if not self.rect().contains(self.mapFromGlobal(pos)):
                self.leaveEvent(None)
                return
            self._touch()
        elif not self._resting and self.model.clock() - self._touched >= HOLD_SECONDS:
            self._resting = True
            self._sync_timers()

    def leaveEvent(self, event) -> None:
        self._hover_timer.stop()
        self._hover = self._resting = False
        self._hot = ""
        self._sync_timers()
        self.update()

    def mouseMoveEvent(self, event) -> None:
        hot = self._control_at(event.position())
        over = bool(hot or self._on_star(event.position()) or self.key_at(event.position()))
        self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.ArrowCursor)
        if hot != self._hot:
            self._hot = hot
            self.update()

    def mousePressEvent(self, event) -> None:
        self._touch()
        if event.button() == Qt.MouseButton.RightButton:
            self.menu_requested.emit(event.globalPosition().toPoint())
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        control = self._control_at(event.position()) if self._hover else ""
        if control in ("prev", "next"):
            self.flip(1 if control == "next" else -1)
        elif control == "settings":
            self.settings_requested.emit()
        elif control == "hide":
            self.hide_requested.emit()
        elif self._on_star(event.position()):
            self.teams_requested.emit()
        elif self._flip_from is None and (key := self.key_at(event.position())):
            self.game_clicked.emit(key)

    def wheelEvent(self, event) -> None:
        self._touch()
        delta = event.angleDelta().y() or event.angleDelta().x()
        if (delta > 0) != (self._wheel > 0):
            self._wheel = 0
        self._wheel += delta            # touchpads send a notch in many small pieces
        if abs(self._wheel) >= 120:
            self.flip(-1 if self._wheel > 0 else 1)
            self._wheel = 0

    def reassert_topmost(self) -> None:
        keep_on_top(self)


def keep_on_top(widget: QWidget) -> None:
    """Put a window back above the others without giving it the focus."""
    if not widget.isVisible() or sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes
    set_pos = ctypes.windll.user32.SetWindowPos
    set_pos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                        ctypes.c_int, wintypes.UINT]
    # HWND_TOPMOST; SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_NOOWNERZORDER
    set_pos(int(widget.winId()), wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0200)
