"""The display: painting fits, paging is stable, windows behave."""
from __future__ import annotations

import os
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from scorebug.demo import DemoFeed
from scorebug.leagues import LEAGUES
from scorebug.model import LeagueStatus, ScoreEvent, Snapshot, State
from scorebug.settings import Settings
from scorebug.ui import paint, theme
from scorebug.ui.bar import BarModel, BarWidget, delayed_leagues, empty_message
from scorebug.ui.bug import BugWidget, clamp_position


@pytest.fixture(scope="session")
def app():
    application = QApplication.instance() or QApplication([])
    theme.load_fonts()
    return application


@pytest.fixture
def snap():
    return DemoFeed(lambda s: None).snapshot()


def model(snapshot, width=1920, **settings) -> BarModel:
    settings.setdefault("leagues", list(LEAGUES))
    m = BarModel(Settings(**settings))
    m.set_size(width, 1.0)
    m.apply(snapshot)
    return m


def draw(width, height, fn):
    image = QImage(max(1, width), max(1, height), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.black)
    p = QPainter(image)
    fn(p)
    p.end()
    return image


def test_fonts_are_the_bundled_ones(app):
    assert theme.font("bold", 20).family().startswith("Barlow Condensed")


WIDEST_START = datetime(2026, 12, 23, 0, 59).astimezone()       # "WED 12:59 AM"


@pytest.mark.parametrize("scale", [0.8, 1.0, 1.6])
def test_every_demo_state_fits_its_slots(app, snap, scale):
    from PySide6.QtCore import QRectF
    checks: list[paint.TextCheck] = []
    games = list(snap.games)
    # the widest things the feed can say
    wide = games[0]
    games.append(replace(wide, state=State.PRE, status="", away_score=None, home_score=None,
                         start=WIDEST_START,
                         odds="BUF -13.5  O/U 228.5", away=replace(wide.away, record="20-13-10")))
    games.append(replace(wide, situation=replace(wide.situation, down_distance="4th & Goal",
                                                 ball_on="WASH 48", red_zone=True)))
    for show_odds, delayed in ((False, frozenset()), (True, frozenset(LEAGUES))):
        for game in games:
            ctx = paint.Ctx(s=scale, show_odds=show_odds, delayed=delayed, checks=checks,
                            today=date(2026, 12, 22) if game.start == WIDEST_START else None)
            w, h = round(ctx.u(paint.CELL_W)), round(ctx.u(paint.BAR_H))
            draw(w, h, lambda p: paint.paint_cell(p, QRectF(0, 0, w, h), game, ctx))
            for drawer in (False, True):
                bw, bh = paint.bug_size(game, ctx, drawer)
                draw(bw, bh, lambda p: paint.paint_bug(p, game, ctx, drawer, True))
            for label in ("TOUCHDOWN", "FIELD GOAL", "3 RUNS SCORE", ""):
                if game.state is State.LIVE:
                    event = ScoreEvent(game, "home", 3, label)
                    draw(w, h, lambda p: paint.paint_alert(p, QRectF(0, 0, w, h), event, ctx))
                    bw, bh = paint.bug_size(game, ctx, False)
                    draw(bw, bh, lambda p: paint.paint_bug(p, game, ctx, alert=event))
    assert len(checks) > 2000
    bad = [c for c in checks if c.width > c.slot + 0.5 or c.elided or c.shrink < 0.74]
    assert not bad, sorted({(c.text, round(c.slot), round(c.shrink, 2)) for c in bad})[:12]


def test_digits_have_fixed_slots(app):
    font = theme.font("bold", 40)
    assert paint.text_width("11", font) == pytest.approx(paint.text_width("88", font))


def test_text_contrast_on_team_colours(snap):
    colours = {c for g in snap.games for t in (g.away, g.home) for c in (t.color, t.alt_color)}
    colours |= {"#FFFFFF", "#000000", "#FFFF00", "#FF8200", "#777777", "#7BAFD4"}
    for colour in colours:
        bg, fg = theme.text_on(colour)
        assert theme.contrast(bg, fg) >= 4.5, colour
    assert theme.contrast("#000000", "#FFFFFF") == pytest.approx(21)
    assert theme.text_on("#00338D")[0] == QColor("#00338D")    # untouched when it already works


