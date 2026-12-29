import dataclasses
import json
import os
import queue
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from scorebug import service
from scorebug.leagues import LEAGUES
from scorebug.model import Game, State, Team
from scorebug.service import ScoreService, next_delay

NOW = datetime(2026, 12, 23, 18, 0, tzinfo=timezone.utc)


def game(state=State.LIVE, start=NOW, status="", league="NFL"):
    team = Team("1", "AAA", "A")
    return Game("1", league, state, start, team, team, status=status)


@pytest.mark.parametrize("games,failing,expected", [
    ([], 0, 900),
    ([game()], 0, 15),
    ([game(State.PRE, NOW + timedelta(minutes=15))], 0, 30),
    ([game(State.PRE, NOW - timedelta(minutes=5))], 0, 30),
    ([game(State.PRE, NOW + timedelta(minutes=16))], 0, 300),
    ([game(State.PRE, NOW, status="TBD")], 0, 300),
    ([game(State.PRE, NOW + timedelta(days=3))], 0, 900),
    ([game(State.PRE, None, status="TBD")], 0, 900),
    ([game(State.FINAL)], 0, 900),
    ([game(State.OFF)], 0, 900),
    ([game()], 1, 15), ([], 2, 30), ([], 3, 60), ([], 5, 240), ([], 6, 300), ([], 10_000, 300),
])
def test_next_delay(games, failing, expected):
    assert next_delay(games, failing, NOW) == expected


def test_my_games_are_fetched_more_often():
    assert next_delay([game()], 0, NOW, {"NFL:AAA"}) == 8
    assert next_delay([game()], 0, NOW, {"NFL:BBB"}) == 15
    assert next_delay([game()], 1, NOW, {"NFL:AAA"}) == 15
    assert next_delay([game(State.PRE, NOW + timedelta(days=3))], 0, NOW, {"NFL:AAA"}) == 900


# -- a feed we control ---------------------------------------------------------

def event(away=0, home=0, state="in", last_play="", eid="1"):
    def side(ha, tid, score):
        return {"homeAway": ha, "score": str(score), "team": {"id": tid, "abbreviation": ha.upper()}}
    return {"id": eid, "date": "2026-12-23T17:00Z", "competitions": [{
        "competitors": [side("away", "1", away), side("home", "2", home)],
        "status": {"period": 1, "displayClock": "5:00", "type": {"state": state}},
        "situation": {"lastPlay": {"text": last_play}}}]}


def board(*events):
    return {"events": list(events)}


class Harness:
    def __init__(self, leagues=("NFL",), **kwargs):
        self.time = 1000.0
        self.answers = {k: board(event()) for k in LEAGUES}
        self.calls = []
        self.shots = queue.Queue()
        self.service = ScoreService(leagues, self.shots.put, fetcher=self.fetch,
                                    clock=lambda: self.time, now=lambda: NOW, **kwargs)

    def fetch(self, league, day):
        self.calls.append((league.key, day))
        answer = self.answers[league.key]
        if callable(answer):
            answer = answer()
        if isinstance(answer, Exception):
            raise answer
        return answer

    def next(self):
        return self.shots.get(timeout=2)

    def advance(self, seconds):
        self.time += seconds
        self.service._wake.set()

    def poll(self, answer, league="NFL", seconds=15):
        self.answers[league] = answer
        self.advance(seconds)
        return self.next()


@pytest.fixture
def harness():
    made = []

    def make(*args, **kwargs):
        made.append(Harness(*args, **kwargs))
        return made[-1]

    yield make
    for item in made:
        item.service.stop()


def test_catching_up_after_a_break(harness):
    h = harness(["NFL", "WJC"])
    h.answers["WJC"] = {"events": []}
    h.service.start()
    while len(h.calls) < 2 or any(f.fetching for f in h.service._feeds.values()):
        time.sleep(0.01)

    def due():
        h.service.catch_up()
        now = {k: f.due <= h.time or f.fetching for k, f in h.service._feeds.items()}
        return now
    h.service.stop()                                # only the plan is looked at
    assert due() == {"NFL": False, "WJC": False}    # nothing is old yet
    h.time += 14
    h.service._feeds["NFL"].failures = 1
    assert due() == {"NFL": True, "WJC": False}
    h.time += 300
    assert due() == {"NFL": True, "WJC": True}
    h.service._feeds["WJC"].good_at, h.service._feeds["WJC"].due = h.time - 5, h.time + 99
    h.service.refresh_now()                         # asked by hand, but it is new enough
    assert h.service._feeds["WJC"].due == h.time + 99


