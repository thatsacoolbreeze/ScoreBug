import copy
import gzip
import io
import json
from datetime import date, datetime, timezone

import pytest

from scorebug import espn
from scorebug.leagues import LEAGUES
from scorebug.model import State

NFL, NHL, NBA, MLB, NCAAF, NCAAM = (LEAGUES[k] for k in ("NFL", "NHL", "NBA", "MLB", "NCAAF", "NCAAM"))


def parse(load_fixture, name, league):
    return espn.parse_scoreboard(load_fixture(name), league)


@pytest.mark.parametrize("name,league", [
    ("nfl_final", NFL), ("nhl_final", NHL), ("nba_final", NBA), ("mlb_final", MLB),
    ("ncaaf_final", NCAAF), ("ncaam_final", NCAAM)])
def test_real_finals(load_fixture, name, league):
    games = parse(load_fixture, name, league)
    assert len(games) == len(load_fixture(name)["events"])
    for game in games:
        assert game.state is State.FINAL and game.status.startswith("FINAL")
        assert game.away_score is not None and game.home_score is not None
        assert game.away_line and game.start.tzinfo is not None
        assert game.away.color.startswith("#") and len(game.away.color) == 7


def test_final_suffixes(load_fixture):
    assert [g.status for g in parse(load_fixture, "nhl_final", NHL)] == ["FINAL/SO", "FINAL/OT", "FINAL"]
    assert parse(load_fixture, "nfl_final", NFL)[0].status == "FINAL/OT"
    assert parse(load_fixture, "ncaaf_final", NCAAF)[1].status == "FINAL/2OT"
    assert parse(load_fixture, "ncaam_final", NCAAM)[2].status == "FINAL/OT"
    assert parse(load_fixture, "mlb_final", MLB)[0].status == "FINAL/11"


def test_rank_only_for_college(load_fixture):
    games = parse(load_fixture, "ncaaf_final", NCAAF)
    assert {games[0].away.rank, games[0].home.rank} == {1, None}
    raw = load_fixture("ncaaf_final")
    assert all(g.away.rank is None and g.home.rank is None for g in espn.parse_scoreboard(raw, NFL))


def test_pre_game(load_fixture):
    games = parse(load_fixture, "nfl_pre", NFL)
    for game in games:
        assert game.state is State.PRE and game.status == ""
        assert game.away_score is None and game.home_score is None
        assert game.away_line == ()
    assert games[0].odds == "HOU -7  O/U 36.5"
    assert games[0].broadcast == "Prime Video"
    assert games[0].away.record and games[0].away.logo_url.startswith("https://a.espncdn.com/")


def test_tbd_and_off(load_fixture):
    raw = load_fixture("nfl_pre")
    comp = raw["events"][0]["competitions"][0]
    comp["timeValid"] = False
    assert espn.parse_scoreboard(raw, NFL)[0].status == "TBD"
    for name, label in (("STATUS_POSTPONED", "PPD"), ("STATUS_CANCELED", "CANC"), ("STATUS_SUSPENDED", "SUSP")):
        comp["status"]["type"] = {"name": name, "state": "post"}
        game = espn.parse_scoreboard(raw, NFL)[0]
        assert (game.state, game.status, game.away_score) == (State.OFF, label, None)
    comp["status"]["type"] = {"name": "STATUS_DELAYED", "state": "pre"}
    game = espn.parse_scoreboard(raw, NFL)[0]
    assert (game.state, game.status) == (State.PRE, "DELAY")


def test_live_football(load_fixture):
    third, half, end = parse(load_fixture, "live_nfl", NFL)
    assert (third.state, third.status, third.clock, third.period) == (State.LIVE, "Q3 4:12", "4:12", 3)
    assert (third.away.abbr, third.home.abbr, third.away_score, third.home_score) == ("BUF", "NE", 14, 10)
    s = third.situation
    assert (s.down_distance, s.ball_on, s.possession, s.red_zone) == ("3rd & 7", "BUF 32", "away", False)
    assert (s.away_timeouts, s.home_timeouts) == (2, 0)
    assert s.last_play.startswith("Pass incomplete") and third.broadcast == "ABC"
    assert half.status == "HALF" and end.status == "END Q1"
    assert (end.situation.down_distance, end.situation.away_timeouts, end.situation.home_timeouts) == ("", None, None)


