"""The My teams card, players and scorers in the drawer, and the scoring animation."""
from __future__ import annotations

import os
import threading
import wave
from dataclasses import replace
from datetime import datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from scorebug import app as application
from scorebug import details, teams
from scorebug.demo import DemoFeed, demo_card, demo_details
from scorebug.lookup import Lookup
from scorebug.model import LeagueStatus, ScoreEvent, Snapshot, State, Team
from scorebug.scorers import FOR_ASSISTS, LONGEST, RETURNED, ScorerWatch, find_plays, story
from scorebug.settings import Settings, validate
from scorebug.teams import TeamCard
from scorebug.ui import myteams, paint, splash

NOW = datetime(2026, 12, 23, 23, 0, tzinfo=timezone.utc)
SNAP = DemoFeed(lambda s: None).snapshot()


@pytest.fixture(scope="module", autouse=True)
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    """No test may make a noise."""
    played = []
    monkeypatch.setattr(splash, "sound_horn", lambda: played.append(1))
    return played


@pytest.fixture
def controller():
    made = []

    def make(**kw):
        kw.setdefault("leagues", ["NFL", "NHL", "NBA", "MLB"])
        c = application.Controller(Settings(**kw), feed_factory=lambda *a: DemoFeed(lambda s: None),
                                   tray=False)
        c.persist = False
        c.bar.show()
        made.append(c)
        return c
    yield make
    for c in made:
        c.shutdown()


def game(league="NHL", state=State.LIVE, score=(2, 3), **kw):
    base = next(g for g in SNAP.games if g.league == league)
    kw.setdefault("start", datetime.now(timezone.utc) - timedelta(hours=1))
    return replace(base, state=state, away_score=score[0], home_score=score[1], **kw)


def snap(*games, events=()):
    now = datetime.now(timezone.utc)
    return Snapshot(tuple(games), tuple(LeagueStatus(k, now) for k in {g.league for g in games}),
                    tuple(events))


def key(g, side="home"):
    return f"{g.league}:{getattr(g, side).abbr}"


# ------------------------------------------------------------- the team card
def event(id_, date, state, away, home, scores=None, channel=""):
    def rival(abbr, side):
        out = {"homeAway": side, "team": {"id": abbr, "abbreviation": abbr, "name": abbr.title()}}
        if scores:
            out["score"] = {"value": float(scores[side == "home"]), "displayValue": "x"}
        return out
    kind = {"name": "STATUS_FINAL", "state": "post", "completed": True} if state == "post" \
        else {"name": "STATUS_SCHEDULED", "state": "pre"}
    return {"id": id_, "date": date, "competitions": [{
        "status": {"period": 3, "type": kind}, "competitors": [rival(away, "away"), rival(home, "home")],
        "broadcasts": [{"media": {"shortName": channel}, "market": {"type": "National"}}] if channel else []}]}


def server(pages, asked):
    def get(url, **query):
        name = url.rpartition("/")[2] + ("?" + query["season"] + "/" + query["seasontype"] if query else "")
        asked.append(name)
        return pages.get(name, {})
    return get


TB = {"id": "20", "abbreviation": "TB", "name": "Lightning", "color": "003e7e", "recordSummary": "20-12-5"}


def test_card_has_the_last_result_and_the_next_game():
    asked = []
    card = teams.fetch_card("NHL:TB", now=NOW, get=server({
        "schedule": {"team": TB, "requestedSeason": {"year": 2027, "type": 2}, "events": [
            event("1", "2026-12-20T00:00Z", "post", "TB", "BOS", (4, 1)),
            event("2", "2026-12-23T00:00Z", "post", "STL", "TB", (2, 1)),
            event("4", "2026-12-28T00:00Z", "pre", "TB", "CAR"),
            event("3", "2026-12-26T23:00Z", "pre", "TB", "FLA", channel="ESPN+")]},
        "TB": {"team": {**TB, "alternateColor": "ffffff"}}}, asked))
    assert (card.last.id, card.next.id, card.next.broadcast, card.record) == ("2", "3", "ESPN+", "20-12-5")
    assert card.team.color == "#003E7E" and card.team.alt_color == "#FFFFFF"
    assert asked == ["schedule", "TB"]
    assert myteams.result(card.last, "TB")[0] == "L" and myteams.rival(card.next, "TB") == "@ FLA"


