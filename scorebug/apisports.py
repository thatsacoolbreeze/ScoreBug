"""API-Sports hockey -> Game objects, for tournaments ESPN does not carry.

It needs the user's own free key and allows 100 requests a day, counted from
midnight UTC. One request returns every game of one day, so the requests left are
spread over the hours in which games are played, most of them on the user's own.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Sequence

from .espn import USER_AGENT, _dict, _int, _list, _start, _text, allowed_logo_url, read_json
from .leagues import League
from .model import Game, State, Team
from .settings import data_dir
from .slate import is_favourite

log = logging.getLogger(__name__)

URL = "https://v1.hockey.api-sports.io/games"
FOR_GOALS = 8               # who scored is only asked for while more requests than this are left
KEY_FILE = "api-sports.key"
ZONE = "America/Toronto"
EASTERN = timezone(timedelta(hours=-5))     # the tournaments here are played in winter
DAY_TURNS = timedelta(hours=4)              # late games still belong to the day before
GAME_LENGTH = timedelta(hours=2, minutes=45)
# seconds between requests
FASTEST, OTHERS, SLOWEST, INTERMISSION = 20, 120, 11 * 60, 4 * 60     # slowest is under stale_after
# requests kept back: always, for the next afternoon, and for my game later on
FIRST_RETRY = 60            # after a failure; each one after it waits twice as long
SPARE, TOMORROW, TOMORROW_QUIET, MY_GAME = 3, 20, 40, 75
LATER = 12                  # for other games that go on after mine
USEFUL = 40                 # the source renews its scores every minute or more, so faster is wasted
PERIOD_TAKES = 42 * 60      # a period with its stoppages, seen live in December 2026
BREAK_REQUESTS = 5          # for each break still to come
UNKNOWN_LEFT = 90

focus: frozenset = frozenset()      # favourite teams and followed games, set by the app

# name without its age group -> abbreviation, two colours
NATIONS = {
    "Canada": ("CAN", "#D80621", "#FFFFFF"),
    "USA": ("USA", "#0A3161", "#B31942"),
    "Sweden": ("SWE", "#006AA7", "#FECC02"),
    "Finland": ("FIN", "#003580", "#FFFFFF"),
    "Czech Republic": ("CZE", "#11457E", "#D7141A"),
    "Czechia": ("CZE", "#11457E", "#D7141A"),
    "Slovakia": ("SVK", "#0B4EA2", "#EE1C25"),
    "Switzerland": ("SUI", "#DA291C", "#FFFFFF"),
    "Germany": ("GER", "#000000", "#FFCC00"),
    "Latvia": ("LAT", "#9D2235", "#FFFFFF"),
    "Norway": ("NOR", "#BA0C2F", "#00205B"),
    "Denmark": ("DEN", "#C8102E", "#FFFFFF"),
    "Kazakhstan": ("KAZ", "#00AFCA", "#FEC50C"),
    "Austria": ("AUT", "#C8102E", "#FFFFFF"),
    "Slovenia": ("SLO", "#005DA4", "#ED1C24"),
}


# -- the key ------------------------------------------------------------------

class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]


def read_key(path: Path | None = None) -> str:
    """The user's key, which Windows encrypted for this account. "" if there is none."""
    if sys.platform != "win32":
        return ""
    try:
        raw = bytes.fromhex((path or data_dir() / KEY_FILE).read_text("utf-8-sig").strip())
        buffer = ctypes.create_string_buffer(raw, len(raw))
        sealed, opened = _Blob(len(raw), buffer), _Blob()
        if not raw or not ctypes.windll.crypt32.CryptUnprotectData(
                ctypes.byref(sealed), None, None, None, None, 0, ctypes.byref(opened)):
            return ""
        try:
            key = ctypes.string_at(opened.data, opened.size).decode("utf-16-le").strip()
        finally:
            free = ctypes.windll.kernel32.LocalFree
            free.argtypes = [ctypes.c_void_p]
            free(opened.data)
    except (OSError, ValueError):
        return ""
    return key if key.isascii() and key.isalnum() else ""


# -- network ------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would take the key along to another address."""

    def redirect_request(self, *args):
        return None


_open = urllib.request.build_opener(_NoRedirect).open
_left: int | None = None        # requests left today, as the last answer said
_free: date | None = None       # a day whose next afternoon has no games to save requests for
_looked: date | None = None     # the day that was last asked about


def match_day(now: datetime) -> date:
    return (now.astimezone(EASTERN) - DAY_TURNS).date()


def fetch(league: League, day: date | None, timeout: float = 10) -> dict:
    """One day's games of one tournament. Raises OSError or ValueError."""
    day = day or match_day(datetime.now(timezone.utc))
    games = _ask(f"{URL}?date={day.isoformat()}&timezone={ZONE}", timeout)
    events = _of(league, games)
    if day == match_day(datetime.now(timezone.utc)):
        _look_ahead(league, day, events, timeout)
    return {"events": events}


