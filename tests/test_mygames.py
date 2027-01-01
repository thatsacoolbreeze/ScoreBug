"""Close finishes, pinned games, following one game, and opening it at game time."""
from __future__ import annotations

import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF, QRect
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from scorebug import app as application
from scorebug.closegames import CLOSE, OVERTIME, CloseWatch, clock_seconds, drama
from scorebug.demo import DemoFeed
from scorebug.model import LeagueStatus, ScoreEvent, Snapshot, State
from scorebug.settings import MAX_FOLLOWED, Settings, load, validate
from scorebug.slate import pin_games
from scorebug.ui.bar import BarModel, BarWidget

NOW = datetime(2026, 12, 23, 23, 0, tzinfo=timezone.utc)
SNAP = DemoFeed(lambda s: None).snapshot()
GAMES = {g.key: g for g in SNAP.games}


@pytest.fixture(scope="module", autouse=True)
def app():
    return QApplication.instance() or QApplication([])


def game(league="NBA", state=State.LIVE, score=(100, 97), period=4, clock="2:10", **kw):
    base = next(g for g in SNAP.games if g.league == league)
    kw.setdefault("start", NOW - timedelta(hours=2))
    return replace(base, state=state, away_score=score[0], home_score=score[1], period=period,
                   clock=clock, status=f"Q{period} {clock}", **kw)


def snapshot(*games, events=(), **status):
    leagues = {g.league for g in games}
    status.setdefault("updated", datetime.now(timezone.utc))
    return Snapshot(tuple(games), tuple(LeagueStatus(k, **status) for k in leagues), tuple(events))


# ------------------------------------------------------------- close finishes
@pytest.mark.parametrize("league, score, period, clock, expected", [
    ("NBA", (100, 97), 4, "2:10", CLOSE),
    ("NBA", (100, 97), 4, "42.1", CLOSE),
    ("NBA", (100, 94), 4, "2:10", ""),
    ("NBA", (100, 97), 4, "3:01", ""),
    ("NBA", (100, 97), 3, "0:30", ""),
    ("NBA", (100, 97), 4, "", ""),
    ("NBA", (100, 97), 4, "0.0", ""),           # over; FINAL has not arrived yet
    ("NBA", (100, 100), 4, "0.0", CLOSE),
    ("NBA", (110, 100), 5, "3:00", OVERTIME),
    ("NCAAM", (70, 68), 2, "1:00", CLOSE),
    ("NFL", (21, 13), 4, "5:00", CLOSE),
    ("NFL", (21, 12), 4, "1:00", ""),
    ("NHL", (2, 1), 3, "4:59", CLOSE),
    ("NHL", (3, 1), 3, "4:59", ""),
    ("MLB", (4, 3), 9, "", CLOSE),
    ("MLB", (4, 3), 8, "", ""),
])
def test_what_counts_as_close(league, score, period, clock, expected):
    assert drama(game(league, score=score, period=period, clock=clock)) == expected


def test_clock_formats():
    assert [clock_seconds(c) for c in ("4:12", "42.1", "0:00", "", "x", "a:10")] \
        == [252, 42.1, 0, None, None, None]


def test_close_game_is_said_once_then_once_for_overtime():
    watch, close = CloseWatch(), game()
    assert [e.label for e in watch.check(snapshot(close))] == [CLOSE]
    assert not watch.check(snapshot(replace(close, clock="1:50")))
    over = snapshot(replace(close, period=5, clock="5:00"))
    assert [e.label for e in watch.check(over)] == [OVERTIME]
    assert not watch.check(over)


def test_old_scores_and_a_fresh_goal_hold_the_close_alert_back():
    watch, close = CloseWatch(), game("NHL", score=(2, 1), period=3)
    assert not watch.check(snapshot(close, from_cache=True))
    assert not watch.check(snapshot(close, failing=True))
    assert not watch.check(snapshot(close, events=[ScoreEvent(close, "away", 1, "GOAL")]))
    assert watch.check(snapshot(close))


def many(n=20):
    """Enough NBA games for several pages; the last one is close late."""
    base = game(score=(90, 60))
    games = [replace(base, id=str(i), start=NOW + timedelta(minutes=i)) for i in range(n)]
    games[-1] = replace(games[-1], away_score=100, home_score=99)
    return games