def test_off_season_looks_back_and_finds_an_earlier_exhibition():
    raw = {**TB, "abbreviation": "TOR"}
    asked = []
    card = teams.fetch_card("MLB:TOR", "14", NOW, server({
        "schedule": {"team": raw, "requestedSeason": {"year": 2027, "type": 2}, "events": [
            event("9", "2027-03-25T17:35Z", "pre", "TOR", "NYY")]},
        "schedule?2026/2": {"events": [event("5", "2026-09-27T19:07Z", "post", "CIN", "TOR", (1, 5))]},
        "14": {"team": {**raw, "nextEvent": [event("7", "2027-02-19T18:05Z", "pre", "TOR", "PIT")]}},
    }, asked))
    assert (card.last.id, card.next.id) == ("5", "7")
    assert asked == ["schedule", "14", "schedule?2026/3", "schedule?2026/2"]


@pytest.mark.parametrize("page", [{}, {"team": {"abbreviation": "XYZ"}}, {"team": []}])
def test_the_wrong_team_is_refused(page):
    with pytest.raises(ValueError):
        teams.fetch_card("NHL:TB", now=NOW, get=lambda url, **q: page)


def test_the_bar_is_newer_than_the_schedule():
    live = game()
    mine = key(live)
    before = replace(live, state=State.PRE, away_score=None, home_score=None)
    card = TeamCard(mine, live.home, next=before)
    now = teams.with_scores(card, [live])
    assert now.live is live and now.next is None
    final = replace(live, state=State.FINAL, status="FINAL")
    after = teams.with_scores(card, [final])
    assert after.live is None and after.last is final and after.next is None
    assert teams.order_cards([TeamCard("NHL:AA"), now])[0] is now


def test_dates_and_results_in_words():
    ctx = paint.Ctx(today=datetime(2026, 12, 23).date())
    at = lambda *a: datetime(*a).astimezone()
    assert [myteams.when(d, ctx) for d in (at(2026, 12, 23, 19), at(2026, 12, 23, 13), at(2026, 12, 24, 1),
            at(2026, 12, 22, 19), at(2026, 12, 26, 18), at(2027, 1, 1, 12), None)] == [
        "TONIGHT", "TODAY", "TOMORROW", "YESTERDAY", "SAT", "JAN 1", ""]
    final = game(state=State.FINAL, score=(3, 3), status="FINAL/OT")
    assert myteams.result(final, final.home.abbr) == ("T", "3-3 OT")