def test_first_load_then_score(harness):
    h = harness()
    h.answers["NFL"] = board(event(away=7))
    h.service.start()
    first = h.next()
    assert first.games[0].away_score == 7 and first.events == ()
    assert first.leagues[0].updated == NOW and not first.leagues[0].failing
    scored = h.poll(board(event(away=14)))
    (e,) = scored.events
    assert (e.side, e.points, e.label) == ("away", 7, "TOUCHDOWN")
    assert h.poll(board(event(away=14))).events == ()          # exactly once
    assert h.poll(board(event(away=13))).events == ()          # correction down
    final = h.poll(board(event(away=13, home=3, state="post")))
    assert [(e.side, e.label) for e in final.events] == [("home", "FIELD GOAL")]
    assert h.poll(board(event(away=20, home=3, state="post")), seconds=900).events == ()
    assert h.calls[0] == ("NFL", None)


@pytest.mark.parametrize("league,points,play,label", [
    ("NFL", 2, "Sacked in end zone, SAFETY", "SAFETY"), ("NFL", 2, "pass complete", ""), ("NFL", 1, "", ""),
    ("NHL", 1, "", "GOAL"), ("NHL", 2, "", "2 GOALS"),
    ("MLB", 1, "Judge homered to left", "HOME RUN"),
    ("MLB", 1, "Judge singled", "RUN SCORES"), ("MLB", 3, "Judge doubled", "3 RUNS SCORE")])
def test_labels(harness, league, points, play, label):
    h = harness([league])
    h.service.start()
    h.next()
    assert h.poll(board(event(home=points, last_play=play)), league).events[0].label == label


def test_basketball_has_no_events(harness):
    h = harness(["NBA"])
    h.service.start()
    h.next()
    assert h.poll(board(event(away=3)), "NBA").events == ()


def test_failure_keeps_scores_backs_off_and_marks_delayed(harness):
    h = harness()
    h.service.start()
    h.next()
    failed = h.poll(OSError("offline"))
    assert failed.games and failed.leagues[0].failing
    h.advance(14)
    h.poll(OSError("offline"), seconds=1)
    assert len(h.calls) == 3
    h.advance(29)                       # second backoff is 30 s
    h.poll(OSError("offline"), seconds=1)
    assert len(h.calls) == 4
    recovered = h.poll(board(event(away=7)), seconds=200)
    while recovered.leagues[0].failing:  # the delayed mark may be published first
        recovered = h.next()
    assert recovered.events == ()        # too old to announce
    assert recovered.games[0].away_score == 7


def test_hanging_fetch_marks_delayed(harness):
    h = harness()
    h.service.start()
    h.next()
    release = threading.Event()
    h.answers["NFL"] = lambda: (release.wait(5), board())[1]
    h.advance(15)
    h.advance(180)
    shot = h.next()             # republished so the screen can age the scores
    assert not shot.leagues[0].failing and shot.games
    release.set()


@pytest.mark.parametrize("answer", [ValueError("bad"), {"nope": 1}, board({"id": "x"})])
def test_unreadable_response_is_a_failure(harness, answer):
    h = harness()
    h.service.start()
    h.next()
    shot = h.poll(answer)
    assert shot.leagues[0].failing and len(shot.games) == 1


def test_slow_league_does_not_block_others_and_stop_is_quick(harness):
    h = harness(["NFL", "NHL"])
    release = threading.Event()
    h.answers["NFL"] = lambda: (release.wait(5), board(event()))[1]
    h.service.start()
    assert [g.league for g in h.next().games] == ["NHL"]
    assert h.poll(board(event(away=1)), "NHL").events[0].label == "GOAL"
    began = time.monotonic()
    h.service.stop()
    assert time.monotonic() - began < 2
    release.set()
    time.sleep(0.05)
    assert h.shots.empty()