def test_down_distance_fallbacks(load_fixture):
    raw = load_fixture("live_nfl")
    situation = raw["events"][0]["competitions"][0]["situation"]
    del situation["shortDownDistanceText"]
    assert espn.parse_scoreboard(raw, NFL)[0].situation.down_distance == "3rd & 7"
    del situation["downDistanceText"]
    situation["distance"] = 0
    assert espn.parse_scoreboard(raw, NFL)[0].situation.down_distance == "3rd & Goal"


def test_live_hockey(load_fixture):
    second, end, shootout = parse(load_fixture, "live_nhl", NHL)
    assert (second.status, second.situation.power_play) == ("P2 11:05", "home")
    assert end.status == "END P1" and shootout.status == "SO"


@pytest.mark.parametrize("shape,expected", [
    ({"powerPlay": "away"}, "away"), ({"powerPlay": {"team": {"id": "1"}}}, "away"),
    ({"powerPlayTeam": "10"}, "home"), ({"homePowerPlay": True}, "home"),
    ({"powerPlay": True}, ""), ({"powerPlay": [1]}, ""), ({"powerPlay": "999"}, "")])
def test_power_play_shapes(load_fixture, shape, expected):
    raw = load_fixture("live_nhl")
    raw["events"][0]["competitions"][0]["situation"] = shape
    assert espn.parse_scoreboard(raw, NHL)[0].situation.power_play == expected


def test_playoff_overtime_is_not_a_shootout(load_fixture):
    raw = load_fixture("live_nhl")
    raw["events"][2]["season"]["type"] = 3
    raw["events"][2]["competitions"][0]["status"]["type"]["detail"] = "0:00 - 2nd OT"
    raw["events"][2]["competitions"][0]["status"]["type"]["shortDetail"] = "2OT"
    assert espn.parse_scoreboard(raw, NHL)[2].status == "2OT 0:00"


def test_live_baseball(load_fixture):
    bottom, delay, end = parse(load_fixture, "live_mlb", MLB)
    assert bottom.status == "BOT 7" and end.status == "END 3"
    s = bottom.situation
    assert (s.balls, s.strikes, s.outs, s.bases) == (0, 2, 1, (True, False, True))
    assert (delay.state, delay.status) == (State.LIVE, "DELAY")


def test_live_basketball(load_fixture):
    raw = load_fixture("live_ncaam")
    assert espn.parse_scoreboard(raw, NCAAM)[0].status == "H2 4:10"
    assert espn.parse_scoreboard(raw, NBA)[0].status == "Q2 4:10"
    status = raw["events"][0]["competitions"][0]["status"]
    status["period"] = 4
    assert espn.parse_scoreboard(raw, NCAAM)[0].status == "2OT 4:10"


@pytest.mark.parametrize("data", [None, [], "x", {}, {"events": None}, {"events": {}}, {"events": []},
                                  {"events": [None, 3, "a", [], {}]}])
def test_nothing_readable(data):
    assert espn.parse_scoreboard(data, NFL) == []


def test_one_bad_event_among_good(load_fixture):
    raw = load_fixture("live_nfl")
    broken = copy.deepcopy(raw["events"][0])
    broken["id"] = "900"
    del broken["competitions"][0]["competitors"][0]
    no_team = copy.deepcopy(raw["events"][0])
    no_team["id"] = "901"
    no_team["competitions"][0]["competitors"][0]["team"] = None
    raw["events"][1:1] = [broken, no_team, {"id": "902", "competitions": [None]}]
    assert [g.id for g in espn.parse_scoreboard(raw, NFL)] == ["101", "102", "103"]