def test_alike_colours_use_the_away_alternate():
    away, home = theme.matchup_colors("#002A5C", "#69BE28", "#002D62")
    assert away == "#69BE28" and home == "#002D62"
    away, home = theme.matchup_colors("#000000", "#000000", "#000000")
    assert theme.distance(theme.text_on(away)[0], theme.text_on(home)[0]) >= theme.TOO_ALIKE


@pytest.mark.parametrize("logo, ground", [("#000000", "#000000"), ("#FFFFFF", "#FFFFFF"),
                                          ("#FFC72C", "#FFC72C"), ("#0B1C3A", "#0E1318")])
def test_logo_stays_visible_on_its_own_colour(app, tmp_path, logo, ground):
    from PySide6.QtCore import QRectF
    path = tmp_path / "logo.png"
    source = QImage(100, 100, QImage.Format.Format_ARGB32)
    source.fill(QColor(logo))
    source.save(str(path))

    class Store:
        def get(self, url):
            return path

    team = replace(DemoFeed(lambda s: None).snapshot().games[0].away, logo_url="x")
    ctx = paint.Ctx(logos=paint.LogoCache(Store()))
    image = QImage(48, 48, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(ground))
    p = QPainter(image)
    paint.draw_logo(p, QRectF(0, 0, 48, 48), team, QColor(ground), ctx)
    p.end()
    rim = image.pixelColor(24, 2)                 # the disc behind the logo
    assert theme.contrast(rim, logo) > 3


def test_pages_are_per_league_and_even(app, snap):
    m = model(snap)
    assert [p.league for p in m.pages] == sorted((p.league for p in m.pages),
                                                  key=list(LEAGUES).index)
    for page in m.pages:
        assert {m.games[k].league for k in page.keys} == {page.league}
        assert page.cell_w <= 1.35 * paint.CELL_W
    shown = [k for p in m.pages for k in p.keys]
    assert sorted(shown) == sorted(g.key for g in snap.games)
    nfl = [p for p in m.pages if p.league == "NFL"]
    assert len(nfl) == 2 and nfl[0].cell_w == nfl[1].cell_w    # no stretched last page


def test_update_keeps_page_and_updates_in_place(app, snap):
    m = model(snap)
    m.next_page(3)
    page, keys = m.page, m.current().keys
    m.render_count = m.renders
    draw(1920, 56, m.render)
    painted = m.renders
    changed = tuple(replace(g, away_score=(g.away_score or 0) + 7) if g.key == keys[0] else g
                    for g in snap.games)
    m.apply(Snapshot(changed, snap.leagues))
    assert (m.page, m.current().keys) == (page, keys)
    draw(1920, 56, m.render)
    assert m.renders == painted + 1                # only the changed cell is repainted


def test_update_keeps_scroll_offset(app, snap):
    m = model(snap, motion="scroll")
    m.scroll(1234.5)
    changed = tuple(replace(g, clock="0:01", status="Q4 0:01") if g.key == "NFL:1001" else g
                    for g in snap.games)
    m.apply(Snapshot(changed, snap.leagues))
    assert m.offset == pytest.approx(1234.5)
    # a game leaving the feed moves nothing that is already on screen
    seen = [(i.key, x) for i, x in m._belt_positions()]
    m.apply(Snapshot(tuple(g for g in changed if g.key != seen[1][0]), snap.leagues))
    assert [(i.key, x) for i, x in m._belt_positions()] == seen
    draw(1920, 56, m.render)


def test_scroll_belt_fills_a_wide_screen_with_one_game(app, snap):
    one = Snapshot(snap.games[:1], snap.leagues)
    m = model(one, width=3840, motion="scroll")
    xs = sorted((x, item.w) for item, x in m._belt_positions())
    assert xs[0][0] <= 0 and xs[-1][0] + xs[-1][1] >= 3840
    for (x, w), (following, _) in zip(xs, xs[1:]):
        assert following == pytest.approx(x + w)