def _of(league: League, games: list) -> list[dict]:
    return [g for g in map(_dict, games) if _text(_dict(g.get("league")).get("id")) == league.path]


def _look_ahead(league: League, day: date, events: list[dict], timeout: float) -> None:
    """Ask once, when a game of mine is on, if the next afternoon needs any requests."""
    global _free, _looked
    if _looked == day or _left is None or _left <= TOMORROW or not any(
            g.state is State.LIVE and is_favourite(g, focus) for g in parse({"events": events}, league)):
        return
    _looked = day
    after = day + timedelta(days=1)
    try:
        games = _of(league, _ask(f"{URL}?date={after.isoformat()}&timezone={ZONE}", timeout))
    except (OSError, ValueError) as exc:    # then some are kept, to be safe
        log.info("could not look ahead: %s", exc)
        return
    starts = [_start(g.get("date")) for g in games]
    if all(s is not None and s.astimezone(timezone.utc).date() > after for s in starts):
        _free = day


def fetch_goals(game_id: str, timeout: float = 10) -> list[dict]:
    """The goals of one game, oldest first. It costs one request."""
    if not game_id.isdecimal():
        raise ValueError("unusual game id")
    if _left is not None and _left <= FOR_GOALS:
        raise ValueError("the last requests are kept for the scores")
    return [e for e in map(_dict, _ask(f"{URL}/events?game={game_id}", timeout))
            if _text(e.get("type")).lower() == "goal"]


def _ask(url: str, timeout: float) -> list:
    global _left
    key = read_key()
    if not key:
        raise ValueError("no API-Sports key")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json", "x-apisports-key": key})
    data, headers = read_json(request, timeout, _open)
    _left = _int(headers.get("x-ratelimit-requests-remaining"), 0, 10_000_000)
    if data.get("errors"):      # a refusal comes back as a normal answer
        kinds = data["errors"]
        raise ValueError(f"refused: {', '.join(map(str, kinds)) if isinstance(kinds, dict) else 'error'}")
    answer = data.get("response")
    if not isinstance(answer, list):
        raise ValueError("not a list")
    return answer


def _still_to_play(game: Game) -> tuple[float, int]:
    """(seconds of play, breaks) that a game has left, by its own clock and not the schedule."""
    if game.period > 3:
        return 600.0, 0
    minutes = game.clock.partition(":")[0]
    part = (0.0 if game.status.startswith("END") else
            int(minutes) / PERIOD_MINUTES if minutes.isdecimal() else 1.0)
    breaks = 3 - max(1, game.period)
    return max(300.0, (breaks + part) * PERIOD_TAKES), breaks


def next_delay(games: Sequence[Game], failures: int, now: datetime,
               left: int | None = None) -> float:
    """Seconds until the next request, so that the day's allowance lasts.

    The user's own games get most of it. Other games are followed less closely, and
    some is kept for the games of the next afternoon, which share the same allowance.
    """
    left = _left if left is None else left
    if failures:
        return min(FIRST_RETRY * 2 ** min(failures - 1, 6), 3600)
    left = UNKNOWN_LEFT if left is None else left
    reset = datetime.combine(now.astimezone(timezone.utc).date() + timedelta(days=1), time(),
                             timezone.utc)
    to_reset = (reset - now).total_seconds() + 5
    if to_reset > 86400 - 600:      # just after the reset, the count can still be yesterday's
        left = max(left, UNKNOWN_LEFT)
    if left <= SPARE:
        return to_reset

    def seconds(moment: datetime) -> float:
        return (moment - now).total_seconds()

    playing = [g for g in games if g.state is State.LIVE
               or g.state is State.PRE and g.start and -GAME_LENGTH < g.start - now <= timedelta(0)]
    ahead = [g for g in games if g.state is State.PRE and g.start and g.start > now]
    if not playing:
        return min([3 * 3600.0] + [seconds(g.start) + 20 for g in ahead])

    mine = [g for g in playing if is_favourite(g, focus)]
    my_later = [g for g in ahead if is_favourite(g, focus) and g.start < reset]
    counted = mine or playing + [g for g in ahead if g not in my_later]
    busy = max((seconds(g.start + GAME_LENGTH) for g in counted if g.start), default=0.0)
    busy = max(1200.0, busy)
    free = _free == match_day(now)
    keep = SPARE if busy >= to_reset or free else TOMORROW if mine else TOMORROW_QUIET
    if mine and busy < to_reset and any(g not in mine for g in playing + ahead):
        keep = max(keep, LATER)
    if not mine and my_later:
        # only the part of my game before the reset needs saving for
        part = (reset - min(g.start for g in my_later)) / GAME_LENGTH
        keep = max(SPARE, round(MY_GAME * min(1.0, part)))
    pace = min(busy, to_reset) / max(1, left - keep)
    if mine:
        if busy < to_reset:                 # one steady pace to the end of my game
            play, breaks = max(map(_still_to_play, mine))
            if not breaks:                  # the last period may use some of tomorrow's
                keep //= 2
            pace = play / max(1, left - keep - BREAK_REQUESTS * breaks)
            if left > keep // 2:
                pace = min(pace, OTHERS)    # the finish matters most
        pace = FASTEST if left > 20 * UNKNOWN_LEFT else max(USEFUL, pace)   # or a paid plan
    if all(g.status.startswith(("END", "BREAK")) for g in mine or playing):
        pace = max(pace, INTERMISSION)
    return min(max(FASTEST if mine else OTHERS, pace), SLOWEST, to_reset)


