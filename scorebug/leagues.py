"""The leagues ScoreBug follows. Adding one is a single new entry here."""
from __future__ import annotations

from dataclasses import dataclass, field

BASE = "https://site.api.espn.com/apis/site/v2/sports"


@dataclass(frozen=True)
class League:
    key: str
    label: str          # short text on the bar
    path: str           # ESPN's path, or the tournament's number at API-Sports
    sport: str          # "football", "hockey", "basketball", "baseball"
    periods: int        # regulation periods
    params: dict[str, str] = field(default_factory=dict)
    # How far "today" reaches. ESPN's current slate can hold a month of bowl
    # games, or next season's first day when a league is out of season.
    hours_ahead: int = 30
    hours_back: int = 36
    source: str = "espn"        # or "apisports", which needs the user's own key
    stale_after: int = 3 * 60   # seconds until live scores count as old

    @property
    def url(self) -> str:
        return f"{BASE}/{self.path}/scoreboard"


LEAGUES: dict[str, League] = {
    lg.key: lg
    for lg in (
        League("NFL", "NFL", "football/nfl", "football", 4,
               hours_ahead=7 * 24, hours_back=60),
        League("NHL", "NHL", "hockey/nhl", "hockey", 3),
        League("NBA", "NBA", "basketball/nba", "basketball", 4),
        League("MLB", "MLB", "baseball/mlb", "baseball", 9),
        # groups=80 is FBS and groups=50 is Division I. Without them ESPN may
        # return only a featured selection of college games.
        League("NCAAF", "CFB", "football/college-football", "football", 4,
               {"groups": "80", "limit": "300"}),
        League("NCAAM", "CBB", "basketball/mens-college-basketball", "basketball", 2,
               {"groups": "50", "limit": "300"}),
        # Few requests a day are allowed, so its scores are older by nature.
        League("WJC", "WJC", "153", "hockey", 3, source="apisports", stale_after=12 * 60),
    )
}

DEFAULT_LEAGUES = ("NFL", "NHL", "NBA", "MLB")