def test_data_waits_for_a_page_flip(app, snap):
    widget = BarWidget(model(snap))
    widget.model.set_size(1920, 1.0)
    widget.flip(1)
    changed = tuple(replace(g, away_score=99) if g.away_score is not None else g
                    for g in snap.games)
    widget.apply_snapshot(Snapshot(changed, snap.leagues))
    assert widget.model.games["NFL:1001"].away_score == 24
    widget._end_flip()
    assert widget.model.games["NFL:1001"].away_score == 99
    widget.deleteLater()


@pytest.mark.parametrize("edge", ["bottom", "top"])
def test_bar_stays_inside_the_free_area(app, snap, edge):
    widget = BarWidget(model(snap, edge=edge, scale=1.4))
    for area in (QRect(0, 0, 1920, 1032), QRect(-1280, 40, 1280, 984)):
        widget.place(area)
        assert area.contains(widget.geometry())
        assert widget.height() == round(56 * 1.4)
    widget.show()
    assert widget.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert widget.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    widget.hide()
    assert not widget._anim.isActive() and not widget._page_timer.isActive()
    widget.deleteLater()


def test_only_needed_timers_run(app, snap):
    widget = BarWidget(model(snap))
    widget.show()
    assert widget._page_timer.isActive() and not widget._anim.isActive()
    widget.set_paused(True)
    assert not widget._page_timer.isActive()
    widget.set_paused(False)
    widget.apply_snapshot(Snapshot(snap.games[:2], snap.leagues))
    assert not widget._page_timer.isActive() and not widget._anim.isActive()
    widget.hide()
    widget.deleteLater()


def test_score_alert_follows_the_setting(app, snap):
    event = ScoreEvent(snap.games[0], "away", 7, "TOUCHDOWN")
    clock = [100.0]
    for enabled in (True, False):
        m = BarModel(Settings(leagues=["NFL"], score_alerts=enabled), clock=lambda: clock[0])
        m.set_size(1920)
        m.apply(Snapshot(snap.games, snap.leagues, (event,)))
        m.tick_alerts()
        assert (m.alert_for("NFL:1001") is not None) == enabled
        clock[0] += 4.1
        m.tick_alerts()
        assert m.alert_for("NFL:1001") is None


def test_delayed_and_empty_messages(snap):
    now = datetime.now(timezone.utc)
    old = now - timedelta(minutes=4)
    stale = Snapshot(snap.games, (LeagueStatus("NFL", old), LeagueStatus("NHL", now),
                                  LeagueStatus("NBA", now, True)))
    assert delayed_leagues(stale, now) == {"NFL"}
    saved = Snapshot(snap.games, (LeagueStatus("NFL", now, from_cache=True),))
    assert not delayed_leagues(saved, now)
    leagues = ["NFL", "NHL"]
    assert empty_message(None, leagues, "today") == ("Loading scores…", False)
    loading = Snapshot((), (LeagueStatus("NFL"),))
    assert empty_message(loading, leagues, "today") == ("Loading scores…", False)
    down = Snapshot((), (LeagueStatus("NFL", None, True),))
    assert empty_message(down, leagues, "today")[0] == "Can't reach the score feed, retrying"
    quiet = Snapshot((), (LeagueStatus("NFL", now), LeagueStatus("NHL", now)))
    assert empty_message(quiet, leagues, "today") == ("No NFL, NHL games today", False)


def test_start_times_say_the_day(snap):
    game = next(g for g in snap.games if g.key == "NFL:1008")
    ctx = paint.Ctx()
    assert paint.start_time(game, ctx) == "4:25 PM"
    assert paint.start_time(game, paint.Ctx(use_24h=True)) == "16:25"
    later = replace(game, start=game.start + timedelta(days=1))
    day = later.start.astimezone().strftime("%a").upper()
    assert paint.start_time(later, ctx) == f"{day} 4:25 PM"
    assert paint.start_time(replace(later, status="TBD"), ctx) == f"{day} TBD"
    old = replace(game, state=State.FINAL, status="FINAL", start=game.start - timedelta(days=3))
    assert paint.final_words(old, ctx)[0].startswith("FINAL ")