def test_configure_drops_stale_responses(harness):
    h = harness()
    release = threading.Event()
    started = threading.Event()

    def answer():
        if h.calls[-1][1] is None:
            started.set()
            release.wait(5)
            return board(event(away=99))
        return board(event(away=3))

    h.answers["NFL"] = answer
    h.service.start()
    assert started.wait(2)
    h.service.configure(day=date(2026, 12, 22))
    shot = h.next()
    while not shot.games:
        shot = h.next()
    release.set()
    time.sleep(0.05)
    h.service.refresh_now()
    assert h.next().games[0].away_score == 3
    assert shot.games[0].away_score == 3 and shot.events == ()
    assert h.calls[-1] == ("NFL", date(2026, 12, 22))


def test_configure_leagues(harness):
    h = harness(["NFL", "NHL"])
    h.service.start()
    while len(h.next().games) < 2:
        pass
    h.service.configure(leagues=["NHL", "nonsense"])
    shot = h.next()
    assert [s.league for s in shot.leagues] == ["NHL"] and [g.league for g in shot.games] == ["NHL"]


def test_callback_errors_do_not_kill_the_worker():
    seen = queue.Queue()

    def explode(snapshot):
        seen.put(snapshot)
        raise RuntimeError("screen bug")

    svc = ScoreService(["NFL"], explode, fetcher=lambda *a: board(event()))
    svc.start()
    try:
        seen.get(timeout=2)
        svc.refresh_now()
        seen.get(timeout=2)
    finally:
        svc.stop()


# -- disk cache ----------------------------------------------------------------

def test_cache_round_trip_and_no_alerts_from_cache(harness, tmp_path):
    h = harness(cache_dir=tmp_path)
    h.answers["NFL"] = board(event(away=7))
    h.service.start()
    original = h.next()
    h.service.stop()
    assert [p.name for p in tmp_path.iterdir()] == ["scores_NFL_today.json"]

    again = harness(cache_dir=tmp_path)
    gate = threading.Event()
    again.answers["NFL"] = lambda: (gate.wait(5), board(event(away=14)))[1]
    again.service.start()
    cached = again.next()
    assert cached.games == original.games and cached.leagues[0].from_cache
    gate.set()
    fresh = again.next()
    assert fresh.events == () and not fresh.leagues[0].from_cache


def write_cache(path, when, **changes):
    payload = {"version": service.CACHE_VERSION, "league": "NFL", "saved": when.isoformat(),
               "games": [service._encode_game(game(State.FINAL))]}
    path.write_text(json.dumps({**payload, **changes}), encoding="utf-8")


def test_cache_rejects_old_corrupt_and_wrong(tmp_path):
    path = tmp_path / "scores_NFL_today.json"
    write_cache(path, NOW - timedelta(hours=35))
    assert service._read_cache(path, "NFL", NOW)
    write_cache(path, NOW - timedelta(hours=37))
    assert service._read_cache(path, "NFL", NOW) is None
    for changes in ({"version": 99}, {"league": "NHL"}, {"games": [{"id": 1}]}, {"saved": "x"}):
        write_cache(path, NOW, **changes)
        assert service._read_cache(path, "NFL", NOW) is None
    path.write_bytes(b"\x00garbage")
    assert service._read_cache(path, "NFL", NOW) is None


def test_prune_only_our_old_files(tmp_path):
    old = (NOW - timedelta(days=8)).timestamp()
    names = ["scores_NFL_20261201.json", ".scores_NFL_today.json.ab12.tmp", "settings.json",
             "scores_notes.json", "scores_NHL_today.json"]
    for name in names:
        (tmp_path / name).write_text("x")
        os.utime(tmp_path / name, (old, old))
    os.utime(tmp_path / "scores_NHL_today.json", (NOW.timestamp(), NOW.timestamp()))
    service._prune_cache(tmp_path, NOW)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["scores_NHL_today.json", "scores_notes.json", "settings.json"]


