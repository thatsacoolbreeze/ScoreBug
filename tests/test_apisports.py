"""The second score source: reading its games, keeping the key safe, saving requests."""
from __future__ import annotations

import io
import json
import sys
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from scorebug import apisports, details, espn, sources
from scorebug.closegames import CLOSE, drama
from scorebug.leagues import LEAGUES
from scorebug.model import State
from scorebug.service import ScoreService

WJC = LEAGUES["WJC"]
KEY = "a1b2c3d4" * 4        # made up
NOW = datetime(2026, 12, 27, 1, 0, tzinfo=timezone.utc)     # 8 PM Eastern on the 26th


def raw(code="P2", score=(3, 1), periods=("2-0", "1-1"), start="2026-12-26T19:00:00-05:00",
        game_id=1, league=153, **kw):
    names = ("first", "second", "third", "overtime", "penalties")
    return {"id": game_id, "date": start, "timer": None, "status": {"short": code, "long": ""},
            "league": {"id": league, "name": "WCH U20"},
            "teams": {"home": {"id": 1549, "name": "Canada U20",
                               "logo": "https://media.api-sports.io/hockey/teams/1549.png"},
                      "away": {"id": 1595, "name": "Switzerland U20", "logo": "http://bad/x.png"}},
            "scores": {"home": score[0], "away": score[1]},
            "periods": dict(zip(names, tuple(periods) + (None,) * 5)), **kw}


def one(**kw):
    return apisports.parse({"events": [raw(**kw)]}, WJC)[0]


def test_a_live_game():
    g = one()
    assert (g.key, g.state, g.status, g.period) == ("WJC:1", State.LIVE, "P2", 2)
    assert (g.away.abbr, g.home.abbr, g.home.name) == ("SUI", "CAN", "Canada")
    assert (g.away_score, g.home_score) == (1, 3)
    assert (g.away_line, g.home_line) == (("0", "1"), ("2", "1"))
    assert g.start == datetime(2026, 12, 27, tzinfo=timezone.utc)
    assert g.home.logo_url and not g.away.logo_url


@pytest.mark.parametrize("code, state, status", [
    ("NS", State.PRE, ""), ("TBD", State.PRE, "TBD"), ("P1", State.LIVE, "P1"),
    ("BT", State.LIVE, "END P2"), ("OT", State.LIVE, "OT"), ("PT", State.LIVE, "SO"),
    ("FT", State.FINAL, "FINAL"), ("AOT", State.FINAL, "FINAL/OT"),
    ("AP", State.FINAL, "FINAL/SO"), ("POST", State.OFF, "PPD"), ("INTR", State.OFF, "SUSP")])
def test_statuses(code, state, status):
    g = one(code=code)
    assert (g.state, g.status) == (state, status)
    assert (g.home_score is None) == (state in (State.PRE, State.OFF))


def test_the_minute_counts_up():
    level = ("1-0", "1-1")
    late = one(code="P3", score=(2, 1), periods=level, timer="15")
    assert (late.status, late.clock, drama(late)) == ("P3 15'", "5:00", CLOSE)
    assert not drama(one(code="P3", score=(2, 1), periods=level, timer="14"))
    assert not drama(one(code="P3", score=(3, 1), timer="19"))
    for timer in (None, "", "x", "45", -1):
        assert (one(code="P3", timer=timer).status, one(code="P3", timer=timer).clock) == ("P3", "")
    assert one(code="BT", timer="20").status == "END P2"
    extra = one(code="OT", score=(1, 1), timer="3")
    assert (extra.status, extra.clock) == ("OT 3'", "")     # five minutes, or twenty


def test_the_break_does_not_name_a_period_it_is_unsure_of():
    assert one(code="BT", periods=("0-2",)).status == "END P1"
    canada = one(code="BT", periods=("0-2", "0-0"))         # seen before the second period began
    assert canada.status == "BREAK"
    assert apisports.next_delay([canada], 0, canada.start, 99) == apisports.INTERMISSION