def test_bug_keeps_a_vanished_game_and_stays_on_screen(app, snap):
    areas = [QRect(0, 0, 1920, 1032)]
    bug = BugWidget(paint.Ctx, lambda: areas, QPoint(5000, 5000))
    bug.show_game(snap.games[0])
    assert areas[0].contains(bug.geometry())
    bug.set_drawer(True)
    assert areas[0].contains(bug.geometry())
    bug.apply_snapshot(Snapshot((), snap.leagues))
    assert bug.game == snap.games[0]
    bug.hide()
    bug.deleteLater()


def test_clamp_picks_the_screen_holding_most_of_the_window():
    areas = [QRect(0, 0, 1920, 1032), QRect(1920, 0, 1280, 1000)]
    assert clamp_position(QPoint(2500, 990), 480, 96, areas) == QPoint(2500, 904)
    assert clamp_position(QPoint(-900, -900), 480, 96, areas) == QPoint(0, 0)


@pytest.fixture
def controller(app, tmp_path, monkeypatch):
    monkeypatch.setenv("SCOREBUG_HOME", str(tmp_path))
    from scorebug import app as application
    c = application.build(Settings(leagues=["NFL", "NHL"]), demo=True, tray=False)
    c.persist = True
    yield c
    if c.dialog:
        c.dialog.close()
    c.shutdown()


def test_settings_dialog_round_trip(app, snap):
    from scorebug.ui.settings_dialog import SettingsDialog
    start = Settings(leagues=["NHL", "NFL"], favourites=["NFL:BUF", "NBA:XYZ"], motion="scroll",
                     edge="top", scale=1.3, page_seconds=11, scroll_speed=4, show_odds=True,
                     score_alerts=False, use_24h=True, reserve_space=False,
                     close_alerts=False, auto_open=False, followed=["NFL:1001"], day="tomorrow", bug_pos=[5, 6])
    dialog = SettingsDialog(start, snap.games)
    assert dialog.values() == start
    dialog.search.setText("nhl:tor")
    dialog.add_typed()
    dialog.leagues.setCurrentRow(1)
    dialog.move_league(-1)
    out = dialog.values()
    assert "NHL:TOR" in out.favourites and out.leagues == ["NFL", "NHL"]
    dialog.close()


def test_one_settings_window_and_apply_takes_effect(controller, snap, tmp_path):
    controller.on_snapshot(snap)
    controller.open_settings()
    first = controller.dialog
    controller.open_settings()
    assert controller.dialog is first
    first.scale.setCurrentIndex(first.scale.findData(1.6))
    first.apply()
    assert controller.settings.scale == 1.6 and controller.model.height == 90
    assert controller.bar.height() == 90
    assert (tmp_path / "settings.json").exists()
    first.reject()
    assert controller.dialog is None


def test_clicking_a_game_opens_and_closes_its_bug(controller, snap):
    controller.on_snapshot(snap)
    controller.toggle_bug("NFL:1001")
    assert controller.bug.isVisible() and controller.model.selected == {"NFL:1001"}
    controller.toggle_bug("NFL:1001")
    assert not controller.bug.isVisible() and not controller.model.selected


def test_second_start_reaches_the_first(app, controller):
    from scorebug import app as application
    name = application.server_name()
    controller.listen(name)
    controller.set_hidden(False)
    assert application.signal_running(name)


def test_day_setting_becomes_a_date():
    from datetime import date
    from scorebug.app import day_value
    today = date(2026, 12, 31)
    assert day_value("today", today) is None
    assert day_value("tomorrow", today) == date(2027, 1, 1)
    assert day_value("yesterday", today) == date(2026, 12, 30)


@pytest.mark.parametrize("speed", [1, 3, 5])
def test_scrolling_moves_in_even_whole_pixel_steps(app, snap, speed):
    m = model(snap, motion="scroll", scroll_speed=speed, scale=1.3)
    m.set_size(1920, 1.5)
    step = m.scroll_step() * 1.5
    assert step >= 1 and step == pytest.approx(round(step))


