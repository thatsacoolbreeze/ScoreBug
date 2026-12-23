"""ESPN's scoreboard JSON -> Game objects.

Parsing is pure and suspicious: the feed is undocumented, so every field may be
missing, null or of the wrong type. A bad field costs that field; a bad event
costs that event; neither ever costs the whole scoreboard.
"""
from __future__ import annotations

import gzip
import io
import json
import logging
import math
import re
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from typing import Any

from .leagues import League
from .model import Game, Situation, State, Team

log = logging.getLogger(__name__)

USER_AGENT = "ScoreBug/2.0"
MAX_RESPONSE_BYTES = 12 * 1024 * 1024
_COLLEGE = ("NCAAF", "NCAAM")
_OFF_LABELS = {
    "STATUS_POSTPONED": "PPD",
    "STATUS_CANCELED": "CANC",
    "STATUS_CANCELLED": "CANC",
    "STATUS_ABANDONED": "CANC",
    "STATUS_SUSPENDED": "SUSP",
}
_DELAYS = ("STATUS_DELAYED", "STATUS_DELAY", "STATUS_RAIN_DELAY", "STATUS_WEATHER_DELAY")


# -- small, forgiving accessors ------------------------------------------------

def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _text(value: Any, limit: int = 300) -> str:
    """A one-line string. Numbers are accepted, containers are not."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return ""
    return " ".join(str(value).split())[:limit]


def _int(value: Any, low: int = 0, high: int = 999) -> int | None:
    """An integer inside [low, high], else None. Zero stays zero."""
    if isinstance(value, dict):  # some feeds wrap scores as {"value": 7.0}
        value = value.get("value", value.get("displayValue"))
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or number != int(number):
        return None
    return int(number) if low <= number <= high else None


def _color(value: Any, fallback: str) -> str:
    text = _text(value).lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{6}", text):
        return "#" + text.upper()
    return fallback


def allowed_logo_url(url: Any) -> bool:
    """Only https images from the image hosts of the two score sources are downloaded."""
    if not isinstance(url, str) or not url or not url.isascii() or any(c <= " " or c == "\\" for c in url):
        return False
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (parts.scheme == "https" and (host.endswith(".espncdn.com") or host == "media.api-sports.io")
            and port in (None, 443) and "@" not in parts.netloc)


# -- pieces of a game ----------------------------------------------------------

def _logo(team: dict) -> str:
    logos = _list(team.get("logos"))
    dark = next((_dict(g).get("href") for g in logos if "dark" in _list(_dict(g).get("rel"))), None)
    first = dark or (_dict(logos[0]).get("href") if logos else None)
    for url in (team.get("logoDark"), team.get("logo"), first):
        if allowed_logo_url(url):
            return url
    return ""


def _record(competitor: dict) -> str:
    records = [_dict(r) for r in _list(competitor.get("records"))]
    overall = [r for r in records if _text(r.get("type")).lower() in ("total", "ytd")]
    for record in overall or records[:1]:
        return _text(record.get("summary"), 20)
    return ""


def _team(competitor: dict, league: League) -> Team:
    team = competitor.get("team")
    if not isinstance(team, dict):
        raise ValueError("competitor without a team")
    short = _text(team.get("shortDisplayName"), 40)
    abbr = _text(team.get("abbreviation"), 6) or short[:4].upper() or "TBD"
    name = _text(team.get("name"), 40) or short or _text(team.get("location"), 40) or abbr
    rank = None
    if league.key in _COLLEGE:  # ESPN uses 99 for "unranked"
        rank = _int(_dict(competitor.get("curatedRank")).get("current"), 1, 25)
    return Team(
        id=_text(team.get("id") or competitor.get("id"), 20),
        abbr=abbr,
        name=name,
        full_name=_text(team.get("displayName"), 60),
        color=_color(team.get("color"), Team.color),
        alt_color=_color(team.get("alternateColor"), Team.alt_color),
        logo_url=_logo(team),
        record=_record(competitor),
        rank=rank,
    )


def team_from(raw: dict, league: League) -> Team:
    """A team described by itself, as in a schedule, outside any game."""
    return _team({"team": raw}, league)


def _line(competitor: dict) -> tuple[str, ...]:
    out = []
    for entry in _list(competitor.get("linescores"))[:40]:
        entry = _dict(entry)
        text = _text(entry.get("displayValue"), 4)
        if not text:
            value = _int(entry.get("value"))
            text = "" if value is None else str(value)
        out.append(text)
    return tuple(out)


def _start(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        moment = moment.astimezone(timezone.utc)
        # Far-off years would overflow later date arithmetic on the screen side.
        return moment if 2000 <= moment.year <= 2100 else None
    except (ValueError, OverflowError):
        return None


def _state(kind: dict, period: int, has_points: bool) -> State:
    name = _text(kind.get("name")).upper()
    phase = _text(kind.get("state")).lower()
    if name in _OFF_LABELS:
        return State.OFF
    if name in _DELAYS:
        # A late first pitch is still pre-game; anything already played is live.
        started = phase == "in" or period > 1 or has_points
        return State.LIVE if started else State.PRE
    if phase == "post" or name.startswith(("STATUS_FINAL", "STATUS_FULL_TIME", "STATUS_FORFEIT")):
        return State.FINAL
    if phase == "in" or name in ("STATUS_IN_PROGRESS", "STATUS_HALFTIME", "STATUS_END_PERIOD"):
        return State.LIVE
    if phase != "pre" and kind.get("completed") is True:
        return State.FINAL
    return State.PRE


def _detail_text(kind: dict) -> str:
    return " ".join(_text(kind.get(k)) for k in ("altDetail", "detail", "shortDetail"))


def _is_shootout(league: League, kind: dict, period: int, playoffs: bool) -> bool:
    if league.sport != "hockey":
        return False
    if re.search(r"\bSO\b|shootout", _detail_text(kind) + " " + _text(kind.get("name")),
                 re.IGNORECASE):
        return True
    # Regular season has one overtime, so a fifth period can only be a shootout.
    return period == league.periods + 2 and not playoffs


def _overtime(league: League, period: int) -> str:
    extra = period - league.periods
    return "OT" if extra == 1 else f"{extra}OT"


def _period_name(league: League, period: int) -> str:
    if period > league.periods:
        return _overtime(league, period)
    if league.sport == "hockey":
        return f"P{period}"
    if league.sport == "basketball" and league.periods == 2:
        return f"H{period}"
    return f"Q{period}"


def _final_status(league: League, kind: dict, period: int, playoffs: bool) -> str:
    if league.sport == "baseball":
        return f"FINAL/{period}" if period and period != league.periods else "FINAL"
    if _is_shootout(league, kind, period, playoffs):
        return "FINAL/SO"
    if period > league.periods:
        return f"FINAL/{_overtime(league, period)}"
    return "FINAL"


def _live_status(league: League, kind: dict, period: int, clock: str, playoffs: bool) -> str:
    name = _text(kind.get("name")).upper()
    if name in _DELAYS:
        return "DELAY"
    if league.sport == "baseball":
        # The half-inning only exists in the display text ("Bot 7th").
        for key in ("detail", "shortDetail"):
            words = _text(kind.get(key)).lower().split()
            half = {"top": "TOP", "mid": "MID", "middle": "MID", "bot": "BOT",
                    "bottom": "BOT", "end": "END"}.get(words[0] if words else "")
            if half and period:
                return f"{half} {period}"
        return f"INN {period}" if period else "LIVE"
    if name == "STATUS_HALFTIME":
        return "HALF"
    if name == "STATUS_SHOOTOUT" or _is_shootout(league, kind, period, playoffs):
        return "SO"
    if not period:
        return "LIVE"
    label = _period_name(league, period)
    if name == "STATUS_END_PERIOD":
        return f"END {label}"
    return f"{label} {clock}".strip()


def _side(team_id: Any, away: Team, home: Team) -> str:
    if isinstance(team_id, dict):
        team_id = team_id.get("id") or _dict(team_id.get("team")).get("id")
    wanted = _text(team_id)
    if wanted and wanted == away.id:
        return "away"
    if wanted and wanted == home.id:
        return "home"
    return ""


def _power_play(situation: dict, rivals: dict[str, dict], away: Team, home: Team) -> str:
    """ESPN has no single documented shape for this, so try the plausible ones."""
    value = situation.get("powerPlay")
    if isinstance(value, str) and value.lower() in ("away", "home"):
        return value.lower()
    if isinstance(value, dict):
        value = value.get("teamId") or value.get("team") or value.get("id")
    for candidate in (value, situation.get("powerPlayTeam"), situation.get("powerPlayTeamId")):
        if not isinstance(candidate, bool) and (side := _side(candidate, away, home)):
            return side
    for side in ("away", "home"):
        if situation.get(f"{side}PowerPlay") is True or rivals[side].get("powerPlay") is True:
            return side
    return ""


def _situation(raw: dict, rivals: dict[str, dict], league: League,
               away: Team, home: Team) -> Situation:
    last_play = _text(_dict(raw.get("lastPlay")).get("text"))
    if league.sport == "football":
        down_distance = _text(raw.get("shortDownDistanceText"), 30)
        if not down_distance:
            down_distance = _text(raw.get("downDistanceText"), 60).split(" at ")[0]
        if not down_distance:
            down, distance = _int(raw.get("down"), 1, 4), _int(raw.get("distance"), 0, 99)
            if down and distance is not None:
                ordinal = ("1st", "2nd", "3rd", "4th")[down - 1]
                down_distance = f"{ordinal} & {distance or 'Goal'}"
        return Situation(
            down_distance=down_distance,
            ball_on=_text(raw.get("possessionText"), 20),
            possession=_side(raw.get("possession"), away, home),
            red_zone=raw.get("isRedZone") is True,
            away_timeouts=_int(raw.get("awayTimeouts"), 0, 3),
            home_timeouts=_int(raw.get("homeTimeouts"), 0, 3),
            last_play=last_play,
        )
    if league.sport == "baseball":
        return Situation(
            balls=_int(raw.get("balls"), 0, 4),
            strikes=_int(raw.get("strikes"), 0, 3),
            outs=_int(raw.get("outs"), 0, 3),
            bases=tuple(raw.get(k) not in (None, False, 0, "") for k in
                        ("onFirst", "onSecond", "onThird")),
            last_play=last_play,
        )
    if league.sport == "hockey":
        return Situation(power_play=_power_play(raw, rivals, away, home), last_play=last_play)
    return Situation(possession=_side(raw.get("possession"), away, home), last_play=last_play)


def _broadcast(competition: dict) -> str:
    entries = [_dict(b) for b in _list(competition.get("broadcasts"))]
    entries.sort(key=lambda b: _text(b.get("market")).lower() != "national")  # stable
    for entry in entries:
        for name in _list(entry.get("names")):
            if text := _text(name, 30):
                return text
    for entry in entries:               # the shape used in team schedules
        if text := _text(_dict(entry.get("media")).get("shortName"), 30):
            return text
    return ""


def _odds(competition: dict) -> str:
    for entry in _list(competition.get("odds")):
        if not isinstance(entry, dict):
            continue  # ESPN really does send [null]
        parts = [_text(entry.get("details"), 30)]
        total = entry.get("overUnder")
        if isinstance(total, (int, float)) and not isinstance(total, bool) and 0 < total < 1000:
            parts.append(f"O/U {total:g}")
        if text := "  ".join(p for p in parts if p):
            return text
    return ""


def _first_field(items: Any, key: str) -> str:
    items = _list(items)
    return _text(_dict(items[0]).get(key)) if items else ""


# -- the event -----------------------------------------------------------------

def _parse_event(event: dict, league: League) -> Game:
    competitions = _list(event.get("competitions"))
    competition = _dict(competitions[0]) if competitions else {}
    game_id = _text(event.get("id") or competition.get("id"), 40)
    rivals = {c.get("homeAway"): c for c in map(_dict, _list(competition.get("competitors")))
              if isinstance(c.get("homeAway"), str)}
    if not game_id or "away" not in rivals or "home" not in rivals:
        raise ValueError("event without an id and two sides")
    away, home = _team(rivals["away"], league), _team(rivals["home"], league)

    status = _dict(competition.get("status")) or _dict(event.get("status"))
    kind = _dict(status.get("type"))
    name = _text(kind.get("name")).upper()
    period = _int(status.get("period"), 0, 40) or 0
    scores = {side: _int(rivals[side].get("score")) for side in rivals if side in ("away", "home")}
    has_points = any(scores.values())
    state = _state(kind, period, has_points)
    season = _dict(event.get("season"))
    playoffs = _int(season.get("type"), 0, 9) == 3
    start = _start(event.get("date") or competition.get("date"))
    clock = _text(status.get("displayClock"), 10) if state is State.LIVE else ""

    if state is State.LIVE:
        text = _live_status(league, kind, period, clock, playoffs)
    elif state is State.FINAL:
        text = _final_status(league, kind, period, playoffs)
    elif state is State.OFF:
        text = _OFF_LABELS[name]
    elif name in _DELAYS:
        text = "DELAY"
    else:
        tbd = competition.get("timeValid") is False or start is None
        text = "TBD" if tbd else ""  # the screen formats known start times itself

    # A suspended game keeps what was played; other unplayed games show no score.
    played = state in (State.LIVE, State.FINAL) or (text == "SUSP" and has_points)
    situation = Situation()
    if state is State.LIVE:
        situation = _situation(_dict(competition.get("situation")), rivals, league, away, home)

    return Game(
        id=game_id,
        league=league.key,
        state=state,
        start=start,
        away=away,
        home=home,
        away_score=scores["away"] if played else None,
        home_score=scores["home"] if played else None,
        status=text,
        period=period,
        clock=clock,
        away_line=_line(rivals["away"]) if played else (),
        home_line=_line(rivals["home"]) if played else (),
        broadcast=_broadcast(competition),
        note=_first_field(competition.get("notes"), "headline"),
        headline=_first_field(competition.get("headlines"), "shortLinkText"),
        odds=_odds(competition),
        situation=situation,
    )


def parse_scoreboard(data: dict, league: League) -> list[Game]:
    """Every readable game, in ESPN's order. A malformed event is skipped."""
    games: list[Game] = []
    seen: set[str] = set()
    for event in _list(_dict(data).get("events")):
        try:
            game = _parse_event(_dict(event), league)
        except Exception as exc:  # one odd event must not blank the league
            log.warning("skipped a %s event: %s", league.key, exc)
            continue
        if game.id not in seen:
            seen.add(game.id)
            games.append(game)
    return games