def test_explicit_day_is_not_restored_at_start(harness, tmp_path):
    write_cache(tmp_path / "scores_NFL_today.json", NOW)
    h = harness(cache_dir=tmp_path, day=date(2026, 12, 22))
    h.service.start()
    assert not h.next().leagues[0].from_cache


def test_current_slate_keeps_near_games_and_drops_far_ones():
    from datetime import datetime, timedelta, timezone
    from scorebug.leagues import LEAGUES
    from scorebug.model import Game, State, Team
    from scorebug.service import current_slate

    now = datetime(2026, 12, 23, 14, tzinfo=timezone.utc)
    team = Team("1", "AAA", "A")

    def game(key, state, hours):
        start = None if hours is None else now + timedelta(hours=hours)
        return Game(f"{state.value}{hours}", key, state, start, team, team)

    def kept(key, *games):
        return [g.id for g in current_slate(LEAGUES[key], games, now)]

    # Spring training in February must not appear in December.
    assert kept("MLB", game("MLB", State.PRE, 24 * 58)) == []
    assert kept("NCAAF", game("NCAAF", State.PRE, 5), game("NCAAF", State.PRE, 80),
                game("NCAAF", State.FINAL, -15), game("NCAAF", State.FINAL, -170)) == ["pre5", "final-15"]
    # The NFL is shown by week.
    assert kept("NFL", game("NFL", State.PRE, 130), game("NFL", State.FINAL, -50)) == ["pre130", "final-50"]
    assert kept("NHL", game("NHL", State.LIVE, None), game("NHL", State.PRE, None)) == ["liveNone"]


def test_repeated_configure_keeps_one_fetch_in_flight(harness):
    h = harness(["NFL", "NHL"])
    release = threading.Event()
    for key in ("NFL", "NHL"):
        h.answers[key] = lambda: (release.wait(5), board(event()))[1]
    h.service.start()
    for i in range(100):
        h.service.configure(leagues=["NFL"] if i % 2 else ["NHL", "NFL"])
        h.service.configure(day=None if i % 2 else date(2026, 12, 22))
    h.service.configure(leagues=["NFL", "NHL"], day=None)
    time.sleep(0.05)
    assert len(h.calls) <= 4 and len(set(h.calls)) == len(h.calls)  # two leagues, two days
    release.set()
    shot = h.next()
    while len(shot.games) < 2:  # the fetch begun before all that is still used
        shot = h.next()
    assert len(h.calls) <= 4


@pytest.mark.parametrize("path,value", [
    (("away", "abbr"), 5), (("away", "color"), "red"), (("home", "rank"), "1"), (("away", "logo_url"), None),
    (("situation", "outs"), "2"), (("situation", "red_zone"), 1), (("situation", "bases"), [1, 0, 0]),
    (("situation", "last_play"), []), (("period",), True), (("away_line",), "12"), (("home_line",), [1]),
    (("headline",), 7), (("start",), "0001-01-01T00:00:00+00:00"), (("home",), None), (("away_score",), 1.5)])
def test_cache_with_wrong_types_is_ignored(tmp_path, path, value):
    raw = service._encode_game(game(State.FINAL))
    raw = json.loads(json.dumps(raw))
    target = raw
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    file = tmp_path / "scores_NFL_today.json"
    write_cache(file, NOW, games=[raw])
    assert service._read_cache(file, "NFL", NOW) is None


QUIT = """
import sys, threading, time
sys.path.insert(0, sys.argv[1])
from scorebug.logos import LogoStore
from scorebug.service import ScoreService

running = threading.Semaphore(0)

def hang(*args):
    running.release()
    time.sleep(30)

service = ScoreService(["NFL"], lambda s: None, fetcher=hang)
store = LogoStore(sys.argv[2], lambda *a: None, downloader=hang)
service.start()
store.get("https://a.espncdn.com/x.png")
assert running.acquire(timeout=2) and running.acquire(timeout=2)
service.stop()
store.close()
"""


def test_quit_does_not_wait_for_hung_downloads(tmp_path):
    root = Path(__file__).resolve().parents[1]
    began = time.monotonic()
    subprocess.run([sys.executable, "-B", "-c", QUIT, str(root), str(tmp_path)], check=True, timeout=4.5)
    assert time.monotonic() - began < 4