def test_scrolling_follows_the_clock_not_the_tick_count(app, snap):
    from scorebug.ui.bar import SCROLL_FRAME_MS
    widget = BarWidget(model(snap, motion="scroll"))
    widget.model.set_size(1920, 1.0)
    now = [0]
    widget._elapsed = type("Clock", (), {"nsecsElapsed": lambda self: now[0],
                                         "restart": lambda self: None})()
    step = widget.model.scroll_step()
    for tick_ms, moved in ((34, 1), (65, 2), (80, 2), (132, 4), (5000, 7)):
        now[0] = tick_ms * 1_000_000
        widget._frame()
        assert widget.model.offset == pytest.approx(moved * step), tick_ms
    assert SCROLL_FRAME_MS == 33
    widget.deleteLater()


# ------------------------------------------------------------ review findings
def _with(snapshot, key, **changes):
    games = tuple(replace(g, **changes) if g.key == key else g for g in snapshot.games)
    return Snapshot(games, snapshot.leagues)


def _finals_then_one_to_start(snap):
    """A one-page league: a final in front of a game that has not started."""
    final = next(g for g in snap.games if g.key == "NHL:1004")
    later = next(g for g in snap.games if g.key == "NHL:1006")
    later = replace(later, state=State.FINAL, status="FINAL", away_score=1, home_score=0,
                    start=final.start + timedelta(hours=1))
    return Snapshot((final, later), snap.leagues), later.key


def test_single_page_is_sorted_again_when_the_page_timer_fires(app, snap):
    start, key = _finals_then_one_to_start(snap)
    widget = BarWidget(model(start, leagues=["NHL"]))
    widget.model.set_size(1920, 1.0)
    widget.show()
    assert widget.model.current().keys[1] == key and not widget._page_timer.isActive()
    widget.apply_snapshot(_with(start, key, state=State.LIVE, status="P1 9:00"))
    assert widget.model.current().keys[1] == key          # nothing moves on new data
    assert widget._page_timer.isActive()
    widget._page_timer.timeout.emit()
    assert widget._flip_from is not None and widget.model.current().keys[0] == key
    widget._end_flip()
    widget._sync_timers()
    assert not widget._page_timer.isActive()
    widget.hide()
    widget.deleteLater()


def test_delayed_needs_old_data_and_a_live_game(snap):
    now = datetime.now(timezone.utc)
    failing = Snapshot(snap.games, (LeagueStatus("NFL", now, True),))
    assert not delayed_leagues(failing, now)
    bug = BugWidget(paint.Ctx, lambda: [QRect(0, 0, 1920, 1032)])
    bug.show_game(snap.games[0])
    bug.apply_snapshot(failing)
    assert not bug.delayed
    bug.apply_snapshot(Snapshot(snap.games, (LeagueStatus("NFL", now - timedelta(minutes=4),
                                                          True, True),)))
    assert bug.delayed == {"NFL"}
    bug.dismiss()
    bug.deleteLater()


def test_bug_for_a_game_the_feed_dropped_is_marked_then_closed(app, snap):
    now = datetime.now(timezone.utc)
    bug = BugWidget(paint.Ctx, lambda: [QRect(0, 0, 1920, 1032)])
    closed = []
    bug.closed.connect(lambda: closed.append(True))
    bug.show_game(snap.games[0])
    without = snap.games[1:]
    # an old or failing league says nothing about the game
    bug.apply_snapshot(Snapshot(without, (LeagueStatus("NFL", None, True),)))
    assert not bug.delayed and not bug._gone_timer.isActive()
    bug.apply_snapshot(Snapshot(without, (LeagueStatus("NFL", now),)))
    assert bug.delayed == {"NFL"} and bug._gone_timer.isActive()
    assert bug._gone_timer.interval() == 180_000 and bug.isVisible()
    bug.apply_snapshot(snap)                                  # it came back
    assert not bug.delayed and not bug._gone_timer.isActive()
    bug.apply_snapshot(Snapshot(without, (LeagueStatus("NFL", now),)))
    bug._gone_timer.timeout.emit()
    assert closed and bug.game is None and not bug.isVisible()
    bug.deleteLater()


