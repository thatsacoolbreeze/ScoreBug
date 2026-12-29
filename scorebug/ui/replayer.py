"""Plays one finished game in its own score bug. The bar keeps showing live scores."""
from __future__ import annotations

from datetime import datetime, timezone

from PySide6.QtCore import QObject, QTimer, Signal

from .. import replay
from ..closegames import CLOSE, OVERTIME
from ..model import LeagueStatus, Snapshot
from ..scorers import find_play, story
from ..leagues import LEAGUES
from .bugs import BugGroup

SHORTEST_MS = 30                # between two updates
AFTER_SCORE_MS = 2500           # a moment to see the flash, without the animation
AFTER_CLOSE_MS = 2500


class Replayer(QObject):
    ended = Signal()

    def __init__(self, bugs: BugGroup, animate, animating, parent=None):
        """``animate(event, line)`` shows a score across the screen and returns False if that
        is switched off; ``animating()`` tells whether one is still on screen."""
        super().__init__(parent)
        self._bugs, self._animate, self._animating = bugs, animate, animating
        self.speed = 30
        self.key = ""                   # the game being played, "" when idle
        self._steps = None
        self._next: replay.Step | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._show)
        bugs.changed.connect(self._bug_closed)

    def play(self, recording: replay.Replay) -> None:
        self.stop()
        self._steps = replay.steps(recording)
        self._next = next(self._steps)
        old = self._bugs.find(self._next.game.key)
        if old:
            self._bugs.close(old)
        self.key = self._next.game.key
        self._bugs.open(self._next.game)
        self._show()

    def stop(self) -> None:
        """The score bug stays, as it last was."""
        self._timer.stop()
        was, self.key, self._steps, self._next = self.key, "", None, None
        if was:
            self.ended.emit()

    def _bug_closed(self) -> None:
        if self.key and self._bugs.find(self.key) is None:
            self.stop()

    def _show(self) -> None:
        if self._animating():           # the game waits for its animation
            self._timer.start(100)
            return
        step, bug = self._next, self._bugs.find(self.key)
        if step is None or bug is None:
            self.stop()
            return
        now = datetime.now(timezone.utc)
        bug.apply_snapshot(Snapshot((step.game,), (LeagueStatus(step.game.league, now),),
                                    step.events))
        bug.set_details(step.details)
        rest = 0
        for event in step.events:
            if event.label in (CLOSE, OVERTIME):
                rest = max(rest, AFTER_CLOSE_MS)
                continue
            rest = max(rest, AFTER_SCORE_MS if event.label else 0)
            if event.label:
                found = find_play(event, step.details) if step.details else None
                self._animate(event, story(found, LEAGUES[step.game.league].sport) if found else "")
        self._next = next(self._steps, None)
        if self._next is None:
            self.stop()
            return
        self._timer.start(max(rest, SHORTEST_MS, round(self._next.wait / self.speed * 1000)))