def test_bar_turns_to_the_close_game():
    games = many()
    model = BarModel(Settings(leagues=["NBA"]))
    model.set_size(1280)
    bar = BarWidget(model)
    bar.show()
    snap = snapshot(*games, events=[ScoreEvent(games[-1], "", 0, CLOSE)])
    bar.apply_snapshot(snap)
    assert games[-1].key in model.visible_keys()
    assert model.alert_for(games[-1].key).label == CLOSE
    assert bar._flip_from is not None
    bar.hide()


def test_bar_does_not_turn_while_paused():
    games = many()
    model = BarModel(Settings(leagues=["NBA"]))
    model.set_size(1280)
    bar = BarWidget(model)
    bar.set_paused(True)
    bar.show()
    bar.apply_snapshot(snapshot(*games, events=[ScoreEvent(games[-1], "", 0, CLOSE)]))
    assert model.page == 0 and model.close_waiting() == games[-1].key
    bar.hide()


def test_close_alert_goes_when_the_game_ends():
    close = game()
    model = BarModel(Settings(leagues=["NBA"], score_alerts=False))
    model.apply(snapshot(close, events=[ScoreEvent(close, "", 0, CLOSE)]))
    assert model.tick_alerts() and model.alert_for(close.key)
    model.page_pixmap()
    model.apply(snapshot(replace(close, state=State.FINAL)))
    assert model.tick_alerts() and not model.alerts


# ------------------------------------------------------------- pins
def test_pin_order_limit_and_age():
    live = game(id="1")
    soon = replace(live, id="2", state=State.PRE, start=NOW + timedelta(hours=1))
    later = replace(live, id="3", state=State.PRE, start=NOW + timedelta(days=2))
    old = replace(live, id="4", state=State.FINAL, start=NOW - timedelta(days=2))
    fav = [f"NBA:{live.away.abbr}"]
    games = [old, later, soon, live]
    assert pin_games(games, fav, [], 3, now=NOW) == ["NBA:1", "NBA:2"]
    assert pin_games(games, [], ["NBA:3", "NBA:4"], 3, now=NOW) == ["NBA:3"]
    assert pin_games(games, fav, ["NBA:3"], 2, now=NOW) == ["NBA:1", "NBA:3"]
    assert pin_games(games, fav, [], 3, held=["NBA:2"], now=NOW) == ["NBA:2", "NBA:1"]
    assert pin_games(games, fav, [], 0, now=NOW) == pin_games(games, [], [], 3, now=NOW) == []


def pinned_model(width=1920, motion="pages", **settings):
    model = BarModel(Settings(leagues=["NFL", "NHL"], followed=["NHL:1001"], motion=motion,
                              **settings))
    model.set_size(width)
    model.apply(SNAP)
    return model


def test_pinned_game_shows_on_every_page_and_in_its_own_league():
    model = pinned_model()
    assert model.pinned == ["NHL:1001"]
    assert [p.league for p in model.pages if "NHL:1001" in p.keys] == ["NHL"]
    for page in range(len(model.pages)):
        model.page = page
        rects = model.cell_rects()
        assert rects[0][0] == "NHL:1001" and rects[0][1].left() == 22
        edges = [r for _, r in rects]
        assert all(a.right() <= b.left() for a, b in zip(edges, edges[1:]))
        assert edges[-1].right() <= model.width + 1
        model.page_pixmap()


def test_pins_leave_room_for_other_games():
    assert pinned_model(700).pinned == []
    assert len(pinned_model(1920, favourites=[
        f"NFL:{GAMES[f'NFL:100{i}'].away.abbr}" for i in range(1, 6)]).pinned) == 3
    assert pinned_model(1920, scale=1.6).current().keys


def test_pins_while_scrolling_stay_put_and_take_the_clicks():
    model = pinned_model(motion="scroll")
    bar = BarWidget(model)
    again = False
    for _ in range(40):
        model.scroll(137)
        rects = model.cell_rects()
        assert rects[0] == ("NHL:1001", rects[0][1]) and rects[0][1].left() == 22
        assert all(r.left() >= model.pin_width for _, r in rects[1:])
        again |= "NHL:1001" in [k for k, _ in rects[1:]]
    assert again                            # it also comes by with its league
    assert bar.key_at(QPointF(100, 20)) == "NHL:1001" and bar.key_at(QPointF(5, 20)) == ""
    model.page_pixmap()