def test_unreadable_logo_is_rejected_and_badged(app, snap, tmp_path):
    from PySide6.QtCore import QRectF
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"\x89PNG\r\n\x1a\nnot really")
    rejected = []

    class Store:
        def get(self, url):
            return None if url in rejected else bad

        def reject(self, url):
            rejected.append(url)

    team = replace(snap.games[0].away, logo_url="u")
    ctx = paint.Ctx(logos=paint.LogoCache(Store()))
    plain = paint.Ctx()
    got = draw(48, 48, lambda p: paint.draw_logo(p, QRectF(0, 0, 48, 48), team,
                                                 QColor("#000000"), ctx))
    badge = draw(48, 48, lambda p: paint.draw_logo(p, QRectF(0, 0, 48, 48), team,
                                                   QColor("#000000"), plain))
    assert rejected == ["u"] and got == badge


def test_new_order_reaches_the_scrolling_strip_only_from_off_screen(app, snap):
    m = model(snap, motion="scroll", leagues=["NHL"])
    keys = [g.key for g in snap.games if g.league == "NHL"]
    promoted = _with(snap, "NHL:1007", state=State.LIVE, status="P1 1:00", away_score=0,
                     home_score=0)
    m.apply(promoted)
    before = {}
    for _ in range(int(m.belt_width * 3 / 40)):          # three turns of the belt
        now = {round(x + m.offset): item.key for item, x in m._belt_positions()}
        for place, key in now.items():
            assert before.setdefault(place, key) == key     # nothing ever swaps places
        m.scroll(40)
    assert m.order["NHL"][0] in keys and m.order["NHL"].index("NHL:1007") < 4


def test_pages_keep_their_places_when_games_come_and_go(app, snap):
    nfl = [g for g in snap.games if g.league == "NFL"]
    start = Snapshot(tuple(nfl[1:]), snap.leagues)
    m = model(start, leagues=["NFL"])
    before = m.cell_rects()
    newcomer = replace(nfl[0], id="9999")                 # live: sorts first
    m.apply(Snapshot((newcomer, *nfl[1:]), snap.leagues))
    assert m.cell_rects() == before and m.pages[-1].keys[-1] == "NFL:9999"
    gone = before[2][0]
    m.apply(Snapshot(tuple(g for g in m.snapshot.games if g.key != gone), snap.leagues))
    after = m.cell_rects()
    assert after[:2] == before[:2] and after[2][0] == before[3][0]
    # a game leaving an earlier page does not slide the visible one
    m.next_page(1)
    shown = m.cell_rects()
    m.apply(Snapshot(tuple(g for g in m.snapshot.games if g.key != before[0][0]), snap.leagues))
    assert m.cell_rects()[:len(shown)] == shown[:len(m.cell_rects())]
    assert m.cell_rects()[0] == shown[0]
    m.next_page(1)                                        # the turn sorts
    assert m.current().keys[0] == "NFL:9999" or "NFL:9999" in m.current().keys[:4]


def test_clicks_wait_for_a_page_flip(app, snap):
    from PySide6.QtTest import QTest
    widget = BarWidget(model(snap))
    widget.model.set_size(1920, 1.0)
    widget.resize(1920, 56)
    clicked = []
    widget.game_clicked.connect(clicked.append)
    widget.flip(1)
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(200, 20))
    assert not clicked
    widget._end_flip()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(200, 20))
    assert clicked == [widget.model.current().keys[0]]
    widget.deleteLater()


def test_alert_is_dropped_when_the_score_is_taken_back(app, snap):
    game = snap.games[0]
    event = ScoreEvent(game, "away", 7, "TOUCHDOWN")
    m = model(Snapshot(snap.games, snap.leagues, (event,)), leagues=["NFL"])
    m.tick_alerts()
    assert m.alert_for(game.key)
    m.apply(_with(snap, game.key, away_score=game.away_score - 7))
    assert not m.alert_for(game.key)
    bug = BugWidget(paint.Ctx, lambda: [QRect(0, 0, 1920, 1032)])
    bug.show_game(game)
    bug.apply_snapshot(Snapshot(snap.games, snap.leagues, (event,)))
    assert bug.alert
    bug.apply_snapshot(_with(snap, game.key, away_score=game.away_score - 7))
    assert bug.alert is None
    bug.dismiss()


