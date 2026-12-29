"""Who scored, and each team's best players, for the drawer of the score bug. No Qt.

ESPN's game summary is a large answer (about 50 KB compressed), so it is only asked
for while the drawer is open, or while a goal waits for its scorer. API-Sports allows
few requests, so its goals are asked for once a score has changed.
"""
from __future__ import annotations

import re
import urllib.parse
import urllib.request
from dataclasses import dataclass

from . import apisports, espn
from .espn import _dict, _int, _list, _text
from .leagues import BASE, LEAGUES, League
from .model import Game

SHOWN = 6                   # scoring plays kept, the latest ones
_LABELS = {"passingYards": "PASS", "rushingYards": "RUSH", "receivingYards": "REC",
           "points": "PTS", "rebounds": "REB", "assists": "AST"}
_KICK = re.compile(r"\s*\([^()]*\bkick\b[^()]*\)\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class Leader:
    label: str              # "PASS"
    name: str               # "J. Love"
    value: str              # "21/31, 215 YDS, 2 TD"


@dataclass(frozen=True)
class ScoringPlay:
    side: str               # "away" or "home"
    when: str               # "Q2 11:27"
    text: str
    score: str              # "7-14", away first


@dataclass(frozen=True)
class Details:
    away: tuple[Leader, ...] = ()
    home: tuple[Leader, ...] = ()
    scoring: tuple[ScoringPlay, ...] = ()       # newest first
    more: int = 0                               # earlier ones left out

    def __bool__(self) -> bool:
        return bool(self.away or self.home or self.scoring)


def available(game: Game) -> bool:
    league = LEAGUES.get(game.league)
    return league is not None and not game.replay


def scarce(game: Game) -> bool:
    """Each question about this game uses up part of a small daily allowance."""
    return LEAGUES[game.league].source == "apisports"


def fetch_details(game: Game) -> Details:
    league = LEAGUES[game.league]
    if scarce(game):
        return goal_details(apisports.fetch_goals(game.id), game)
    query = urllib.parse.urlencode({"region": "us", "lang": "en", "event": game.id})
    request = urllib.request.Request(
        f"{BASE}/{league.path}/summary?{query}",
        headers={"User-Agent": espn.USER_AGENT, "Accept": "application/json",
                 "Accept-Encoding": "gzip"})
    return parse_details(espn.read_json(request, 10)[0], game)


def goal_details(goals: list[dict], game: Game) -> Details:
    """API-Sports lists the goals in order but without the score, so they are counted."""
    sides = {game.away.id: "away", game.home.id: "home"}
    count, plays = {"away": 0, "home": 0}, []
    for goal in goals:
        side = sides.get(_text(_dict(goal.get("team")).get("id")))
        period = _text(goal.get("period"), 4).upper()
        if not side or period in ("PT", "SO"):      # attempts in a shootout are not goals
            continue
        count[side] += 1
        people = [[n for n in (_text(p, 40) for p in _list(goal.get(k))) if n]
                  for k in ("players", "assists")]
        if not people[0]:
            continue                                # counted, but the scorer is not known yet
        text = people[0][0] + (f" ({', '.join(people[1])})" if people[1] else "")
        minute = _int(goal.get("minute"), 0, 200)
        when = period if minute is None else f"{period} {minute}'"
        plays.append(ScoringPlay(side, when, text, f"{count['away']}-{count['home']}"))
    return Details(scoring=tuple(plays[::-1][:SHOWN]), more=max(0, len(plays) - SHOWN))


def parse_details(data: dict, game: Game, shown: int = SHOWN) -> Details:
    league = LEAGUES[game.league]
    sides = {game.away.id: "away", game.home.id: "home"}
    leaders: dict[str, tuple[Leader, ...]] = {"away": (), "home": ()}
    find = {"hockey": _hockey, "baseball": _baseball}.get(league.sport)
    blocks = _dict(data.get("boxscore")).get("players") if find else data.get("leaders")
    for block in map(_dict, _list(blocks)):
        side = sides.get(_text(_dict(block.get("team")).get("id")))
        if side:
            leaders[side] = (find or _leaders)(block)
    plays = [] if league.sport == "basketball" else _scoring(data, league, sides)
    return Details(leaders["away"], leaders["home"], tuple(plays[::-1][:shown]),
                   max(0, len(plays) - shown))


def _name(athlete) -> str:
    athlete = _dict(athlete)
    return _text(athlete.get("shortName") or athlete.get("displayName"), 40)


def _leaders(block: dict) -> tuple[Leader, ...]:
    out = []
    for group in map(_dict, _list(block.get("leaders"))):
        label, people = _LABELS.get(_text(group.get("name"))), _list(group.get("leaders"))
        if label and people:
            best = _dict(people[0])
            name, value = _name(best.get("athlete")), _text(best.get("displayValue"), 60)
            if name and value:
                out.append(Leader(label, name, value))
    return tuple(out[:3])


def _rows(block: dict, wanted: tuple[str, ...]):
    """(name, {"SOG": "4", …}) for each player in those tables of the box score."""
    for table in map(_dict, _list(block.get("statistics"))):
        if _text(table.get("name") or table.get("type")) not in wanted:
            continue
        names = [_text(n) for n in _list(table.get("names") or table.get("labels"))]
        for row in map(_dict, _list(table.get("athletes"))):
            stats = [_text(v, 12) for v in _list(row.get("stats"))]
            if stats and (name := _name(row.get("athlete"))):
                yield name, dict(zip(names, stats))


def _n(stats: dict, key: str) -> int:
    return _int(stats.get(key)) or 0


def _hockey(block: dict) -> tuple[Leader, ...]:
    out = []
    skaters = [(_n(s, "G"), _n(s, "A"), name)
               for name, s in _rows(block, ("forwards", "defenses", "skaters"))]
    for goals, assists, name in sorted(skaters, key=lambda r: (-r[0] - r[1], -r[0], r[2]))[:2]:
        if goals + assists:
            out.append(Leader("PTS", name, f"{goals} G, {assists} A"))
    goalies = [(_n(s, "SV"), _n(s, "SA"), name) for name, s in _rows(block, ("goalies",))]
    if goalies and max(goalies)[1]:
        saves, shots, name = max(goalies)
        out.append(Leader("SV", name, f"{saves} of {shots}"))
    return tuple(out)


def _baseball(block: dict) -> tuple[Leader, ...]:
    out = []
    bats = [(_n(s, "HR"), _n(s, "RBI"), _n(s, "H"), name, s)
            for name, s in _rows(block, ("batting",))]
    for homers, driven, hits, name, stats in sorted(bats, key=lambda r: r[:3], reverse=True)[:2]:
        if homers or driven or hits:
            value = [stats.get("H-AB", "")]
            for number, word in ((homers, "HR"), (driven, "RBI")):
                if number:
                    value.append(word if number == 1 else f"{number} {word}")
            out.append(Leader("BAT", name, ", ".join(v for v in value if v)))
    arms = [(_n(s, "K"), name, s) for name, s in _rows(block, ("pitching",))]
    if arms:
        strikeouts, name, stats = max(arms, key=lambda r: (r[0], float_ip(r[2].get("IP", ""))))
        out.append(Leader("PITCH", name, f"{stats.get('IP', '0')} IP, {strikeouts} K, "
                                         f"{_n(stats, 'ER')} ER"))
    return tuple(out)


def float_ip(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        return 0.0


def _scoring(data: dict, league: League, sides: dict[str, str]) -> list[ScoringPlay]:
    plays = data.get("scoringPlays")
    if not isinstance(plays, list):
        plays = [p for p in map(_dict, _list(data.get("plays"))) if p.get("scoringPlay") is True]
    out = []
    for play in map(_dict, plays):
        side = sides.get(_text(_dict(play.get("team")).get("id")))
        period = _dict(play.get("period"))
        number = _int(period.get("number"), 1, 40)
        if not side or not number:
            continue
        if league.sport == "hockey" and _text(period.get("displayValue")).upper() == "SO":
            continue                    # attempts in a shootout are not goals of the game
        if league.sport == "baseball":
            when = f"{_text(period.get('type'), 3).upper()} {number}"
        else:
            clock = _text(_dict(play.get("clock")).get("displayValue"), 8)
            when = f"{espn._period_name(league, number)} {clock}"
        text = _play_text(play, league)
        away, home = _int(play.get("awayScore")), _int(play.get("homeScore"))
        score = "" if away is None or home is None else f"{away}-{home}"
        if text:
            out.append(ScoringPlay(side, when.strip(), text, score))
    return out


def _play_text(play: dict, league: League) -> str:
    if league.sport == "hockey":
        people = [(_name(p.get("athlete")), _text(p.get("type")))
                  for p in map(_dict, _list(play.get("participants")))]
        scorer = next((n for n, kind in people if kind == "scorer" and n), "")
        if scorer:
            helpers = [n for n, kind in people if kind.startswith("assist") and n]
            return f"{scorer} ({', '.join(helpers)})" if helpers else scorer
    return _KICK.sub("", _text(play.get("text"), 160))
