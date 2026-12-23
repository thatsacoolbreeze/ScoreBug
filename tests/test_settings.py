import json

import pytest

from scorebug import settings
from scorebug.settings import Settings, load, save


def test_defaults_when_missing(tmp_path):
    s = load(tmp_path / "none.json")
    assert s == Settings()
    assert s.leagues == ["NFL", "NHL", "NBA", "MLB"] and (s.motion, s.edge, s.day) == ("pages", "bottom", "today")
    assert (s.scale, s.page_seconds, s.scroll_speed, s.monitor) == (1.0, 8, 3, "")
    assert (s.show_odds, s.score_alerts, s.use_24h, s.bug_pos) == (False, True, False, None)


def test_round_trip_never_saves_day(tmp_path):
    path = tmp_path / "sub" / "settings.json"
    s = Settings(leagues=["NHL"], favourites=["NFL:BUF"], motion="scroll", edge="top", scale=1.25,
                 day="yesterday", bug_pos=[-100, 40])
    save(s, path)
    assert "day" not in json.loads(path.read_text())
    assert load(path) == Settings(**{**s.__dict__, "day": "today"})
    assert [p.name for p in path.parent.iterdir()] == ["settings.json"]


def test_validation_and_clamping():
    s = settings.validate({
        "leagues": ["nope", "NBA", "NBA", 3], "favourites": ["nfl:buf", "NFL:BUF", "XXX:A", "NFL:", 4, "NCAAF:TA&M"],
        "motion": "spin", "edge": 1, "monitor": 5, "scale": 99, "page_seconds": 1, "scroll_speed": 2.6,
        "show_odds": "yes", "score_alerts": 0, "use_24h": True, "bug_pos": [1, "2"], "extra": 1, "day": "tomorrow"})
    assert s.leagues == ["NBA"] and s.favourites == ["NFL:BUF", "NCAAF:TA&M"]
    assert (s.motion, s.edge, s.monitor, s.scale) == ("pages", "bottom", "", 1.6)
    assert (s.page_seconds, s.scroll_speed, s.use_24h, s.show_odds, s.score_alerts) == (4, 3, True, False, True)
    assert s.bug_pos is None and s.day == "today"


@pytest.mark.parametrize("value", [None, True, "1.2", float("nan"), float("inf"), 10 ** 400, [], {}])
def test_bad_numbers(value):
    s = settings.validate({"scale": value, "page_seconds": value, "bug_pos": [value, 0], "leagues": value})
    assert (s.scale, s.page_seconds, s.bug_pos, s.leagues) == (1.0, 8, None, Settings().leagues)


@pytest.mark.parametrize("content", [b"{not json", b"[1]", b"\xff\xfe\x00", b"[" * 100_000])
def test_corrupt_is_backed_up(tmp_path, content):
    path = tmp_path / "settings.json"
    path.write_bytes(content)
    assert load(path) == Settings()
    assert not path.exists() and (tmp_path / "settings.bad.json").read_bytes() == content


def test_data_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("SCOREBUG_HOME", str(tmp_path))
    assert settings.data_dir() == tmp_path
    save(Settings())
    assert load() == Settings() and (tmp_path / "settings.json").exists()
    monkeypatch.delenv("SCOREBUG_HOME")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert settings.data_dir() == tmp_path / "ScoreBug"
