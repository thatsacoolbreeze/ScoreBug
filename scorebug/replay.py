"""Keep a game's score updates, and play them back later. No Qt.

A recording is one text file for each game. Its first line is the whole game; each
line after it is what changed and when. A finished game that was never recorded can
be rebuilt from ESPN's play-by-play instead. Either way the result is the same list
of frames, which then goes through the same scoring rules as a live game.
"""
from __future__ import annotations

import json
import logging
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Iterator

from . import details, espn
from .closegames import CloseWatch
from .details import Details, ScoringPlay
from .espn import _dict, _int, _list, _text
from .leagues import BASE, LEAGUES
from .model import Game, LeagueStatus, ScoreEvent, Situation, Snapshot, State
from .service import _decode_game, _encode_game, score_events
from .slate import is_favourite

log = logging.getLogger(__name__)

SPEEDS = (10, 30, 60)
LONGEST_GAP = 30.0              # seconds of real time; longer breaks are cut to this
KEEP = 30                       # recordings; the oldest are deleted
MOST_BYTES = 8 * 1024 * 1024
_NAME = re.compile(r"([A-Z]+)_([0-9A-Za-z]{1,20})\.jsonl")
_VERSION = 1


@dataclass(frozen=True)
class Replay:
    """(seconds since the start, the game as it stood then), oldest first."""
    frames: tuple[tuple[float, Game], ...]
    scoring: tuple[ScoringPlay, ...] = ()       # newest first; empty if not known


@dataclass(frozen=True)
class Step:
    wait: float                 # seconds of game time since the step before
    game: Game
    events: tuple[ScoreEvent, ...]
    details: Details | None


# -- recording ------------------------------------------------------------------

class Recorder:
    """Writes down every change in the user's own games while they are live."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self._last: dict[str, dict] = {}        # key -> the game as last written

    def note(self, snapshot: Snapshot, mine: Iterable[str]) -> None:
        """Never raises: a full disk must not disturb the scores."""
        mine = set(mine)
        doubtful = {s.league for s in snapshot.leagues if s.failing or s.from_cache}
        for game in snapshot.games:
            if game.league in doubtful or game.replay:
                continue
            begun = game.key in self._last
            if game.state is not State.LIVE and not (begun and game.state is State.FINAL):
                continue
            if begun or is_favourite(game, mine):
                try:
                    self._write(game)
                except (OSError, ValueError) as exc:
                    log.warning("could not record %s: %s", game.key, exc)

    def _write(self, game: Game) -> None:
        now, old = _encode_game(game), self._last.get(game.key)
        changed = now if old is None else {k: v for k, v in now.items() if v != old[k]}
        if not changed:
            return
        path = self.folder / f"{game.league}_{game.id}.jsonl"
        if not _NAME.fullmatch(path.name):
            raise ValueError("unusual game id")
        if old is None:
            self.folder.mkdir(parents=True, exist_ok=True)
        line = {"t": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                "game" if old is None else "change": changed}
        if old is None:
            line["version"] = _VERSION
        with open(path, "a", encoding="utf-8") as stream:
            # the line break comes first, so a line cut short by a crash stays alone
            stream.write("\n" + json.dumps(line, ensure_ascii=False, separators=(",", ":")))
        self._last[game.key] = now
        if old is None:
            self._prune()
        if game.state is State.FINAL:
            del self._last[game.key]

    def _prune(self) -> None:
        for path in recordings(self.folder)[KEEP:]:
            path.unlink(missing_ok=True)


def recordings(folder: Path) -> list[Path]:
    """Our own files only, newest first."""
    try:
        found = [p for p in Path(folder).iterdir() if _NAME.fullmatch(p.name)]
        return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []


def title(path: Path) -> str:
    """"TB at CAR, 28 Dec", from the first line. "" if it cannot be read."""
    try:
        with open(path, encoding="utf-8") as stream:
            first = next(text for text in stream if text.strip())
        game = _decode_game(json.loads(first)["game"])
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        return ""
    day = game.start.astimezone().strftime(", %d %b").replace(", 0", ", ") if game.start else ""
    return f"{game.away.abbr} at {game.home.abbr}{day}"


def load(path: Path) -> Replay:
    """Raises OSError or ValueError. Damaged lines are left out."""
    if path.stat().st_size > MOST_BYTES:
        raise ValueError("recording too large")
    whole: dict | None = None
    frames: list[tuple[float, Game]] = []
    begun = None
    for text in path.read_text("utf-8", errors="replace").splitlines():
        try:
            line = json.loads(text)
            when = datetime.fromisoformat(line["t"])
            raw = line["game"] if "game" in line else {**whole, **line["change"]}
            game = _decode_game(raw)
            begun = begun or when
            at = (when - begun).total_seconds()
        except (ValueError, KeyError, TypeError):
            continue
        whole = raw
        if not frames or at >= frames[-1][0]:
            frames.append((at, game))
    if len(frames) < 2:
        raise ValueError("nothing to play")
    return Replay(tuple(frames))


# -- a finished game from ESPN ----------------------------------------------------

def can_rebuild(game: Game) -> bool:
    league = LEAGUES.get(game.league)
    return (league is not None and league.source == "espn" and league.sport != "baseball"
            and game.state is State.FINAL and not game.replay)


def ask_summary(game: Game) -> dict:
    query = urllib.parse.urlencode({"region": "us", "lang": "en", "event": game.id})
    request = urllib.request.Request(
        f"{BASE}/{LEAGUES[game.league].path}/summary?{query}",
        headers={"User-Agent": espn.USER_AGENT, "Accept": "application/json",
                 "Accept-Encoding": "gzip"})
    return espn.read_json(request, 15)[0]


def all_scoring(data: dict, game: Game) -> tuple[ScoringPlay, ...]:
    return details.parse_details(data, game, shown=200).scoring


def rebuild(data: dict, game: Game) -> Replay:
    """A finished game, play by play. Raises ValueError if ESPN has no plays for it."""
    league = LEAGUES[game.league]
    raw = data.get("plays")
    if not raw:
        raw = [p for drive in map(_dict, _list(_dict(data.get("drives")).get("previous")))
               for p in _list(drive.get("plays"))]
    plays = [p for p in map(_dict, _list(raw)) if _int(_dict(p.get("period")).get("number"), 1, 40)]
    # ESPN's order is right; its sequence numbers are not always
    frames: list[tuple[float, Game]] = []
    begun = None
    for play in plays:
        when = _wallclock(play)
        away, home = _int(play.get("awayScore")), _int(play.get("homeScore"))
        if when is None or away is None or home is None:
            continue
        begun = begun or when
        at = max((when - begun).total_seconds(), frames[-1][0] if frames else 0.0)
        frames.append((at, _as_it_stood(play, league, game, away, home,
                                        frames[-1][1] if frames else None)))
    if len(frames) < 2:
        raise ValueError("no plays to rebuild from")
    frames.append((frames[-1][0] + 10, game))
    return Replay(tuple(frames), all_scoring(data, game))


def _wallclock(play: dict) -> datetime | None:
    try:
        when = datetime.fromisoformat(_text(play.get("wallclock")))
    except ValueError:
        return None
    return when if when.tzinfo else None


def _as_it_stood(play: dict, league, game: Game, away: int, home: int,
                 before: Game | None) -> Game:
    period = _int(_dict(play.get("period")).get("number"), 1, 40)
    clock = _text(_dict(play.get("clock")).get("displayValue"), 8)
    kind = _text(_dict(play.get("type")).get("text")).lower()
    shootout = league.sport == "hockey" and period == league.periods + 2 \
        and game.status == "FINAL/SO"
    if shootout:                    # its goals do not count one by one
        away, home, clock = before.away_score, before.home_score, ""
    if league.sport == "hockey" and clock:
        clock = _time_left(clock, period > league.periods and game.status == "FINAL/OT"
                           or period > league.periods and game.status == "FINAL/SO")
    name = "SO" if shootout else espn._period_name(league, period)
    ended = kind in ("period end", "end period", "end of half", "end of quarter", "end of period")
    status = f"END {name}" if ended and not shootout else f"{name} {clock}".strip()
    lines = {}
    for side, now in (("away", away), ("home", home)):
        line = list(getattr(before, f"{side}_line")) if before else []
        line += ["0"] * (period - len(line))
        line[-1] = str(max(0, now - sum(int(v) for v in line[:-1])))
        lines[side] = tuple(line)
    return replace(
        game, state=State.LIVE, away_score=away, home_score=home, status=status, period=period,
        clock=clock, headline="", odds="", away_line=lines["away"], home_line=lines["home"],
        situation=_situation(play, league, game))


def _time_left(elapsed: str, short: bool) -> str:
    """ESPN's hockey plays count up; a scoreboard counts down."""
    minutes, _, seconds = elapsed.partition(":")
    if not (minutes.isdecimal() and seconds.isdecimal()):
        return elapsed
    gone = int(minutes) * 60 + int(seconds)
    left = max(0, (300 if short and gone <= 300 else 1200) - gone)
    return f"{left // 60}:{left % 60:02}"