# -- parsing ------------------------------------------------------------------

_LIVE = {"P1": 1, "P2": 2, "P3": 3, "OT": 4, "PT": 5}
_FINAL = {"FT": "FINAL", "AOT": "FINAL/OT", "AP": "FINAL/SO", "AW": "FINAL"}
_OFF = {"POST": "PPD", "CANC": "CANC", "ABD": "CANC", "INTR": "SUSP"}
PERIOD_MINUTES = 20
_PERIODS = ("first", "second", "third", "overtime", "penalties")


def _team(raw: dict) -> Team:
    full = _text(raw.get("name"), 60)
    if not full:
        raise ValueError("team without a name")
    name = full.rsplit(" U", 1)[0] if full.rsplit(" U", 1)[-1].isdigit() else full
    abbr, color, alt = NATIONS.get(name, (name[:3].upper(), Team.color, Team.alt_color))
    logo = raw.get("logo")
    return Team(id=_text(raw.get("id"), 20), abbr=abbr, name=name, full_name=name, color=color,
                alt_color=alt, logo_url=logo if allowed_logo_url(logo) else "")


def _lines(periods: dict) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(away, home) goals by period. They arrive as "home-away"."""
    away, home = [], []
    for name in _PERIODS:
        left, dash, right = _text(periods.get(name), 7).partition("-")
        if not dash or not left.isdecimal() or not right.isdecimal():
            break
        home.append(left)
        away.append(right)
    return tuple(away), tuple(home)


def _parse_game(raw: dict, league: League) -> Game:
    game_id = _text(raw.get("id"), 20)
    teams, scores = _dict(raw.get("teams")), _dict(raw.get("scores"))
    if not game_id:
        raise ValueError("game without an id")
    code = _text(_dict(raw.get("status")).get("short")).upper()
    away_line, home_line = _lines(_dict(raw.get("periods")))
    period, clock = _LIVE.get(code, 0), ""
    if period or code == "BT":
        state = State.LIVE
        period = period or max(1, len(home_line))
        name = "SO" if period == 5 else "OT" if period == 4 else f"P{period}"
        status = f"END {name}" if code == "BT" else name
        if code == "BT" and period > 1 and (away_line[-1], home_line[-1]) == ("0", "0"):
            # the next period is listed, at 0-0, before the break is over: which one ended is unsure
            status = "BREAK"
        # whole minutes played in this period, seen live on 29 December 2026
        minute = _int(raw.get("timer"), 0, PERIOD_MINUTES)
        if minute is not None and code in ("P1", "P2", "P3", "OT"):
            status += f" {minute}'"
            if code != "OT":        # its length depends on the round
                clock = f"{PERIOD_MINUTES - minute}:00"
    elif code in _FINAL:
        state, status, period = State.FINAL, _FINAL[code], len(home_line)
    elif code in _OFF:
        state, status = State.OFF, _OFF[code]
    elif code in ("NS", "TBD"):
        state, status = State.PRE, "TBD" if code == "TBD" else ""
    else:
        raise ValueError(f"unknown status {code!r}")
    played = state in (State.LIVE, State.FINAL)
    points = {side: _int(scores.get(side)) for side in ("away", "home")}
    if state is State.LIVE:
        # the periods can be a request ahead of the total, or the total can dip for a minute
        points = {side: max(points[side] or 0, sum(map(int, line[:4])))
                  for side, line in (("away", away_line), ("home", home_line))}
    return Game(
        id=game_id, league=league.key, state=state, start=_start(raw.get("date")),
        away=_team(_dict(teams.get("away"))), home=_team(_dict(teams.get("home"))),
        away_score=points["away"] if played else None,
        home_score=points["home"] if played else None,
        status=status, period=period, clock=clock,
        away_line=away_line if played else (), home_line=home_line if played else ())


def parse(data: dict, league: League) -> list[Game]:
    games: dict[str, Game] = {}
    for raw in _list(_dict(data).get("events")):
        try:
            game = _parse_game(_dict(raw), league)
        except Exception as exc:    # one odd game must not blank the tournament
            log.warning("skipped a %s game: %s", league.key, exc)
            continue
        games.setdefault(game.id, game)
    return list(games.values())