# -- network -------------------------------------------------------------------

def scoreboard_url(league: League, day: date | None) -> str:
    query = {"region": "us", "lang": "en", **league.params}
    if day is not None:
        query["dates"] = day.strftime("%Y%m%d")
    return f"{league.url}?{urllib.parse.urlencode(query)}"


def fetch(league: League, day: date | None, timeout: float = 10) -> dict:
    """Download one scoreboard. day None = ESPN's current slate.

    Raises OSError or ValueError, so that a failed refresh is never mistaken
    for an empty day.
    """
    request = urllib.request.Request(
        scoreboard_url(league, day),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                 "Accept-Encoding": "gzip"},
    )
    data, _ = read_json(request, timeout)
    if not isinstance(data.get("events"), list):
        raise ValueError("not a scoreboard")
    return data


def read_json(request: urllib.request.Request, timeout: float, opener=None):
    """(the JSON object, the response headers), with limits on time and size."""
    # The socket timeout is per read; the deadline also stops a slow trickle.
    deadline = time.monotonic() + timeout * 2
    with (opener or urllib.request.urlopen)(request, timeout=timeout) as response:  # verifies certificates
        if not response.geturl().startswith("https://"):
            raise ValueError("redirected away from https")
        chunks, size = [], 0
        while chunk := response.read1(65536):
            size += len(chunk)
            if size > MAX_RESPONSE_BYTES:
                raise ValueError("response too large")
            if time.monotonic() > deadline:
                raise TimeoutError("response too slow")
            chunks.append(chunk)
        encoding = (response.headers.get("Content-Encoding") or "").lower()
    body = b"".join(chunks)
    if encoding == "gzip":
        with gzip.GzipFile(fileobj=io.BytesIO(body)) as stream:
            body = stream.read(MAX_RESPONSE_BYTES + 1)  # bounded against a gzip bomb
        if len(body) > MAX_RESPONSE_BYTES:
            raise ValueError("response too large")
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    return data, response.headers
