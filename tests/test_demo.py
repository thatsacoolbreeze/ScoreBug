"""The demo feed and the choice of games. No Qt is needed here."""
from __future__ import annotations

import subprocess
import sys
import threading
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from scorebug.demo import DemoFeed
from scorebug.leagues import LEAGUES
from scorebug.model import Game, State, Team
from scorebug.slate import COLLEGE_CAP, order_games, select_games


def feed(**kw) -> DemoFeed:
    return DemoFeed(lambda s: None, **kw)


def test_demo_and_slate_do_not_import_qt():
    code = "import sys, scorebug.demo, scorebug.slate; print('PySide6' in sys.modules)"
    root = Path(__file__).resolve().parents[1]
    out = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True)
    assert out.stdout.strip() == "False", out.stderr


def test_snapshot_is_fixed_and_runs_repeat():
    a, b = feed(seed=3), feed(seed=3)
    assert a.snapshot().games == b.snapshot().games
    for _ in range(60):
        x, y = a.advance(), b.advance()
        assert x.games == y.games and x.events == y.events
    assert a.snapshot().games == b.snapshot().games      # the opening frame never moves


def test_every_state_is_covered():
    games = feed().snapshot().games
    assert {g.league for g in games} == set(LEAGUES)
    assert {g.state for g in games} == set(State)
    statuses = {g.status for g in games}
    assert {"HALF", "END Q1", "FINAL", "FINAL/SO", "FINAL/11", "PPD"} <= statuses
    assert any(s.startswith("OT ") for s in statuses)
    sits = [g.situation for g in games]
    assert any(s.down_distance == "3rd & 7" for s in sits)
    assert any(s.red_zone for s in sits) and any(s.power_play for s in sits)
    assert any(s.bases == (True, True, True) and (s.balls, s.strikes, s.outs) == (3, 2, 2)
               for s in sits)
    assert any(g.away.rank for g in games)
    assert any((g.home_score or 0) >= 100 for g in games)
    assert all(not t.logo_url for g in games for t in (g.away, g.home))


def test_games_progress_and_scores_raise_events():
    f = feed()
    seen, last = [], f.snapshot()
    for _ in range(300):
        now = f.advance()
        before = {g.key: g for g in last.games}
        for event in now.events:
            seen.append(event)
            side = f"{event.side}_score"
            assert getattr(event.game, side) - getattr(before[event.game.key], side) == event.points
        last = now
    assert seen and last.games != f.snapshot().games


def test_configure_start_and_stop():
    got, ready = [], threading.Event()
    f = DemoFeed(lambda s: (got.append(s), ready.set()), speed=50)
    f.configure(leagues=["NHL"])
    f.start()
    assert ready.wait(2)
    f.stop()
    assert {g.league for g in got[0].games} == {"NHL"}


def _college(n: int, state=State.PRE, rank=None, margin=None) -> Game:
    start = datetime(2026, 12, 23, 18, tzinfo=timezone.utc)
    return Game(str(n), "NCAAM", state, start,
                Team(f"a{n}", f"A{n}", "A", rank=rank), Team(f"h{n}", f"H{n}", "H"),
                away_score=None if margin is None else 60 + margin,
                home_score=None if margin is None else 60)


def test_crowded_college_slate_is_cut_to_what_matters():
    now = datetime(2026, 12, 23, 18, tzinfo=timezone.utc)
    games = [_college(n, State.FINAL, margin=30) for n in range(80)]
    games += [_college(100, State.LIVE, margin=20), _college(101, State.FINAL, rank=3, margin=40),
              _college(102, State.FINAL, margin=40), _college(103, State.FINAL, margin=1)]
    picked = select_games("NCAAM", games, ["NCAAM:A102"], now=now)
    ids = [g.id for g in picked]
    assert len(ids) == COLLEGE_CAP
    assert {"100", "101", "102", "103"} <= set(ids)
    assert ids[0] == "100" and ids[1] == "102"          # live first, then the favourite
    again = select_games("NCAAM", games, ["NCAAM:A102"], keep=[g.key for g in picked], now=now)
    assert again == picked


def test_small_and_professional_slates_are_not_cut():
    games = [_college(n) for n in range(COLLEGE_CAP)]
    assert len(select_games("NCAAM", games, [])) == COLLEGE_CAP
    pro = [replace(_college(n), league="NBA") for n in range(40)]
    assert len(select_games("NBA", pro, [])) == 40


def test_order_live_favourites_live_favourites_soon_finals():
    games = [_college(1, State.FINAL), _college(2), _college(3, State.LIVE),
             _college(4, State.LIVE), _college(5, State.FINAL), _college(6, State.OFF)]
    out = order_games(games, ["NCAAM:H4", "NCAAM:A5"])
    assert [g.id for g in out] == ["4", "3", "5", "2", "1", "6"]