def test_everything_pinned_is_not_an_empty_bar():
    only = game()
    model = BarModel(Settings(leagues=["NBA"], followed=[only.key]))
    model.set_size(1280)
    model.apply(snapshot(only))
    assert model.pinned == [only.key] and len(model.pages) == 1
    model.page_pixmap()
    model.next_page()
    assert model.visible_keys() == {only.key}


# ------------------------------------------------------------- settings
def test_followed_games_are_checked():
    good = [f"NFL:{i}" for i in range(30)]
    assert validate({"followed": good}).followed == good[-MAX_FOLLOWED:]
    assert validate({"followed": ["XXX:1", "NFL:", 4, "NFL:a/b", "NBA:7", "NBA:7"]}).followed \
        == ["NBA:7"]
    assert Settings().close_alerts and Settings().auto_open


# ------------------------------------------------------------- the whole app
@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOREBUG_HOME", str(tmp_path))
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    built = []

    def build(**settings):
        settings.setdefault("leagues", ["NBA", "NHL"])
        c = application.build(Settings(**settings), demo=True)
        c.persist = True
        built.append(c)
        c.bar.show()
        c.bar.place(QRect(0, 0, 1920, 1080))
        return c

    yield build
    for c in built:
        if c.dialog:
            c.dialog.close()
        c.menu.close()
        c.shutdown()


def test_score_bug_opens_when_my_team_starts(make):
    live = game()
    c = make(favourites=[f"NBA:{live.home.abbr}"])
    c.on_snapshot(snapshot(replace(live, state=State.PRE)))
    assert not c.bug.isVisible()
    c.on_snapshot(snapshot(live, from_cache=True))
    assert not c.bug.isVisible()
    c.on_snapshot(snapshot(live))
    assert c.bug.isVisible() and c.model.selected == {live.key}
    c.toggle_bug(live.key)                      # closed by the user: stays closed
    c.on_snapshot(snapshot(replace(live, clock="1:59")))
    assert not c.bug.isVisible()


def test_it_never_replaces_a_live_game_being_watched(make):
    live, *others = game(), *(replace(game(), id=str(70 + i)) for i in range(4))
    c = make(followed=[live.key], auto_open=True)
    c.on_snapshot(snapshot(replace(live, state=State.PRE), *others))
    for other in others:
        c.toggle_bug(other.key)
    c.on_snapshot(snapshot(live, *others))
    assert c.bugs.keys() == {g.key for g in others}


@pytest.mark.parametrize("how", ["hidden", "off", "stranger"])
def test_when_it_does_not_open(make, how):
    live = game()
    c = make(followed=[] if how == "stranger" else [live.key], auto_open=how != "off")
    if how == "hidden":
        c.set_hidden(True)
    c.on_snapshot(snapshot(live))
    assert not c.bug.isVisible()
    if how == "hidden":
        c.set_hidden(False)
        c.on_snapshot(snapshot(live))
        assert c.bug.isVisible()


def test_follow_from_the_menu(make, tmp_path):
    live = game()
    c = make()
    c.on_snapshot(snapshot(live, replace(live, id="77")))
    c.open_settings()
    rect = dict(c.model.cell_rects())[live.key]
    c._bar_menu(c.bar.mapToGlobal(rect.center().toPoint()))
    assert c.menu.follow.isVisible() and not c.menu.follow.isChecked()
    assert live.away.abbr in c.menu.follow.text()
    c.menu.follow.trigger()
    c.menu.close()
    assert c.settings.followed == [live.key] == c.model.pinned
    assert load(tmp_path / "settings.json").followed == [live.key]
    assert c.dialog.values().followed == [live.key]
    assert c.bug.key == live.key and c.bug.isVisible()
    c.menu.sync()                               # opened from the tray: no game
    assert not c.menu.follow.isVisible()
    c.show_menu(c.bar.pos(), live.key)
    assert c.menu.follow.isChecked()
    c.menu.follow.trigger()
    assert c.settings.followed == [] == c.model.pinned
    assert live.key in c.model.visible_keys()


def test_close_alert_setting(make):
    live = game()
    for on in (True, False):
        c = make(close_alerts=on)
        c.on_snapshot(snapshot(live))
        assert bool(c.model.alerts) is on
