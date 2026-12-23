"""The floating score bug for one game."""
from __future__ import annotations

import time
from datetime import date, datetime, timezone

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from ..details import Details
from ..model import Game, ScoreEvent, Snapshot, State
from . import paint, splash
from .bar import ALERT_SECONDS, CLOSE_SECONDS, score_taken_back, stale_after


def best_area(pos: QPoint, width: int, height: int, areas: list[QRect]) -> QRect:
    """The free area that a window covers most of. The fallback screen comes first."""
    frame = QRect(pos, pos + QPoint(width - 1, height - 1))

    def overlap(area: QRect) -> int:
        shared = area.intersected(frame)
        return shared.width() * shared.height() if not shared.isEmpty() else 0

    return max(areas, key=overlap)          # ties, including none, take the first


def clamp_position(pos: QPoint, width: int, height: int, areas: list[QRect]) -> QPoint:
    """Move a window the least distance needed to sit wholly inside one screen."""
    area = best_area(pos, width, height, areas)
    x = max(area.left(), min(pos.x(), area.left() + area.width() - width))
    y = max(area.top(), min(pos.y(), area.top() + area.height() - height))
    return QPoint(x, y)


class BugWidget(QWidget):
    closed = Signal()
    moved_by_user = Signal(QPoint)
    dragged = Signal(QPoint)            # each step of a drag, for the bugs beside it
    menu_requested = Signal(QPoint)
    drawer_opened = Signal()

    def __init__(self, ctx_source, areas_source, position: QPoint | None = None):
        """``ctx_source()`` gives a paint.Ctx; ``areas_source()`` the screen areas."""
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setWindowTitle("ScoreBug game")
        self._ctx_source = ctx_source
        self._areas_source = areas_source
        self.fit = 1.0                          # below 1 when four must share a row
        self.on_place = None                    # set by a BugGroup, which does the placing
        self.anchor = position                  # where the user wants it
        self.game: Game | None = None
        self.delayed: frozenset = frozenset()
        self.drawer = False
        self.alert: ScoreEvent | None = None
        self.details: Details | None = None     # players and scorers, for the drawer
        self.splash: splash.Splash | None = None
        self._splash_began = 0.0
        self._splash_timer = QTimer(self)
        self._splash_timer.setInterval(splash.FRAME_MS)
        self._splash_timer.timeout.connect(self._splash_tick)
        self._hover = False
        self._press: QPoint | None = None       # global press point
        self._press_local = QPointF()
        self._origin = QPoint()
        self._dragged = False
        self._alert_timer = QTimer(self)
        self._alert_timer.setSingleShot(True)
        self._alert_timer.timeout.connect(self._clear_alert)
        self._state = None
        self._status = None                     # the league's last LeagueStatus
        self._gone = False                      # the feed no longer lists the game
        self._gone_timer = QTimer(self)
        self._gone_timer.setSingleShot(True)
        self._gone_timer.timeout.connect(self.give_up)

    @property
    def key(self) -> str:
        return self.game.key if self.game else ""

    def ctx(self) -> paint.Ctx:
        ctx = self._ctx_source()
        ctx.s *= self.fit
        ctx.dpr = self.devicePixelRatioF()
        ctx.delayed = self.delayed
        return ctx

    def show_game(self, game: Game) -> None:
        if not self.game or game.key != self.game.key:
            self.alert = self.details = None
            self.end_splash()
            self.delayed = frozenset()
            self._status = None
            self._found()
        self.game = game
        self.refresh(force=True)
        self.show()

    def apply_snapshot(self, snapshot: Snapshot, alerts: bool = True) -> None:
        if not self.game:
            return
        key = self.game.key
        # a game that drops out of the feed keeps its last known state for a while
        found = next((g for g in snapshot.games if g.key == key), None)
        self._status = next((s for s in snapshot.leagues if s.league == self.game.league), None)
        if found:
            self.game = found
            self._found()
        elif self._fresh() and not self._gone:
            self._gone = True
            self._gone_timer.start(int(stale_after(self.game.league).total_seconds() * 1000))
        for event in snapshot.events:
            if event.game.key == key and (alerts or not event.side):
                self.alert = event
                self._alert_timer.start(
                    int((ALERT_SECONDS if event.side else CLOSE_SECONDS) * 1000))
        if self.alert and score_taken_back(self.alert, self.game):
            self.alert = None
            self.end_splash()
        self.check_age()

    def _fresh(self) -> bool:
        updated = self._status.updated if self._status else None
        return bool(updated) and datetime.now(timezone.utc) - updated <= stale_after(self.game.league)

    def _found(self) -> None:
        self._gone = False
        self._gone_timer.stop()

    def check_age(self) -> None:
        """Mark old data: a game the feed dropped, or a live one not heard of lately."""
        if not self.game:
            return
        old = self.game.state is State.LIVE and self._status is not None \
            and self._status.updated is not None and not self._fresh()
        self.delayed = frozenset({self.game.league}) if self._gone or old else frozenset()
        self.refresh()

    def give_up(self) -> None:
        """The game has been gone too long to keep showing."""
        self.dismiss()
        self.closed.emit()

    def dismiss(self) -> None:
        """Close and forget the game."""
        self._found()
        self.hide()
        self.game = None
        self._state = None

    def set_details(self, details: Details | None) -> None:
        self.details = details
        self.refresh()

    def play_splash(self, event: ScoreEvent) -> None:
        """The scoring animation inside the bug, for a game that is not one of mine."""
        if self.isVisible() and event.game.key == self.key:
            ctx = self.ctx()
            self.splash = splash.Splash(event, ctx.u(paint.BUG_W), ctx.u(paint.BUG_H), ctx,
                                        splash.BUG_SECONDS)
            self._splash_began = time.monotonic()
            self._splash_timer.start()

    def _splash_tick(self) -> None:
        if time.monotonic() - self._splash_began >= splash.BUG_SECONDS:
            self.end_splash()
        self.update()

    def end_splash(self) -> None:
        self._splash_timer.stop()
        self.splash = None

    def _clear_alert(self) -> None:
        self.alert = None
        self.refresh()

    def refresh(self, force: bool = False) -> None:
        """Repaint and resize, only if something visible changed."""
        if not self.game:
            return
        ctx = self.ctx()
        state = (self.game, self.delayed, self.drawer, self.alert, self.details, ctx.s, ctx.use_24h,
                 ctx.show_odds, ctx.today or date.today())
        if state == self._state and not force:
            return
        self._state = state
        self.place()
        self.update()

    def wanted_size(self) -> tuple[int, int]:
        return paint.bug_size(self.game, self.ctx(), self.drawer, self.details)

    def place(self) -> None:
        if not self.game:
            return
        if self.on_place:
            self.on_place()
            return
        width, height = self.wanted_size()
        areas = self._areas_source()
        if self.anchor is None:                 # first time: upper right, out of the way
            area = areas[0]
            self.anchor = QPoint(area.left() + area.width() - width - 24, area.top() + 24)
        self.setFixedSize(width, height)
        if self._press is not None and self._dragged:
            return                              # never pull it out of the user's hand
        self.move(clamp_position(self.anchor, width, height, areas))

    def set_drawer(self, open_: bool) -> None:
        self.drawer = open_
        self.refresh(force=True)
        if open_:
            self.drawer_opened.emit()

    def paintEvent(self, event) -> None:
        if not self.game:
            return
        p = QPainter(self)
        ctx = self.ctx()
        paint.paint_bug(p, self.game, ctx, self.drawer, self._hover, self.alert, self.details)
        if self.splash:
            outline = QPainterPath()
            outline.addRoundedRect(QRectF(0, 0, self.width(), self.height()), ctx.u(7), ctx.u(7))
            p.setClipPath(outline)
            self.splash.paint(p, time.monotonic() - self._splash_began)
        p.end()

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._hover = False
        self._press = None
        self.end_splash()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.menu_requested.emit(event.globalPosition().toPoint())
        elif event.button() == Qt.MouseButton.LeftButton:
            self._press = event.globalPosition().toPoint()
            self._press_local = event.position()
            self._origin = self.pos()
            self._dragged = False

    def mouseMoveEvent(self, event) -> None:
        if self._press is None:
            rects = paint.bug_hit_rects(self.ctx())
            over = any(r.contains(event.position()) for r in rects.values())
            self.setCursor(Qt.CursorShape.PointingHandCursor if over
                           else Qt.CursorShape.SizeAllCursor)
            return
        delta = event.globalPosition().toPoint() - self._press
        if self._dragged or delta.manhattanLength() > 4:
            self._dragged = True
            step = self._origin + delta - self.pos()
            self.move(self._origin + delta)
            self.dragged.emit(step)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        self._press = None
        if self._dragged:
            if self.on_place:
                self.moved_by_user.emit(self.pos())
                return
            self.anchor = self.pos()
            self.place()                        # pull back if dropped off a screen
            self.anchor = self.pos()
            self.moved_by_user.emit(self.anchor)
            return
        rects = paint.bug_hit_rects(self.ctx())
        if rects["close"].contains(self._press_local):
            self.hide()
            self.closed.emit()
        elif rects["toggle"].contains(self._press_local):
            self.set_drawer(not self.drawer)
