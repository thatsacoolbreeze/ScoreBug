"""Hold a score back until ESPN says who scored and how. No Qt."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from .details import Details, ScoringPlay
from .leagues import LEAGUES
from .model import Game, ScoreEvent

LONGEST = 60.0              # seconds; then it is shown without the details
RETURNED = 240.0            # the same score by the same player is not shown again within this time
FOR_ASSISTS = 20.0          # a goal may be posted before its assists, or have none
EVERY = 5.0                 # seconds between looks


def find_plays(event: ScoreEvent, details: Details) -> list[ScoringPlay]:
    """The scoring plays behind this event, oldest first; none if they are not all posted.

    There are several when a team scored twice between two updates.
    """
    after = getattr(event.game, f"{event.side}_score")
    before = after - event.points
    # ESPN may count the extra point in with its touchdown
    most = after + (2 if LEAGUES[event.game.league].sport == "football" else 0)
    found = []
    for play in details.scoring:
        away, dash, home = play.score.partition("-")
        if play.side == event.side and dash:
            total = int(away if event.side == "away" else home)
            if before < total <= most:
                found.insert(0, play)
    if LEAGUES[event.game.league].sport == "hockey":
        return found if len(found) == event.points else []
    return found[-1:]


def story(plays: list[ScoringPlay], sport: str) -> str:
    """The line under GOAL or TOUCHDOWN."""
    if not plays:
        return ""
    if len(plays) > 1:
        return "   •   ".join(p.text.partition(" (")[0] for p in plays)
    play = plays[0]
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
    _shown: dict[tuple, float] = field(default_factory=dict)

    def hold(self, event: ScoreEvent) -> None:
        self.held.append(_Held(event, self.clock()))

    def games(self) -> list[Game]:
        return list({h.event.game.key: h.event.game for h in self.held}.values())

    def unnamed(self, key: str) -> bool:
        """Is a score of this game still without any scorer?"""
        return any(h.event.game.key == key and h.found is None for h in self.held)

    def learn(self, key: str, details: Details) -> None:
        for held in [h for h in self.held if h.event.game.key == key]:
            plays = find_plays(held.event, details)
            if not plays:
                continue
            sport = LEAGUES[held.event.game.league].sport
            held.line = story(plays, sport)
            if sport == "hockey" and any("(" not in p.text for p in plays):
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
        event, now = held.event, self.clock()
        # a feed can take a goal back and return it a minute later: the same score by the same player
        same = (event.game.key, event.side, event.game.away_score, event.game.home_score,
                held.line.partition("   ")[0])
        last, self._shown[same] = self._shown.get(same), now
        if last is None or now - last >= RETURNED:
            self.show(event, held.line)
