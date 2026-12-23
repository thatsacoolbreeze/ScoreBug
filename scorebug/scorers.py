"""Hold a score back until ESPN says who scored and how. No Qt."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from .details import Details, ScoringPlay
from .leagues import LEAGUES
from .model import Game, ScoreEvent

LONGEST = 60.0              # seconds; then it is shown without the details
FOR_ASSISTS = 20.0          # a goal may be posted before its assists, or have none
EVERY = 5.0                 # seconds between looks


def find_play(event: ScoreEvent, details: Details) -> ScoringPlay | None:
    """The scoring play behind this event, or None if it is not posted yet."""
    after = getattr(event.game, f"{event.side}_score")
    before = after - event.points
    # ESPN may count the extra point in with its touchdown
    most = after + (2 if LEAGUES[event.game.league].sport == "football" else 0)
    for play in details.scoring:
        away, dash, home = play.score.partition("-")
        if play.side == event.side and dash:
            total = int(away if event.side == "away" else home)
            if before < total <= most:
                return play
    return None


def story(play: ScoringPlay, sport: str) -> str:
    """The line under GOAL or TOUCHDOWN."""
    if sport == "hockey":
        name, _, helpers = play.text.partition(" (")
        return f"{name}   •   ASSISTS  {helpers.rstrip(')')}" if helpers else name
    return play.text


@dataclass
class _Held:
    event: ScoreEvent
    since: float
    found: float | None = None      # when a goal without assists was first seen
    line: str = ""


@dataclass
class ScorerWatch:
    """Scores waiting for their details. ``show(event, line)`` ends each wait, once."""
    show: Callable[[ScoreEvent, str], None]
    clock: Callable[[], float] = time.monotonic
    held: list[_Held] = field(default_factory=list)

    def hold(self, event: ScoreEvent) -> None:
        self.held.append(_Held(event, self.clock()))

    def games(self) -> list[Game]:
        return list({h.event.game.key: h.event.game for h in self.held}.values())

    def learn(self, key: str, details: Details) -> None:
        for held in [h for h in self.held if h.event.game.key == key]:
            play = find_play(held.event, details)
            if play is None:
                continue
            sport = LEAGUES[held.event.game.league].sport
            held.line = story(play, sport)
            if sport == "hockey" and "(" not in play.text:
                held.found = self.clock() if held.found is None else held.found
            else:
                self._release(held)

    def tick(self) -> None:
        """Let go of whatever has waited long enough."""
        now = self.clock()
        for held in list(self.held):
            if now - held.since >= LONGEST or held.found is not None \
                    and now - held.found >= FOR_ASSISTS:
                self._release(held)

    def drop(self, gone: Callable[[ScoreEvent], bool]) -> None:
        """Forget scores that no longer count, without showing them."""
        self.held = [h for h in self.held if not gone(h.event)]

    def _release(self, held: _Held) -> None:
        self.held.remove(held)
        self.show(held.event, held.line)
