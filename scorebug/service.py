"""When to fetch, what to keep and what changed.

One scheduler thread owns all league state and is the only caller of
on_snapshot. Each fetch runs on a daemon thread and hands its result back to it, so
one slow league never holds up another.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import re
import threading
import time
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Sequence

from . import apisports
from .leagues import LEAGUES, League
from .model import Game, LeagueStatus, ScoreEvent, Situation, Snapshot, State, Team
from .settings import atomic_write
from .slate import is_favourite
from .sources import fetch, parse

log = logging.getLogger(__name__)

LIVE_DELAY = 15
MINE_DELAY = 8                    # while a game of mine is on; ESPN renews its answers this often
SOON_DELAY = 30
LATER_DELAY = 5 * 60
IDLE_DELAY = 15 * 60
MAX_BACKOFF = 5 * 60
# for a source with few requests: too new to refresh by hand, and old enough after a break
SCARCE_FRESH, CATCH_UP_SCARCE = 20, 5 * 60

CACHE_VERSION = 1
CACHE_MAX_AGE = timedelta(hours=36)
CACHE_KEEP = timedelta(days=7)
CACHE_REWRITE_SECONDS = 10 * 60   # keep the saved time fresh without churning the disk
_CACHE_NAME = re.compile(r"scores_[A-Z]+_(today|\d{8})\.json")
_TEMP_NAME = re.compile(r"\.scores_[A-Z]+_(today|\d{8})\.json\..*\.tmp")
_HOMER = re.compile(r"\bhomer(s|ed)?\b|\bhome run\b|\bgrand slam\b", re.IGNORECASE)
_UNSET = object()


def next_delay(games: Sequence[Game], failing_count: int, now: datetime,
               mine: Iterable[str] = ()) -> int:
    """Seconds until a league should be fetched again (design spec section 3)."""
    if failing_count > 0:
        return min(LIVE_DELAY * 2 ** min(failing_count - 1, 10), MAX_BACKOFF)
    live = [g for g in games if g.state is State.LIVE]
    if live:
        return MINE_DELAY if any(is_favourite(g, mine) for g in live) else LIVE_DELAY
    delay = IDLE_DELAY
    for game in games:
        if game.state is not State.PRE:
            continue
        if game.status == "DELAY":
            return SOON_DELAY
        if game.start is None:
            continue
        until = game.start - now
        # A TBD start is a placeholder, and a day-old "scheduled" game is a feed
        # leftover: neither is worth polling every half minute.
        if game.status != "TBD" and timedelta(hours=-12) <= until <= timedelta(minutes=15):
            return SOON_DELAY
        if abs(until) < timedelta(hours=24):
            delay = LATER_DELAY
    return delay


def current_slate(league: League, games: Iterable[Game], now: datetime) -> tuple[Game, ...]:
    """Drop games too far from now to belong on a "today" bar. Live games always stay."""
    first = now - timedelta(hours=league.hours_back)
    last = now + timedelta(hours=league.hours_ahead)
    return tuple(g for g in games
                 if g.state is State.LIVE or (g.start is not None and first <= g.start <= last))


def score_events(league: League, before: dict[str, Game], games: Iterable[Game]) -> list[ScoreEvent]:
    """Scores that rose between two good fetches of a game that was live."""
    events = []
    for game in games:
        old = before.get(game.id)
        if old is None or old.state is not State.LIVE or game.state not in (State.LIVE, State.FINAL):
            continue
        if league.sport == "basketball":  # a score every few seconds is not news
            continue
        if league.sport == "hockey" and game.status in ("SO", "FINAL/SO"):
            continue                    # the goal added for winning a shootout has no scorer
        for side in ("away", "home"):
            was, now = getattr(old, f"{side}_score"), getattr(game, f"{side}_score")
            if was is None or now is None or now <= was:
                continue
            points = now - was
            events.append(ScoreEvent(game, side, points,
                                     _label(league.sport, points, game.situation.last_play)))
    return events


def _label(sport: str, points: int, last_play: str) -> str:
    if sport == "football":
        if points == 2:
            return "SAFETY" if "safety" in last_play.lower() else ""
        return {3: "FIELD GOAL", 6: "TOUCHDOWN", 7: "TOUCHDOWN", 8: "TOUCHDOWN"}.get(points, "")
    if sport == "hockey":
        return "GOAL" if points == 1 else f"{points} GOALS"
    if sport == "baseball":
        if _HOMER.search(last_play):
            return "HOME RUN"
        return "RUN SCORES" if points == 1 else f"{points} RUNS SCORE"
    return ""


# -- disk cache ----------------------------------------------------------------

def _encode_game(game: Game) -> dict:
    out = asdict(game)
    out["state"] = game.state.value
    out["start"] = game.start.isoformat() if game.start else None
    return out


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


# Keyed by the annotations in model.py, so an unlisted new type rejects the file
# rather than slipping through unchecked.
_CHECKS: dict[str, Callable[[object], bool]] = {
    "str": lambda v: isinstance(v, str),
    "int": _is_int,
    "bool": lambda v: isinstance(v, bool),
    "int | None": lambda v: v is None or _is_int(v),
    "tuple[str, ...]": lambda v: isinstance(v, tuple) and all(isinstance(i, str) for i in v),
    "tuple[bool, bool, bool]": lambda v: (isinstance(v, tuple) and len(v) == 3
                                          and all(isinstance(i, bool) for i in v)),
    "State": lambda v: isinstance(v, State),
    "datetime | None": lambda v: v is None or (v.tzinfo is not None and 2000 <= v.year <= 2100),
    "Team": lambda v: isinstance(v, Team),
    "Situation": lambda v: isinstance(v, Situation),
}


def _checked(item):
    for spec in fields(item):
        if not _CHECKS[spec.type](getattr(item, spec.name)):
            raise ValueError(f"wrong type for {spec.name}")
    return item


def _tuple(value: object) -> tuple:
    if not isinstance(value, list):  # tuple("12") would quietly "work"
        raise ValueError("not a list")
    return tuple(value)


def _decode_team(raw: dict) -> Team:
    team = _checked(Team(**raw))
    if not all(re.fullmatch(r"#[0-9A-Fa-f]{6}", c) for c in (team.color, team.alt_color)):
        raise ValueError("bad colour")
    return team


def _decode_game(raw: dict) -> Game:
    values = dict(raw)
    values["state"] = State(values["state"])
    if values["start"] is not None:
        values["start"] = datetime.fromisoformat(values["start"])
    values["away"], values["home"] = _decode_team(values["away"]), _decode_team(values["home"])
    situation = dict(values["situation"])
    situation["bases"] = _tuple(situation["bases"])
    situation.pop("power_play", None)       # saved by version 2.2.0 and older
    values["situation"] = _checked(Situation(**situation))
    values["away_line"], values["home_line"] = _tuple(values["away_line"]), _tuple(values["home_line"])
    return _checked(Game(**values))


def _cache_path(cache_dir: Path, key: str, day: date | None) -> Path:
    return cache_dir / f"scores_{key}_{day.strftime('%Y%m%d') if day else 'today'}.json"


def _read_cache(path: Path, key: str, now: datetime) -> tuple[tuple[Game, ...], datetime] | None:
    """A recent, intact cache file, or None. Never raises."""
    try:
        raw = json.loads(path.read_bytes())
        if raw["version"] != CACHE_VERSION or raw["league"] != key:
            return None
        saved = datetime.fromisoformat(raw["saved"])
        if not timedelta(minutes=-5) <= now - saved <= CACHE_MAX_AGE:
            return None
        games = tuple(_decode_game(g) for g in raw["games"])
        if any(g.league != key for g in games):
            return None
        return games, saved
    except Exception:
        return None


def _prune_cache(cache_dir: Path, now: datetime) -> None:
    """Delete our own old files only; the folder may hold other things."""
    try:
        with os.scandir(cache_dir) as entries:
            for entry in list(entries):
                if not (_CACHE_NAME.fullmatch(entry.name) or _TEMP_NAME.fullmatch(entry.name)):
                    continue
                if entry.is_file() and now.timestamp() - entry.stat().st_mtime > CACHE_KEEP.total_seconds():
                    os.remove(entry.path)
    except OSError:
        pass


# -- service -------------------------------------------------------------------

@dataclass
class _Feed:
    """Everything known about one league. Guarded by the service lock."""
    league: League
    games: tuple[Game, ...] = ()
    updated: datetime | None = None
    good_at: float | None = None      # clock time of the data on screen
    failures: int = 0
    from_cache: bool = False
    due: float = 0.0
    fetching: bool = False
    again: bool = False               # refresh asked for while fetching
    stale: bool = False
    previous: dict[str, Game] = field(default_factory=dict)  # last good network fetch
    saved_games: tuple[Game, ...] | None = None
    saved_at: float = 0.0


def _resolve(leagues: Iterable[str | League]) -> list[League]:
    found: dict[str, League] = {}
    for item in leagues:
        league = item if isinstance(item, League) else LEAGUES.get(item)
        if league is not None:
            found[league.key] = league
    return list(found.values())


class ScoreService:
    def __init__(self, leagues: Iterable[str | League], on_snapshot: Callable[[Snapshot], None], *,
                 day: date | None = None, fetcher: Callable[[League, date | None], dict] = fetch,
                 cache_dir: Path | None = None, clock: Callable[[], float] = time.monotonic,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self._on_snapshot = on_snapshot
        self._fetcher = fetcher
        self._cache_dir = Path(cache_dir) if cache_dir else None
        self._clock = clock          # for intervals
        self._now = now              # for timestamps and game start times
        self._day = day
        self._lock = threading.Lock()
        self._feeds = {lg.key: _Feed(lg) for lg in _resolve(leagues)}
        # At most one fetch per (league, day), however often configure() is called.
        self._in_flight: set[tuple[str, date | None]] = set()
        self._dirty = False
        self._results: queue.SimpleQueue = queue.SimpleQueue()
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    # -- public ----------------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None or self._stopping.is_set():
            return
        self._thread = threading.Thread(target=self._run, name="scores", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._wake.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(1.8)

    def refresh_now(self) -> None:
        with self._lock:
            for feed in self._feeds.values():
                if feed.league.source == "apisports" and self._age(feed) < SCARCE_FRESH:
                    continue                # its few requests are not spent on impatience
                if feed.fetching:
                    feed.again = True
                else:
                    feed.due = self._clock()
        self._wake.set()

    def catch_up(self) -> None:
        """The PC woke up or is online again: fetch what failed or has grown old."""
        with self._lock:
            for feed in self._feeds.values():
                limit = CATCH_UP_SCARCE if feed.league.source == "apisports" else LIVE_DELAY
                if not feed.fetching and (feed.failures or self._age(feed) > limit):
                    feed.due = self._clock()
        self._wake.set()

    def _age(self, feed: _Feed) -> float:
        """Seconds since the last good fetch. Lock held."""
        return float("inf") if feed.good_at is None else self._clock() - feed.good_at

    def configure(self, *, leagues: Iterable[str | League] | None = None,
                  day: date | None = _UNSET) -> None:  # type: ignore[assignment]
        with self._lock:
            wanted = [f.league for f in self._feeds.values()] if leagues is None else _resolve(leagues)
            new_day = self._day if day is _UNSET else day
            same_day = new_day == self._day
            if same_day and [lg.key for lg in wanted] == list(self._feeds):
                return
            self._day = new_day
            feeds = {}
            for league in wanted:
                feed = self._feeds.get(league.key) if same_day else None
                if feed is None:
                    feed = _Feed(league, due=self._clock())
                feeds[league.key] = feed
            self._feeds = feeds
            self._dirty = True
        self._wake.set()

    # -- scheduler thread --------------------------------------------------------

    def _run(self) -> None:
        try:
            self._load_cache()
        except Exception:
            log.exception("could not load the score cache")
        while not self._stopping.is_set():
            self._wake.clear()  # before reading, so no wake-up is lost
            try:
                self._step()
            except Exception:
                log.exception("scheduler step failed")
                self._wake.wait(1)
                continue
            self._wake.wait(self._sleep_for())

    def _load_cache(self) -> None:
        if self._cache_dir is None:
            return
        moment = self._now()
        _prune_cache(self._cache_dir, moment)
        with self._lock:
            if self._day is not None:  # only today's slate is restored at start-up
                return
            for key, feed in self._feeds.items():
                cached = _read_cache(_cache_path(self._cache_dir, key, None), key, moment)
                if cached is None:
                    continue
                feed.games, feed.updated = cached
                feed.from_cache = True
                # Backdated, so old live scores are flagged without a new wait.
                feed.good_at = self._clock() - max(0.0, (moment - feed.updated).total_seconds())
                self._dirty = True

    def _step(self) -> None:
        events: list[ScoreEvent] = []
        writes: list[tuple[Path, str, tuple[Game, ...]]] = []
        while True:
            try:
                result = self._results.get_nowait()
            except queue.Empty:
                break
            self._apply(*result, events, writes)

        with self._lock:
            clock = self._clock()
            for feed in self._feeds.values():
                stale = (feed.good_at is not None and clock - feed.good_at >= feed.league.stale_after
                         and any(g.state is State.LIVE for g in feed.games))
                if stale != feed.stale:
                    feed.stale, self._dirty = stale, True
                if not feed.fetching and clock >= feed.due:
                    self._dispatch(feed)
            snapshot = self._snapshot(events) if self._dirty else None
            self._dirty = False

        for path, key, games in writes:
            self._write_cache(path, key, games)
        if snapshot is not None and not self._stopping.is_set():
            try:
                self._on_snapshot(snapshot)
            except Exception:
                log.exception("on_snapshot failed")

    def _dispatch(self, feed: _Feed) -> None:
        """Start a fetch, or wait for the one already running. Lock held."""
        key = (feed.league.key, self._day)
        if key not in self._in_flight and not self._stopping.is_set():
            # Daemon, so a hung download never keeps the program open after Quit.
            threading.Thread(target=self._fetch, args=(feed.league, self._day),
                             name=f"fetch-{feed.league.key}", daemon=True).start()
            self._in_flight.add(key)
        feed.fetching = True

    def _sleep_for(self) -> float:
        with self._lock:
            times = []
            for feed in self._feeds.values():
                if not feed.fetching:
                    times.append(feed.due)
                if not feed.stale and feed.good_at is not None and any(
                        g.state is State.LIVE for g in feed.games):
                    times.append(feed.good_at + feed.league.stale_after)
            clock = self._clock()
        # Capped so a clock jump (sleep, resume) is noticed within a minute.
        return min(60.0, max(0.0, min(times, default=clock + 60) - clock))

    def _fetch(self, league: League, day: date | None) -> None:
        """Fetch thread: network and parsing only, no shared state."""
        games = None
        try:
            data = self._fetcher(league, day)
            events = data["events"]
            parsed = parse(data, league)
            if events and not parsed:
                raise ValueError("no event could be read")  # keep the last good scores
            games = tuple(parsed) if day else current_slate(league, parsed, self._now())
        except Exception as exc:
            log.info("%s fetch failed: %s", league.key, exc)
        finally:
            self._results.put((league.key, day, games))
            self._wake.set()

    def _apply(self, key: str, day: date | None,
               games: tuple[Game, ...] | None, events: list, writes: list) -> None:
        with self._lock:
            self._in_flight.discard((key, day))
            feed = self._feeds.get(key)
            if day != self._day or feed is None:  # no longer wanted
                return
            clock, moment = self._clock(), self._now()
            feed.fetching = False
            self._dirty = True
            if games is None:
                feed.failures += 1
            else:
                # After a long gap the "new" scores are old news: no alerts.
                if feed.good_at is not None and clock - feed.good_at < feed.league.stale_after:
                    events.extend(score_events(feed.league, feed.previous, games))
                feed.previous = {g.id: g for g in games}
                feed.games, feed.updated, feed.good_at = games, moment, clock
                feed.failures, feed.from_cache = 0, False
                if self._cache_dir is not None and (
                        games != feed.saved_games or clock - feed.saved_at >= CACHE_REWRITE_SECONDS):
                    feed.saved_games, feed.saved_at = games, clock
                    writes.append((_cache_path(self._cache_dir, key, day), key, games))
            if feed.league.source == "apisports":
                wait = apisports.next_delay(feed.games, feed.failures, moment)
            else:
                wait = next_delay(feed.games, feed.failures, moment, apisports.focus)
            feed.due = clock if feed.again else clock + wait
            feed.again = False

    def _snapshot(self, events: list[ScoreEvent]) -> Snapshot:
        feeds = self._feeds.values()
        return Snapshot(
            games=tuple(g for f in feeds for g in f.games),
            leagues=tuple(LeagueStatus(f.league.key, f.updated,
                                       failing=f.failures > 0,
                                       from_cache=f.from_cache) for f in feeds),
            events=tuple(events),
        )

    def _write_cache(self, path: Path, key: str, games: tuple[Game, ...]) -> None:
        try:
            atomic_write(path, json.dumps({
                "version": CACHE_VERSION, "league": key, "saved": self._now().isoformat(),
                "games": [_encode_game(g) for g in games],
            }, separators=(",", ":")).encode("utf-8"))
        except (OSError, ValueError):
            log.warning("could not write %s", path, exc_info=True)