def test_the_periods_can_know_of_a_goal_first():
    g = one(code="P2", score=(1, 4), periods=("0-2", "1-3"))    # seen live: the total dipped to 4
    assert (g.away_score, g.home_score) == (5, 1)
    assert one(code="P2", score=(1, 5), periods=("0-2", "1-2")).away_score == 5
    shootout = one(code="PT", score=(1, 1), periods=("1-1", "0-0", "0-0", "0-0", "2-1"))
    assert (shootout.away_score, shootout.home_score) == (1, 1)     # its shots are not goals


def test_odd_data_costs_one_game_at_most():
    bad = [None, {}, raw(code="??", game_id=2), raw(game_id=3, teams={}), raw(game_id=4)]
    assert [g.id for g in apisports.parse({"events": bad}, WJC)] == ["4"]
    assert one(score=(None, None), periods=()).home_score == 0
    assert one(periods=("2-0", "x-1")).home_line == ("2",)


def test_late_games_belong_to_the_day_before():
    assert apisports.match_day(NOW) == date(2026, 12, 26)
    assert apisports.match_day(NOW + timedelta(hours=7)) == date(2026, 12, 26)      # 3 AM
    assert apisports.match_day(NOW + timedelta(hours=9)) == date(2026, 12, 27)      # 5 AM


# ------------------------------------------------------------- saving requests
@pytest.fixture(autouse=True)
def focus(monkeypatch):
    monkeypatch.setattr(apisports, "focus", frozenset({"WJC:CAN"}))


def play(games, now, until, left):
    """(requests used, longest wait in minutes) from now until then."""
    spent, longest = 0, 0.0
    while now < until:
        wait = apisports.next_delay(games, 0, now, left - spent)
        longest = max(longest, wait / 60)
        now += timedelta(seconds=wait)
        spent += 1
    return spent, longest


def test_canada_is_followed_closely_and_the_next_day_keeps_some():
    canada = one()
    now, left, waits = canada.start, 99, {1: [], 2: [], 3: []}
    while (minute := (now - canada.start).total_seconds() / 60) < 155:
        period = 1 if minute < 40 else 2 if minute < 95 else 3
        resting = 40 <= minute < 55 or 95 <= minute < 110
        begun = minute - (0, 55, 110)[period - 1]
        shown = replace(canada, period=period, status=f"END P{period}" if resting else f"P{period}",
                        clock="" if resting else f"{max(0, 20 - int(begun / 2.1))}:00")
        wait = apisports.next_delay([shown], 0, now, left)
        if not resting:
            waits[period].append(wait)
        now += timedelta(seconds=wait)
        left -= 1
    everything = waits[1] + waits[2] + waits[3]
    assert max(everything) <= 120 and min(everything) >= apisports.USEFUL
    assert left >= 8                        # for the next afternoon


def test_the_end_of_a_period_is_not_slower():
    # 31 December 2026: late second period, and a goal waited for two and a half minutes
    canada = one(code="P2", timer="19")
    now = canada.start + timedelta(minutes=110)
    assert apisports.next_delay([canada], 0, now, 54) < 100


def test_the_count_just_after_the_reset_can_be_yesterdays():
    canada = one(code="P2", timer="5", start="2026-12-31T23:00:00+00:00")
    reset = datetime(2027, 1, 1, tzinfo=timezone.utc)
    assert apisports.next_delay([canada], 0, reset + timedelta(seconds=5), 4) < 150


def test_nothing_is_saved_for_an_afternoon_without_games(monkeypatch):
    canada = one(code="P1", timer="1")
    kept = apisports.next_delay([canada], 0, canada.start, 99)
    monkeypatch.setattr(apisports, "_free", apisports.match_day(canada.start))
    assert apisports.next_delay([canada], 0, canada.start, 99) < kept * 0.85
    other = replace(one(code="P2"), home=replace(canada.home, abbr="USA"))
    now = other.start + timedelta(minutes=60)           # after Canada's game, with few left
    assert apisports.next_delay([other], 0, now, 35) < 240
    monkeypatch.setattr(apisports, "_free", None)
    assert apisports.next_delay([other], 0, now, 35) == apisports.SLOWEST


@pytest.mark.parametrize("tomorrow,free", [([], True), (["2026-12-28T00:30:00+00:00"], True),
                                           (["2026-12-27T18:00:00+00:00"], False), (None, False)])