def test_alert_score_line_is_the_current_score(app, snap):
    from PySide6.QtCore import QRectF
    game = snap.games[0]
    checks = []
    ctx = paint.Ctx(checks=checks)
    draw(226, 56, lambda p: paint.paint_alert(p, QRectF(0, 0, 226, 56),
                                              ScoreEvent(game, "away", 7, "TOUCHDOWN"), ctx,
                                              replace(game, home_score=20)))
    assert any("MIA 20" in c.text for c in checks)


@pytest.mark.parametrize("scale", [0.8, 1.0, 1.25, 1.6])
def test_ranked_long_names_and_big_scores_fit(app, snap, scale):
    from PySide6.QtCore import QRectF
    game = next(g for g in snap.games if g.key == "NCAAM:1001")
    away = replace(game.away, abbr="UCONN", rank=25, record="10-10")
    home = replace(game.home, abbr="UCONN", rank=25, record="10-10")
    base = replace(game, away=away, home=home, broadcast="SPORTSNET")
    states = [replace(base, away_score=108, home_score=131),
              replace(base, away_score=8, home_score=9),
              replace(base, state=State.PRE, status="", away_score=None, home_score=None),
              replace(base, league="NCAAF", away_score=24, home_score=21,
                      situation=replace(base.situation, possession="away"))]
    for channel in ("SPORTSNET PACIFIC", "NBC SPORTS BAY AREA", "SPECTRUM SPORTSNET LA",
                    "FANDUEL SPORTS NETWORK SOUTHWEST"):
        states.append(replace(base, broadcast=channel))
    checks = []
    ctx = paint.Ctx(s=scale, checks=checks)
    w, h = round(ctx.u(paint.CELL_W)), round(ctx.u(paint.BAR_H))
    for item in states:
        draw(w, h, lambda p: paint.paint_cell(p, QRectF(0, 0, w, h), item, ctx))
        bw, bh = paint.bug_size(item, ctx, False)
        draw(bw, bh, lambda p: paint.paint_bug(p, item, ctx))
    bad = {(c.text, round(c.slot), round(c.shrink, 2)) for c in checks
           if c.elided or c.shrink < 0.85 or c.width > c.slot + 0.5}
    assert not bad


def test_dimmed_text_keeps_its_contrast_across_the_colour_cube():
    steps = range(0, 256, 51)
    for colour in (QColor(r, g, b).name() for r in steps for g in steps for b in steps):
        bg, fg = theme.text_on(colour)
        for amount in (0.18, 0.30):
            assert theme.contrast(bg, theme.dim_on(bg, fg, amount)) >= 4.5, colour


def test_nothing_on_a_panel_lightens_behind_white_text(app, snap):
    game = snap.games[0]
    for colour in ("#1F7A8C", "#D50A0A", "#0076B6", "#767676"):
        bg, fg = theme.text_on(colour)
        away = replace(game.away, color=colour)
        item = replace(game, away=away)
        w, h = paint.bug_size(item, paint.Ctx(), False)
        image = draw(w, h, lambda p: paint.paint_bug(p, item, paint.Ctx()))
        for y in (6, 20, 33, 56, 70):
            assert theme.contrast(image.pixelColor(54, y), fg) >= 4.45, (colour, y)


def test_unreachable_leagues_keep_their_names_and_mark_the_tab(app, snap):
    now = datetime.now(timezone.utc)
    games = tuple(g for g in snap.games if g.league == "NFL")[:8]
    ok = Snapshot(games, (LeagueStatus("NFL", now), LeagueStatus("NHL", now)))
    down = Snapshot(games, (LeagueStatus("NFL", now), LeagueStatus("NHL", None, True)))
    a, b = model(ok, leagues=["NFL", "NHL"]), model(down, leagues=["NFL", "NHL"])
    assert b._filler_text() == ("Can't reach NHL, retrying", True)
    first, second = draw(1920, 56, a.render), draw(1920, 56, b.render)
    assert first.pixelColor(7, 8) != second.pixelColor(7, 8)
    assert second.pixelColor(7, 8) == QColor(theme.GOLD)