def test_wrong_types_degrade():
    junk = {"id": 5, "date": 12, "competitions": [{
        "competitors": [
            {"homeAway": "away", "score": None, "team": {"color": "zzz", "logo": "http://a.espncdn.com/x.png",
             "logoDark": "https://evil.example/x.png", "logos": [None]}, "linescores": "no", "records": {}},
            {"homeAway": "home", "score": {"value": float("nan")}, "team": {"abbreviation": ["x"]}},
        ],
        "status": {"period": "soon", "type": {"state": "in", "name": 7}},
        "situation": [], "odds": [None], "notes": [None], "headlines": "x", "broadcasts": [1, {"names": 2}]}]}
    game, = espn.parse_scoreboard({"events": [junk]}, NFL)
    assert (game.state, game.status, game.start) == (State.LIVE, "LIVE", None)
    assert game.away_score is None and game.home_score is None
    assert game.away.color == "#4A5560" and game.away.logo_url == "" and game.away.abbr == "TBD"


@pytest.mark.parametrize("url,ok", [
    ("https://a.espncdn.com/i/x.png", True), ("https://b.espncdn.com:443/x.png", True),
    ("http://a.espncdn.com/x.png", False), ("https://espncdn.com.evil.com/x.png", False),
    ("https://evilespncdn.com/x.png", False), ("https://a.espncdn.com@evil.com/x.png", False),
    ("https://a.espncdn.com:8443/x.png", False), ("https://a.espncdn.com:zz/x.png", False),
    ("https://evil.com\\@a.espncdn.com/x.png", False), ("file:///c:/x", False), (None, False)])
def test_logo_allow_list(url, ok):
    assert espn.allowed_logo_url(url) is ok


class FakeResponse(io.BytesIO):
    def __init__(self, body, headers=None, url="https://site.api.espn.com/x"):
        super().__init__(body)
        self.headers, self._url = headers or {}, url

    def geturl(self):
        return self._url


def serve(monkeypatch, response):
    seen = []

    def urlopen(request, timeout):
        seen.append(request)
        return response

    monkeypatch.setattr(espn.urllib.request, "urlopen", urlopen)
    return seen


def test_fetch_gzip_and_query(monkeypatch):
    body = gzip.compress(json.dumps({"events": []}).encode())
    seen = serve(monkeypatch, FakeResponse(body, {"Content-Encoding": "gzip"}))
    assert espn.fetch(NCAAF, date(2026, 12, 23)) == {"events": []}
    url = seen[0].full_url
    assert all(p in url for p in ("dates=20261223", "region=us", "lang=en", "groups=80", "limit=300"))
    assert seen[0].get_header("User-agent") == "ScoreBug/2.0"
    assert "dates=" not in espn.scoreboard_url(NFL, None)


@pytest.mark.parametrize("response", [
    FakeResponse(b"<html>"), FakeResponse(b"[]"), FakeResponse(b'{"code": 500}'),
    FakeResponse(b'{"events": []}', url="http://elsewhere/x")])
def test_fetch_rejects(monkeypatch, response):
    serve(monkeypatch, response)
    with pytest.raises(ValueError):
        espn.fetch(NFL, None)


@pytest.mark.parametrize("zipped", [False, True])
def test_fetch_size_limit(monkeypatch, zipped):
    monkeypatch.setattr(espn, "MAX_RESPONSE_BYTES", 1000)
    body = b" " * 5000
    headers = {"Content-Encoding": "gzip"} if zipped else {}
    serve(monkeypatch, FakeResponse(gzip.compress(body) if zipped else body, headers))
    with pytest.raises(ValueError, match="too large"):
        espn.fetch(NFL, None)


def test_start_is_utc():
    assert espn._start("2026-12-25T01:15Z") == datetime(2026, 12, 25, 1, 15, tzinfo=timezone.utc)
    assert espn._start("nonsense") is None


@pytest.mark.parametrize("value", ["0001-01-01T00:00Z", "1999-12-31T23:59Z", "2101-01-01T00:00Z",
                                   "9999-12-31T23:59-05:00"])
def test_absurd_years_are_dropped(value):
    assert espn._start(value) is None


@pytest.mark.parametrize("url", ["https://a.espncdn.com/\ud800.png", "https://a.espncdn.com/\u00e9.png",
                                 "https://\u00e9.espncdn.com/x.png"])
def test_non_ascii_logo_urls_are_refused(url):
    assert not espn.allowed_logo_url(url)