def test_the_next_day_is_asked_about_once(monkeypatch, tomorrow, free):
    asked, day = [], date(2026, 12, 26)
    monkeypatch.setattr(apisports, "_left", 80)
    monkeypatch.setattr(apisports, "_free", None)
    monkeypatch.setattr(apisports, "_looked", None)

    def ask(url, timeout):
        asked.append(url)
        if tomorrow is None:
            raise OSError("offline")
        return [raw(code="NS", start=s) for s in tomorrow]
    monkeypatch.setattr(apisports, "_ask", ask)
    apisports._look_ahead(WJC, day, [raw(code="NS")], 1)
    assert not asked                        # no game is on yet
    for _ in range(3):
        apisports._look_ahead(WJC, day, [raw(code="P1")], 1)
    assert len(asked) == 1 and "2026-12-27" in asked[0]
    assert (apisports._free == day) is free


def test_an_intermission_is_checked_less_often():
    canada = one(code="BT")
    assert apisports.next_delay([canada], 0, canada.start, 99) == apisports.INTERMISSION


def test_other_games_leave_room_for_canada(monkeypatch):
    first = datetime(2026, 12, 26, 18, 0, tzinfo=timezone.utc)
    other = one(code="P1", start=first.isoformat())
    other = replace(other, home=replace(other.home, abbr="SWE"))
    canada = one(code="NS", game_id=2, start=(first + timedelta(hours=3)).isoformat())
    spent, _ = play([other, canada], first, canada.start, 100)
    assert 100 - spent >= apisports.MY_GAME - 1
    monkeypatch.setattr(apisports, "focus", frozenset())
    assert apisports.next_delay([other], 0, first, 7500) == apisports.OTHERS


def test_a_canada_game_across_the_reset_does_not_starve_the_afternoon():
    # 29 December 2026: Canada at 6 PM Eastern, one hour before the count starts again
    first = datetime(2026, 12, 29, 18, 0, tzinfo=timezone.utc)
    other = one(code="P1", start=first.isoformat())
    other = replace(other, home=replace(other.home, abbr="CZE"))
    canada = one(code="NS", game_id=2, start=(first + timedelta(hours=5)).isoformat())
    spent, longest = play([other, canada], first, first + timedelta(minutes=160), 97)
    assert longest < 6 and longest * 60 < WJC.stale_after
    assert 97 - spent >= 25                 # for Canada's first hour


def test_a_whole_day_of_games_stays_inside_the_limit():
    first = datetime(2026, 12, 26, 18, 0, tzinfo=timezone.utc)
    games = [one(code="P1", game_id=i, start=(first + timedelta(hours=2 * i)).isoformat())
             for i in range(4)]
    assert play(games, first, datetime(2026, 12, 27, tzinfo=timezone.utc), 100)[0] <= 100


def test_quiet_times_cost_little():
    soon = one(code="NS")
    assert apisports.next_delay([], 0, NOW, 90) == 3 * 3600
    before = soon.start - timedelta(minutes=30)
    assert apisports.next_delay([soon], 0, before, 90) == 30 * 60 + 20
    assert apisports.next_delay([soon], 0, soon.start, 90) < 180         # late to start
    used_up = apisports.next_delay([one()], 0, NOW, 3)
    assert used_up == 23 * 3600 + 5                                       # until midnight UTC
    assert [apisports.next_delay([], n, NOW, 90) for n in (1, 2, 9)] == [60, 120, 3600]


def test_a_bigger_plan_is_used():
    assert apisports.next_delay([one()], 0, one().start, 7500) == apisports.FASTEST


# ------------------------------------------------------------- key and network
class Answer(io.BytesIO):
    def __init__(self, body, left="88"):
        super().__init__(json.dumps(body).encode())
        self.headers = {"x-ratelimit-requests-remaining": left}

    def geturl(self):
        return apisports.URL


def test_fetch_keeps_the_key_in_the_header_and_one_tournament(monkeypatch):
    asked = []

    def opener(request, timeout):
        asked.append(request)
        return Answer({"errors": [], "response": [raw(), raw(game_id=9, league=57)]})

    monkeypatch.setattr(apisports, "read_key", lambda: KEY)
    monkeypatch.setattr(apisports, "_open", opener)
    data = sources.fetch(WJC, date(2026, 12, 26))
    assert [g.id for g in sources.parse(data, WJC)] == ["1"]
    assert KEY not in asked[0].full_url and "date=2026-12-26" in asked[0].full_url
    assert asked[0].get_header("X-apisports-key") == KEY and apisports._left == 88