def _situation(play: dict, league, game: Game) -> Situation:
    text = _text(play.get("text"), 200)
    side = espn._side(_dict(play.get("team")).get("id"), game.away, game.home)
    if league.sport == "football":
        start = _dict(play.get("start"))
        to_go = _int(start.get("yardsToEndzone"), 0, 100)
        down = _text(start.get("shortDownDistanceText"), 30)
        return Situation(
            down_distance=down, last_play=text,
            ball_on=_text(start.get("possessionText"), 20) if down else "",
            possession=espn._side(_dict(start.get("team")).get("id"), game.away, game.home),
            red_zone=bool(down) and to_go is not None and to_go <= 20)
    if league.sport == "hockey" and side:
        strength = _text(_dict(play.get("strength")).get("abbreviation"))
        other = "home" if side == "away" else "away"
        return Situation(last_play=text, power_play={"power-play": side,
                                                     "short-handed": other}.get(strength, ""))
    return Situation(last_play=text)


# -- playing it -------------------------------------------------------------------

def steps(replay: Replay) -> Iterator[Step]:
    """Each change in turn, with the alerts a live game would have given."""
    first = replay.frames[0][1]
    league, close = LEAGUES[first.league], CloseWatch()
    before, last = None, 0.0
    for at, game in replay.frames:
        game = replace(game, id=f"R{game.id}", replay=True)     # never mixed up with the real one
        events = tuple(score_events(league, {before.id: before}, [game])) if before else ()
        shot = Snapshot((game,), (LeagueStatus(league.key),), events)
        events += close.check(shot)
        yield Step(min(LONGEST_GAP, max(0.0, at - last)), game, events, _so_far(replay, game))
        before, last = game, at


def _so_far(replay: Replay, game: Game) -> Details | None:
    """The scoring plays up to this moment, so the drawer gives nothing away."""
    if not replay.scoring:
        return None
    known = []
    for play in replay.scoring:
        away, dash, home = play.score.partition("-")
        if dash and int(away) <= game.away_score and int(home) <= game.home_score:
            known.append(play)
    return Details(scoring=tuple(known[:details.SHOWN]), more=max(0, len(known) - details.SHOWN))