def test_every_card_fits_its_room():
    cards = [demo_card(k) for k in ("NFL:DEN", "NHL:TOR", "MLB:TOR") if k.partition(":")[2]
             in {t.abbr for g in SNAP.games if g.league == k[:3] for t in (g.away, g.home)}]
    long = Team("1", "WWWWW", "Diamondbacks", "Arizona Diamondbacks", record="100-62-10")
    far = game(state=State.PRE, score=(None, None), status="", away=long, broadcast="Fanduel Sports Network",
               start=datetime.now(timezone.utc) + timedelta(days=40))
    cards += [TeamCard("NHL:WWWWW", long, "100-62-10", next=far,
                       last=replace(far, state=State.FINAL, away_score=128, home_score=130, status="FINAL/2OT")),
              TeamCard("WJC:CAN", problem="Shows a game from the day before it is played, while this league is on.")]
    ctx = paint.Ctx(checks=[])
    image = QImage(*myteams.card_size(len(cards), ctx), QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(image)
    myteams.paint_card(p, cards, ctx, busy=True)
    p.end()
    assert not [c for c in ctx.checks if c.elided]


def test_star_and_menu_open_the_card_and_it_fills_in(controller):
    live = game()
    c = controller(favourites=[key(live), "WJC:CAN"])
    asked = []
    c.team_fetch = lambda k, team_id: asked.append((k, team_id))
    c._lookup.ask = lambda k, work: (work(), True)[1]
    c.on_snapshot(snap(live))
    c.menu.teams_requested.emit()
    assert c.teams.isVisible() and asked == [(key(live), live.home.id)]
    assert c.teams.cards[0].live is not None and "day before" in c.teams.cards[1].problem
    c._on_answer(key(live), TeamCard(key(live), live.home, "9-9"))
    assert c.teams.cards[0].record == "9-9"
    c.toggle_teams()
    c.toggle_teams()
    assert len(asked) == 1                      # asked again only after a while
    c._on_answer(key(live), None)
    c.toggle_teams()
    c.toggle_teams()
    assert len(asked) == 2                      # but at once when it had failed
    opened = QPointF(60, c.model.ctx().u(myteams.HEAD + 20))
    assert c.teams._at(opened) == key(live)


# ------------------------------------------------------------- players and scorers
def summary(g):
    def play(side, number, clock, text, away, home, **kw):
        return {"team": {"id": getattr(g, side).id}, "period": {"number": number, "displayValue": kw.pop("p", "")},
                "clock": {"displayValue": clock}, "text": text, "awayScore": away, "homeScore": home, **kw}
    return play


def test_football_players_and_scorers():
    g = game("NFL")
    play = summary(g)
    d = details.parse_details({
        "leaders": [{"team": {"id": g.home.id}, "leaders": [
            {"name": "passingYards", "leaders": [{"displayValue": "9/15, 110 YDS", "athlete": {"shortName": "A. B"}}]},
            {"name": "rushingYards", "leaders": []}, {"name": "sacks", "leaders": [{"athlete": {}}]}, None]}],
        "scoringPlays": [play("away", 1, "2:04", "C. D 26 yd FG GOOD", 3, 0),
                         play("home", 2, "0:37", "E 11 Yd pass from F (G. Smack Kick)", 3, 7), {}, 5]}, g)
    assert d.home == (details.Leader("PASS", "A. B", "9/15, 110 YDS"),) and d.away == ()
    assert [(p.side, p.when, p.text, p.score) for p in d.scoring] == [
        ("home", "Q2 0:37", "E 11 Yd pass from F", "3-7"), ("away", "Q1 2:04", "C. D 26 yd FG GOOD", "3-0")]


def test_hockey_goals_assists_and_goalie():
    g = game("NHL")
    play = summary(g)
    who = lambda name, kind: {"athlete": {"shortName": name}, "type": kind}
    skater = lambda name, goals, assists: {"athlete": {"shortName": name}, "stats": [goals, assists]}
    d = details.parse_details({
        "boxscore": {"players": [{"team": {"id": g.away.id}, "statistics": [
            {"name": "forwards", "names": ["G", "A"], "athletes": [skater("A", "0", "1"), skater("B", "2", "1"), skater("C", "0", "0")]},
            {"name": "goalies", "names": ["SA", "SV"], "athletes": [skater("D", "30", "29")]}]}]},
        "plays": [play("away", 1, "7:04", "long text", 1, 0, scoringPlay=True,
                       participants=[who("B", "scorer"), who("A", "assister")]),
                  play("home", 1, "8:00", "shot", 1, 0, scoringPlay=False),
                  play("home", 5, "0:00", "attempt", 1, 1, scoringPlay=True, p="SO")]}, g)
    assert [(w.label, w.name, w.value) for w in d.away] == [
        ("PTS", "B", "2 G, 1 A"), ("PTS", "A", "0 G, 1 A"), ("SV", "D", "29 of 30")]
    assert [p.text for p in d.scoring] == ["B (A)"]


def test_baseball_and_strange_answers():
    g = game("MLB")
    row = lambda name, *s: {"athlete": {"shortName": name}, "stats": list(s)}
    d = details.parse_details({"boxscore": {"players": [{"team": {"id": g.home.id}, "statistics": [
        {"type": "batting", "names": ["H-AB", "H", "RBI", "HR"], "athletes": [row("A", "1-4", "1", "1", "0"), row("B", "2-3", "2", "2", "1"), row("C", "0-4", "0", "0", "0")]},
        {"type": "pitching", "names": ["IP", "K", "ER"], "athletes": [row("P", "6.0", "7", "2"), row("Q", "1.0", "1", "0")]}]}]}}, g)
    assert [(w.name, w.value) for w in d.home] == [("B", "2-3, HR, 2 RBI"), ("A", "1-4, RBI"), ("P", "6.0 IP, 7 K, 2 ER")]
    for odd in ({}, {"boxscore": 3, "plays": "x", "leaders": {}}, {"boxscore": {"players": [None, {"team": 1}]}}):
        for league in ("NFL", "NHL", "MLB", "NBA"):
            assert not details.parse_details(odd, game(league))


@pytest.mark.parametrize("league", ["NFL", "NHL", "MLB", "NBA"])
def test_drawer_grows_for_the_details_and_nothing_is_cut(league):
    g, ctx = game(league), paint.Ctx(checks=[])
    d = demo_details(g)
    plain, full = paint.bug_size(g, ctx, True), paint.bug_size(g, ctx, True, d)
    assert full[1] > plain[1] and paint.bug_size(g, ctx, False, d) == paint.bug_size(g, ctx, False)
    image = QImage(*full, QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(image)
    paint.paint_bug(p, g, ctx, True, details=d)
    p.end()
    assert not [c.text for c in ctx.checks if c.elided]


def test_details_are_asked_for_only_while_the_drawer_is_open(controller):
    c = controller()
    g = game()
    asked = []
    c.detail_fetch = lambda wanted: asked.append(wanted.key)
    c._lookup.ask = lambda k, work: (work(), True)[1]
    c.on_snapshot(snap(g))
    c.toggle_bug(g.key)
    assert asked == []
    c.bug.set_drawer(True)
    c.on_snapshot(snap(g))
    assert asked == [g.key]
    scored = replace(g, home_score=g.home_score + 1)
    c.on_snapshot(snap(scored))
    assert len(asked) == 2                      # a new score is worth asking about at once
    c._on_answer(("details", g.key), demo_details(g))
    assert c.bug.details
    c._on_answer(("details", "NHL:other"), None)
    assert c.bug.details
    c.toggle_bug(g.key)
    c.on_snapshot(snap(g))
    assert len(asked) == 2


# ------------------------------------------------------------- the scoring animation
def scored(g, side="home", label="GOAL"):
    return ScoreEvent(g, side, 1, label)


def test_my_games_cross_the_screen_and_others_stay_on_the_bug(controller, quiet):
    mine, other = [g for g in SNAP.games if g.league == "NHL"][:2]
    mine, other = (replace(g, state=State.LIVE, away_score=1, home_score=1) for g in (mine, other))
    c = controller(horn=True, favourites=[key(mine)], auto_open=False)
    c.on_snapshot(snap(mine, other))
    c.toggle_bug(other.key)
    c.on_snapshot(snap(mine, other, events=[scored(other)]))
    assert c.bug.splash is not None and c.splash.splash is None and not quiet
    c.on_snapshot(snap(mine, other, events=[scored(mine, "away")]))
    assert c.splash.isVisible() and not quiet           # the other team: colours, no horn
    c.splash.stop()
    c.on_snapshot(snap(mine, other, events=[scored(mine)]))
    assert c.splash.splash.event.side == "home" and quiet == [1]
    c.set_hidden(False)
    c.toggle_bug(other.key)
    assert c.bug.splash is None


def test_followed_game_counts_and_the_switches_work(controller, quiet):
    g = game()
    c = controller(followed=[g.key], auto_open=False)
    c.on_snapshot(snap(g, events=[scored(g)]))
    assert c.splash.splash is not None and not quiet    # followed, but nobody's team
    c.apply_settings(replace(c.settings, splash=False))
    assert c.splash.splash is None
    c.on_snapshot(snap(g, events=[scored(g)]))
    assert c.splash.splash is None
    c.apply_settings(replace(c.settings, splash=True, horn=False, favourites=[key(g)]))
    c.on_snapshot(snap(g, events=[scored(g), scored(g, "home", ""), ScoreEvent(g, "", 0, "CLOSE GAME")]))
    assert c.splash.splash is not None and not c.splash._queue and not quiet


def test_overlay_never_takes_input_and_goes_away(controller, quiet, monkeypatch):
    g = game()
    c = controller()
    c.preview_splash(True)
    flags = c.splash.windowFlags()
    assert flags & Qt.WindowType.WindowTransparentForInput and flags & Qt.WindowType.WindowDoesNotAcceptFocus
    assert quiet == [1] and c.splash.isVisible()
    for _ in range(9):
        c.splash.play(scored(g), c._bug_screen())
    assert len(c.splash._queue) == splash.WAITING
    c.splash._queue.clear()
    clock = splash.time.monotonic() + splash.SCREEN_SECONDS
    monkeypatch.setattr(splash.time, "monotonic", lambda: clock)
    c.splash._tick()
    assert not c.splash.isVisible() and not c.splash._timer.isActive()


@pytest.mark.parametrize("size", [(500, 96, 3), (1366, 154, 5), (3840, 300, 5)])
def test_every_moment_can_be_drawn_and_words_fit(size):
    w, h, seconds = size
    lines = "", "W. Longsurname-Smith Jr. 38 Yd pass from M. Anotherlongname", \
        "A. Toropchenko   •   ASSISTS  A. Vasilevskiy, A. Kaskimaki"
    for g, line in [(g, line) for g in SNAP.games for line in lines
                    if g.league in ("NFL", "MLB") and g.home_score is not None]:
        ctx = paint.Ctx(checks=[])
        s = splash.Splash(scored(g, "home", "TOUCHDOWN"), w, h, ctx, seconds,
                          line if seconds > 3 else "")
        assert not [c.text for c in ctx.checks if c.elided]
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)

    def middle(t):
        image.fill(0)
        p = QPainter(image)
        s.paint(p, t)
        p.end()
        return image.pixelColor(w // 2, h // 8).alpha()
    assert [middle(t) for t in (0, seconds / 2, seconds)] == [0, 255, 0]


def test_horn_is_a_short_quiet_sound_file():
    with wave.open(str(splash.HORN)) as f:
        assert 1 < f.getnframes() / f.getframerate() < 3
        data = memoryview(f.readframes(f.getnframes())).cast("h")
    assert 3000 < max(data) < 14000 and data[0] == 0


# ------------------------------------------------------------- waiting for the scorer
def posted(*plays):
    return details.Details(scoring=tuple(details.ScoringPlay(*p) for p in plays))


def test_the_right_play_is_found():
    g = game("NFL", score=(3, 13))
    touchdown = ScoreEvent(g, "home", 6, "TOUCHDOWN")
    older = ("home", "Q1 5:00", "old", "3-7")
    assert not find_plays(touchdown, posted(older))
    assert not find_plays(touchdown, posted(("away", "Q2 1:00", "x", "3-13")))
    for total in ("3-13", "3-14", "3-15"):          # with or without the kick
        (play,) = find_plays(touchdown, posted(("home", "Q2 1:00", "new", total), older))
        assert play.text == "new"
    goal = ScoreEvent(game(score=(2, 3)), "home", 1, "GOAL")
    assert not find_plays(goal, posted(("home", "P3 1:00", "later", "2-4")))


def test_two_goals_between_updates_name_both_scorers():
    both = ScoreEvent(game(score=(2, 3)), "home", 2, "2 GOALS")
    first, second = ("home", "P3 1:00", "A (B, C)", "2-2"), ("home", "P3 2:00", "D", "2-3")
    assert not find_plays(both, posted(second))                 # one is not posted yet
    plays = find_plays(both, posted(second, first))
    assert story(plays, "hockey") == "A   •   D" and story([], "hockey") == ""


def test_waits_for_assists_but_never_for_ever():
    now, shown = [0.0], []
    watch = ScorerWatch(lambda e, line: shown.append(line), clock=lambda: now[0])
    g = game(score=(2, 3))
    goal = ScoreEvent(g, "home", 1, "GOAL")
    watch.hold(goal)
    watch.learn(g.key, posted(("home", "P3 1:00", "A", "2-3")))
    now[0] = FOR_ASSISTS - 1
    watch.tick()
    assert not shown
    watch.learn(g.key, posted(("home", "P3 1:00", "A (B, C)", "2-3")))
    assert shown == ["A   •   ASSISTS  B, C"] and not watch.held
    now[0] += 30            # the feed took it back and returned it, as seen live
    watch.hold(goal)
    watch.learn(g.key, posted(("home", "P3 1:00", "A (B)", "2-3")))
    assert len(shown) == 1 and not watch.held
    watch.hold(goal)        # called back, and someone else scored
    watch.learn(g.key, posted(("home", "P3 0:40", "D (B)", "2-3")))
    assert shown.pop() == "D   •   ASSISTS  B"
    now[0] += RETURNED
    watch.hold(goal)
    watch.learn(g.key, posted(("home", "P3 1:00", "A", "2-3")))
    now[0] += FOR_ASSISTS
    watch.tick()
    assert shown[1:] == ["A"]                       # nobody assisted
    watch.hold(goal)
    now[0] += LONGEST
    watch.tick()
    assert shown[2:] == [""]                        # nothing heard: shown all the same


def test_a_score_is_held_until_its_details_arrive(controller, quiet):
    g = game(score=(2, 3))
    c = controller(horn=True, favourites=[key(g)], auto_open=False)
    asked = []
    c.detail_fetch = lambda wanted: asked.append(wanted.key)
    c._lookup.ask = lambda k, work: (work(), True)[1]
    c.on_snapshot(snap(g, events=[scored(g)]))
    c.toggle_bug(g.key)
    assert c.bug.splash is None
    c.on_snapshot(snap(g, events=[scored(g)]))
    assert c.bug.splash is not None                 # the flash comes at once
    c._scorers.held.pop()
    asked = asked[:1]
    assert asked == [g.key] and c.splash.splash is None and c._scorer_timer.isActive()
    c._on_answer(("details", g.key), posted(("home", "P3 1:00", "A (B)", "2-3")))
    assert c.splash.splash.line == "A   •   ASSISTS  B" and quiet == [1]
    c._ask_scorers()
    assert not c._scorer_timer.isActive() and len(asked) == 1


def test_a_scarce_source_is_asked_little_about_a_goal(controller, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(application.time, "monotonic", lambda: now[0])
    g = replace(game("NHL", score=(2, 3)), league="WJC")
    c = controller(leagues=["WJC"], favourites=[f"WJC:{g.home.abbr}"], auto_open=False)
    c._scorers.clock = lambda: now[0]
    asked = []
    c.detail_fetch = lambda wanted: asked.append(now[0])
    c._lookup.ask = lambda k, work: (work(), True)[1]
    c.on_snapshot(snap(g, events=[scored(g)]))
    for _ in range(14):                             # nobody knows who scored
        now[0] += 5
        c._ask_scorers()
    assert asked == [1000, 1025, 1050] and c.splash.splash.line == ""
    c.splash.stop()
    more = replace(g, home_score=4)
    c.on_snapshot(snap(more, events=[scored(more)]))
    c._on_answer(("details", g.key), posted(("home", "P3 1'", "A", "2-4")))
    for _ in range(4):
        now[0] += 5
        c._ask_scorers()
    assert len(asked) == 4 and c.splash.splash.line == "A"      # the name is enough


def test_waking_up_fetches_at_once(controller, monkeypatch):
    c = controller()
    calls = []
    c.feed.catch_up = lambda: calls.append(1)
    c.housekeeping()
    assert not calls
    c._checked -= 3600                              # the wall clock moved on without us
    c.housekeeping()
    c.housekeeping()
    assert calls == [1]
    reach = application.QNetworkInformation.Reachability
    c._network_changed(reach.Disconnected)
    c._network_changed(reach.Online)
    assert calls == [1, 1]


def test_a_goal_called_back_is_never_shown(controller, quiet):
    g = game(score=(2, 3))
    c = controller(favourites=[key(g)], auto_open=False)
    c.detail_fetch = lambda wanted: None
    c._lookup.ask = lambda k, work: True
    c.on_snapshot(snap(g, events=[scored(g)]))
    back = replace(g, home_score=2)
    c.on_snapshot(snap(back))
    assert not c._scorers.held and not quiet
    c._show_score(scored(g), "A")                   # and one on screen goes away
    c.on_snapshot(snap(back))
    assert c.splash.splash is None
    c.on_snapshot(snap(g, events=[scored(g)]))
    c.apply_settings(replace(c.settings, splash=False))
    assert not c._scorers.held


# ------------------------------------------------------------- the rest
def test_new_settings_are_checked_and_kept():
    assert (Settings().splash, Settings().horn) == (True, False)
    kept = validate({"splash": False, "horn": "yes"})
    assert (kept.splash, kept.horn) == (False, False)


def test_lookup_asks_once_and_survives_a_failure():
    answers, done, hold = [], threading.Event(), threading.Event()
    look = Lookup(lambda k, v: (answers.append((k, v)), len(answers) == 2 and done.set()))
    assert look.ask("a", lambda: hold.wait(5) and 1)
    assert not look.ask("a", lambda: 2) and look.is_busy("a")
    assert look.ask("b", lambda: 1 / 0)
    hold.set()
    assert done.wait(5) and sorted(answers, key=str) == [("a", True and 1), ("b", None)]
    look.close()
    assert not look.ask("c", lambda: 3)
