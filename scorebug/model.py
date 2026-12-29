"""The shared vocabulary of ScoreBug: what a game looks like after ESPN's JSON is cleaned.

Everything on the data side produces these objects and everything on the display
side consumes them. They are frozen, so a game handed to the screen can never be
changed by a background thread while it is being drawn.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class State(str, Enum):
    PRE = "pre"            # not started
    LIVE = "live"          # clock running, or between periods
    FINAL = "final"
    OFF = "off"            # postponed, cancelled, suspended


@dataclass(frozen=True)
class Team:
    id: str
    abbr: str              # "BUF"
    name: str              # "Bills"
    full_name: str = ""    # "Buffalo Bills"
    color: str = "#4A5560"      # always "#RRGGBB"
    alt_color: str = "#C8D0D6"  # always "#RRGGBB"
    logo_url: str = ""     # version drawn for dark backgrounds when ESPN has one
    record: str = ""       # "8-6"
    rank: int | None = None     # college top 25 only


@dataclass(frozen=True)
class Situation:
    """Live detail. Every field is optional because ESPN omits them freely."""
    # football
    down_distance: str = ""         # "3rd & 7"
    ball_on: str = ""               # "BUF 32"
    possession: str = ""            # "away", "home" or ""
    red_zone: bool = False
    away_timeouts: int | None = None
    home_timeouts: int | None = None
    # baseball
    balls: int | None = None
    strikes: int | None = None
    outs: int | None = None
    bases: tuple[bool, bool, bool] = (False, False, False)   # first, second, third
    # hockey
    power_play: str = ""            # "away", "home" or ""
    # any sport
    last_play: str = ""


@dataclass(frozen=True)
class Game:
    id: str
    league: str                     # key in leagues.LEAGUES, for example "NFL"
    state: State
    start: datetime | None          # timezone-aware, UTC
    away: Team
    home: Team
    away_score: int | None = None   # None before the game starts
    home_score: int | None = None
    status: str = ""                # ready to show: "Q3 4:12", "FINAL/OT", "7:30 PM", "BOT 7"
    period: int = 0
    clock: str = ""
    away_line: tuple[str, ...] = () # score by period
    home_line: tuple[str, ...] = ()
    broadcast: str = ""             # "ABC"
    note: str = ""                  # "NFC Wild Card", "Game 3"
    headline: str = ""              # one-line recap for finals
    odds: str = ""                  # "HOU -7  O/U 36.5", shown only if switched on
    situation: Situation = field(default_factory=Situation)
    replay: bool = False            # a finished game being played back, never live

    @property
    def key(self) -> str:
        return f"{self.league}:{self.id}"

    @property
    def winner(self) -> str:
        """'away', 'home' or '' when not final or tied."""
        if self.state is not State.FINAL or self.away_score is None or self.home_score is None:
            return ""
        if self.away_score == self.home_score:
            return ""
        return "away" if self.away_score > self.home_score else "home"


@dataclass(frozen=True)
class LeagueStatus:
    """Health of one league's feed, so the display can be honest about old data."""
    league: str
    updated: datetime | None = None  # last successful fetch, UTC
    failing: bool = False            # the most recent attempt failed
    from_cache: bool = False         # loaded from disk, not yet confirmed online


@dataclass(frozen=True)
class ScoreEvent:
    """A score that went up between two updates of the same live game, or a close finish."""
    game: Game
    side: str                       # "away" or "home"; "" for a close game
    points: int
    label: str                      # "TOUCHDOWN", "GOAL", "HOME RUN", "" when unsure


@dataclass(frozen=True)
class Snapshot:
    games: tuple[Game, ...] = ()
    leagues: tuple[LeagueStatus, ...] = ()
    events: tuple[ScoreEvent, ...] = ()
