"""Up to four score bugs, kept side by side in a row or in a block of two by two."""
from __future__ import annotations

from typing import Iterable

from PySide6.QtCore import QObject, QPoint, Signal

from ..model import Game, ScoreEvent, Snapshot, State
from . import paint
from .bug import BugWidget, best_area, clamp_position

MOST = 4
GAP = 8


class BugGroup(QObject):
    """The open bugs move as one. ``anchor`` is where the user wants their top left corner."""
    changed = Signal()                      # a bug was opened or closed
    moved_by_user = Signal(QPoint)
    menu_requested = Signal(QPoint, str)    # where, and the game's key
    drawer_opened = Signal()

    def __init__(self, ctx_source, areas_source, position: QPoint | None = None,
                 layout: str = "row"):
        super().__init__()
        self._ctx_source, self._areas_source = ctx_source, areas_source
        self.anchor, self.layout = position, layout
        self._pool: list[BugWidget] = []
        self.order: list[BugWidget] = []        # the open ones, oldest first
        self._offsets: dict[BugWidget, QPoint] = {}
        self._dragged: BugWidget | None = None
        self._spare()

    def __iter__(self):
        return iter(list(self.order))

    def __len__(self) -> int:
        return len(self.order)

    @property
    def latest(self) -> BugWidget:
        """The one opened last, or a closed one when none is open."""
        return self.order[-1] if self.order else self._pool[0]

    def find(self, key: str) -> BugWidget | None:
        return next((b for b in self.order if b.key == key), None)

    def keys(self) -> frozenset:
        return frozenset(b.key for b in self.order)

    def _spare(self) -> BugWidget:
        for bug in self._pool:
            if bug not in self.order:
                return bug
        bug = BugWidget(self._ctx_source, self._areas_source)
        bug.on_place = self.place
        bug.closed.connect(lambda: self._closed(bug))
        bug.dragged.connect(lambda step: self._drag(bug, step))
        bug.moved_by_user.connect(lambda _: self._dropped(bug))
        bug.menu_requested.connect(lambda at: self.menu_requested.emit(at, bug.key))
        bug.drawer_opened.connect(self.drawer_opened)
        self._pool.append(bug)
        return bug

    # -------------------------------------------------------------- open and close
    def open(self, game: Game) -> BugWidget:
        """Show a game. With four open, the oldest gives way, a finished one first."""
        bug = self.find(game.key)
        if bug is None:
            if len(self.order) >= MOST:
                self.close(min(self.order, key=lambda b: b.game.state is State.LIVE))
            bug = self._spare()
            self.order.append(bug)
        bug.show_game(game)
        self.changed.emit()
        return bug

    def close(self, bug: BugWidget) -> None:
        bug.dismiss()
        self._closed(bug)

    def close_all(self) -> None:
        for bug in self:
            self.close(bug)

    def _closed(self, bug: BugWidget) -> None:
        if bug in self.order:
            self.order.remove(bug)
            self._offsets.pop(bug, None)
            self._dragged = None if self._dragged is bug else self._dragged
            self.place()
            self.changed.emit()

    def room_for_live(self) -> bool:
        return len(self.order) < MOST or any(b.game.state is not State.LIVE for b in self.order)

    # -------------------------------------------------------------- place
    def _columns(self) -> int:
        return min(len(self.order), 2) if self.layout == "block" else len(self.order)

    def place(self) -> None:
        """Line the bugs up from the anchor, a little smaller if a row would not fit."""
        if not self.order:
            return
        ctx, areas, columns = self._ctx_source(), self._areas_source(), self._columns()
        full = round(ctx.u(paint.BUG_W))
        wide = columns * full + (columns - 1) * GAP
        if self.anchor is None:             # first time: upper right, out of the way
            first = areas[0]
            self.anchor = QPoint(first.left() + first.width() - full - 24, first.top() + 24)
        area = best_area(self.anchor, min(wide, full), round(ctx.u(paint.BUG_H)), areas)
        each = (area.width() - (columns - 1) * GAP) // columns      # whole pixels, so it fits
        fit = min(1.0, each / ctx.u(paint.BUG_W))
        x = y = tall = width = 0
        for i, bug in enumerate(self.order):
            if i and i % columns == 0:
                x, y, tall = 0, y + tall + GAP, 0
            bug.fit = fit
            size = bug.wanted_size()
            bug.setFixedSize(*size)
            bug.update()
            self._offsets[bug] = QPoint(x, y)
            x += size[0] + GAP
            tall, width = max(tall, size[1]), max(width, x - GAP)
        if self._dragged is not None:
            return                          # never pull them out of the user's hand
        origin = clamp_position(self.anchor, width, y + tall, [area])
        for bug in self.order:
            bug.move(origin + self._offsets[bug])

    def _drag(self, bug: BugWidget, step: QPoint) -> None:
        self._dragged = bug
        for other in self.order:
            if other is not bug:
                other.move(other.pos() + step)

    def _dropped(self, bug: BugWidget) -> None:
        self._dragged = None
        self.anchor = bug.pos() - self._offsets.get(bug, QPoint())
        # the screen is the one the bug in hand was dropped on
        ctx = bug.ctx()
        area = best_area(bug.pos(), bug.width(), round(ctx.u(paint.BUG_H)), self._areas_source())
        self.anchor = clamp_position(self.anchor, bug.width(), bug.height(), [area])
        self.place()
        self.anchor = self.order[0].pos()
        self.moved_by_user.emit(self.anchor)

    def set_layout(self, layout: str) -> None:
        self.layout = layout
        self.place()

    # -------------------------------------------------------------- for all of them
    def apply_snapshot(self, snapshot: Snapshot, alerts: bool = True) -> None:
        for bug in self:
            if not bug.game.replay:         # a replay is fed by the Replayer
                bug.apply_snapshot(snapshot, alerts)

    def play_splash(self, event: ScoreEvent) -> None:
        if bug := self.find(event.game.key):
            bug.play_splash(event)

    def refresh(self, force: bool = False) -> None:
        for bug in self:
            bug.refresh(force)

    def update(self) -> None:
        for bug in self:
            bug.update()

    def check_age(self) -> None:
        for bug in self:
            bug.check_age()

    def set_visible(self, visible: bool) -> None:
        for bug in self:
            bug.setVisible(visible)

    def drop_leagues(self, kept: Iterable[str]) -> None:
        for bug in self:
            if bug.game.league not in kept:
                self.close(bug)
