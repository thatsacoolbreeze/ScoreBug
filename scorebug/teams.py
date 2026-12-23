"""The "My teams" card: each favourite's last result and next game. No Qt.

ESPN is asked only while the card is open, two to four small requests for each team.
"""
from __future__ import annotations

import logging
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Iterable

from . import espn
from .leagues import BASE, LEAGUES, League
from .model import Game, State, Team

log = logging.getLogger(__name__)
FAR_AWAY = timedelta(days=30)       # then a pre-season game may come first


@dataclass(frozen=True)
class TeamCard:
    key: str                        # "NHL:TB"
    team: Team | None = None
    record: str = ""
    live: Game | None = None
    last: Game | None = None
    next: Game | None = None
    problem: str = ""               # shown when nothing is known about the team


def side_of(game: Game, abbr: str) -> str:
    return "away" if game.away.abbr.upper() == abbr else "home"


def _get(url: str, **query: str) -> dict:
    request = urllib.request.Request(
        f"{url}?{urllib.parse.urlencode({'region': 'us', 'lang': 'en', **query})}",
        headers={"User-Agent": espn.USER_AGENT, "Accept": "application/json",
                 "Accept-Encoding": "gzip"})
    return espn.read_json(request, 10)[0]


def _last(games: Iterable[Game]) -> Game | None:
    return max((g for g in games if g.state is State.FINAL and g.start),
               key=lambda g: g.start, default=None)


def _next(games: Iterable[Game], now: datetime) -> Game | None:
    return min((g for g in games if g.state is State.PRE and g.start
                and g.start > now - timedelta(hours=6)), key=lambda g: g.start, default=None)


def fetch_card(key: str, team_id: str = "", now: datetime | None = None, get=_get) -> TeamCard:
    """Ask ESPN about one team. Raises OSError or ValueError when it cannot answer."""
    now = now or datetime.now(timezone.utc)
    league_key, _, abbr = key.partition(":")
    league = LEAGUES[league_key]
    root = f"{BASE}/{league.path}/teams/{urllib.parse.quote(team_id or abbr, safe='')}"
    data = get(f"{root}/schedule")
    raw = data.get("team")
    if not isinstance(raw, dict) or str(raw.get("abbreviation", "")).upper() != abbr:
        raise ValueError(f"no schedule for {key}")
    more = get(root).get("team")            # both colours, and games before the season
    more = more if isinstance(more, dict) else {}
    team = espn.team_from({**raw, **more}, league)
    games = espn.parse_scoreboard(data, league)
    last, coming = _last(games), _next(games, now)

    # The schedule covers one part of one season: look back for the last result.
    season = data.get("requestedSeason") or data.get("season") or {}
    year, part = espn._int(season.get("year"), 2000, 2100), espn._int(season.get("type"), 0, 9)
    earlier = [] if not year else [(year, 2)] if part == 3 else [(year - 1, 3), (year - 1, 2)]
    for year, part in earlier:
        if last:
            break
        last = _last(espn.parse_scoreboard(
            get(f"{root}/schedule", season=str(year), seasontype=str(part)), league))
    if coming is None or coming.start - now > FAR_AWAY:
        nearer = _next(espn.parse_scoreboard({"events": more.get("nextEvent")}, league), now)
        if nearer and (coming is None or nearer.start < coming.start):
            coming = nearer
    return TeamCard(key, team, espn._text(raw.get("recordSummary"), 20), last=last, next=coming)


def with_scores(card: TeamCard, games: Iterable[Game], now: datetime | None = None) -> TeamCard:
    """The card brought up to date from the scores that are already on the bar."""
    league, _, abbr = card.key.partition(":")
    now = now or datetime.now(timezone.utc)
    mine = [g for g in games if g.league == league
            and abbr in (g.away.abbr.upper(), g.home.abbr.upper())]
    live = next((g for g in mine if g.state is State.LIVE), None)
    last = _last([g for g in (card.last, *mine) if g])
    # the bar's own copy of a game is the newer one
    last = next((g for g in mine if last and g.id == last.id), last)
    done = {g.id for g in mine if g.state is not State.PRE}
    waiting = [g for g in (*mine, card.next) if g and g.id not in done]
    team, record = card.team, card.record
    if mine:
        seen = getattr(mine[0], side_of(mine[0], abbr))
        team, record = team or seen, record or seen.record
    return replace(card, team=team, record=record, live=live, last=last,
                   next=_next(waiting, now))


def order_cards(cards: Iterable[TeamCard]) -> list[TeamCard]:
    """Playing now, then by the next start; a team with nothing to come goes last."""
    far = datetime.max.replace(tzinfo=timezone.utc)
    return sorted(cards, key=lambda c: (c.live is None, c.next.start if c.next else far))