def test_refusals_and_a_missing_key_are_failures(monkeypatch):
    monkeypatch.setattr(apisports, "read_key", lambda: KEY)
    monkeypatch.setattr(apisports, "_open", lambda r, timeout: Answer(
        {"errors": {"plan": f"no access {KEY}"}, "response": []}))
    with pytest.raises(ValueError, match="refused: plan") as caught:
        apisports.fetch(WJC, None)
    assert KEY not in str(caught.value)
    monkeypatch.setattr(apisports, "read_key", lambda: "")
    with pytest.raises(ValueError, match="no API-Sports key"):
        apisports.fetch(WJC, None)


def goal(team, *names, period="P1", minute="11", kind="goal"):
    return {"period": period, "minute": minute, "team": {"id": team}, "type": kind,
            "players": list(names[:1]), "assists": list(names[1:])}


def test_who_scored_is_counted_from_the_goals(monkeypatch):
    asked = []
    events = [goal(1549, "A", "B", "C"), goal(1549, "X", kind="penalty"), goal(1595, "D"),
              goal(1549, period="P2"), goal(1549, "E", period="P3", minute=None),
              goal(1595, "F", period="PT"), goal(7, "G"), None]
    monkeypatch.setattr(apisports, "read_key", lambda: KEY)
    monkeypatch.setattr(apisports, "_left", 50)
    monkeypatch.setattr(apisports, "_open", lambda r, timeout: asked.append(r) or Answer(
        {"errors": [], "response": events}))
    found = details.fetch_details(one())
    assert [(p.side, p.when, p.text, p.score) for p in found.scoring] == [
        ("home", "P3", "E", "1-3"), ("away", "P1 11'", "D", "1-1"),
        ("home", "P1 11'", "A (B, C)", "0-1")]
    assert asked[0].full_url.endswith("/games/events?game=1") and KEY not in asked[0].full_url
    monkeypatch.setattr(apisports, "_left", apisports.FOR_GOALS)    # the scores come first
    with pytest.raises(ValueError, match="kept for the scores"):
        details.fetch_details(one())
    assert len(asked) == 1


def test_the_key_never_follows_a_redirect():
    assert apisports._NoRedirect().redirect_request(None, None, 302, "", {}, "https://x") is None


def test_key_file(tmp_path):
    path = tmp_path / "api-sports.key"
    assert apisports.read_key(path) == ""
    for junk in ("", "zz", "00ff"):
        path.write_text(junk)
        assert apisports.read_key(path) == ""


@pytest.mark.skipif(sys.platform != "win32", reason="Windows encryption")
def test_key_file_as_powershell_writes_it(tmp_path):
    """ConvertFrom-SecureString: the text in UTF-16, sealed by Windows, as hex digits."""
    import ctypes
    raw = KEY.encode("utf-16-le")
    plain = apisports._Blob(len(raw), ctypes.create_string_buffer(raw, len(raw)))
    sealed = apisports._Blob()
    assert ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(plain), None, None, None, None, 0, ctypes.byref(sealed))
    path = tmp_path / "api-sports.key"
    path.write_text(ctypes.string_at(sealed.data, sealed.size).hex() + "\n")
    assert KEY not in path.read_text() and apisports.read_key(path) == KEY


def test_logo_hosts():
    assert espn.allowed_logo_url("https://media.api-sports.io/hockey/teams/1.png")
    assert not espn.allowed_logo_url("https://api-sports.io.evil.com/1.png")
    assert not espn.allowed_logo_url("https://x.media.api-sports.io/1.png")


def test_service_runs_it_beside_espn():
    seen = []
    service = ScoreService(["WJC"], seen.append, fetcher=lambda lg, day: {"events": [raw()]},
                           now=lambda: NOW)
    import time
    service.start()
    deadline = time.monotonic() + 5
    while not (seen and seen[-1].games) and time.monotonic() < deadline:
        time.sleep(0.01)
    service.stop()
    assert seen[-1].games[0].home.abbr == "CAN" and not seen[-1].leagues[0].failing
