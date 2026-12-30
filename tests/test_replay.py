"""Recording a game's updates, rebuilding a finished one from ESPN, and playing it back."""
from __future__ import annotations

import json
import os
from dataclasses import replace
from datetime import datetime, timedelta, timezone

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from scorebug import app as application
from scorebug import replay
from scorebug.demo import DemoFeed
from scorebug.leagues import LEAGUES
from scorebug.model import LeagueStatus, Situation, Snapshot, State
from scorebug import service
from scorebug.service import score_events
from scorebug.settings import Settings, validate
from scorebug.ui import splash

SNAP = DemoFeed(lambda s: None).snapshot()
T0 = datetime(2026, 12, 29, 0, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module", autouse=True)
def app():
    return QApplication.instance() or QApplication([])


def hockey(**kw):
    base = next(g for g in SNAP.games if g.league == "NHL" and g.state is State.LIVE)
    return replace(base, id="77", **kw)


FINAL = hockey(state=State.FINAL, status="FINAL", period=3, clock="", away_score=1, home_score=2,
               away_line=("1", "0", "0"), home_line=("0", "1", "1"), situation=Situation())


def play(seq, period, clock, away, home, minute, kind="Shot", side=None, strength="", **kw):
    out = {"sequenceNumber": str(seq), "period": {"number": period}, "awayScore": away,
           "homeScore": home, "clock": {"displayValue": clock}, "type": {"text": kind},
           "text": kind, "scoringPlay": kind == "Goal", "strength": {"abbreviation": strength},
           "wallclock": (T0 + timedelta(minutes=minute)).isoformat(), **kw}
    if side:
        out["team"] = {"id": getattr(FINAL, side).id}
        out["participants"] = [{"athlete": {"shortName": f"Scorer {seq}"}, "type": "scorer"}]
    return out


PLAYS = [play(1, 1, "0:00", 0, 0, 0), play(2, 1, "5:30", 1, 0, 8, "Goal", "away"),
         play(3, 1, "20:00", 1, 0, 40, "Period End"),
         play(9, 2, "3:30", 1, 0, 69, "Shot", "away", "short-handed"),
         play(5, 2, "4:00", 1, 1, 70, "Goal", "home", "power-play"),
         play(6, 3, "16:00", 1, 1, 130), play(7, 3, "17:00", 1, 2, 132, "Goal", "home")]


def test_a_finished_game_is_rebuilt_play_by_play():
    made = replay.rebuild({"plays": PLAYS}, FINAL)
    games = [g for _, g in made.frames]
    assert [g.status for g in games] == ["P1 20:00", "P1 14:30", "END P1", "P2 16:30", "P2 16:00",
                                         "P3 4:00", "P3 3:00", "FINAL"]
    assert games[-2].away_line == FINAL.away_line and games[-2].home_line == FINAL.home_line
    assert games[-1] == FINAL and len(made.scoring) == 3


def test_it_gives_the_alerts_of_a_live_game_and_no_spoilers():
    steps = list(replay.steps(replay.rebuild({"plays": PLAYS}, FINAL)))
    said = [(s.game.status, e.label, e.side) for s in steps for e in s.events]
    assert said == [("P1 14:30", "GOAL", "away"), ("P2 16:00", "GOAL", "home"),
                    ("P3 4:00", "CLOSE GAME", ""), ("P3 3:00", "GOAL", "home")]
    assert max(s.wait for s in steps) == replay.LONGEST_GAP     # breaks are cut short
    assert all(s.game.replay and s.game.key != FINAL.key for s in steps)
    assert len(steps[1].details.scoring) == 1 and len(steps[-1].details.scoring) == 3


def test_what_cannot_be_rebuilt():
    for data in ({}, {"plays": [None, {}]}, {"plays": [play(1, 1, "0:00", 0, 0, 0)]}):
        with pytest.raises(ValueError):
            replay.rebuild(data, FINAL)
    assert replay.can_rebuild(FINAL)
    assert not replay.can_rebuild(replace(FINAL, state=State.LIVE))
    assert not replay.can_rebuild(replace(FINAL, league="WJC"))
    assert not replay.can_rebuild(replace(FINAL, league="MLB"))


def test_winning_a_shootout_is_not_a_goal():
    tied = hockey(state=State.LIVE, status="SO", period=5, away_score=3, home_score=3)
    won = replace(tied, state=State.FINAL, status="FINAL/SO", home_score=4)
    assert score_events(LEAGUES["NHL"], {"77": tied}, [won]) == []


# ------------------------------------------------------------------ recordings
def snap(*games, **status):
    return Snapshot(games, tuple(LeagueStatus(k, T0, **status) for k in ("NHL", "NFL")))


def test_my_games_are_recorded_and_come_back_the_same(tmp_path):
    recorder = replay.Recorder(tmp_path)
    first = hockey(status="P1 10:00", clock="10:00")
    second = replace(first, status="P1 9:00", clock="9:00", away_score=first.away_score + 1)
    other = replace(first, id="78")
    for game in (first, first, second, FINAL, FINAL):       # nothing new is not written again
        recorder.note(snap(game, other), {first.key})
    files = replay.recordings(tmp_path)
    assert [f.name for f in files] == ["NHL_77.jsonl"]
    assert [g for _, g in replay.load(files[0]).frames] == [first, second, FINAL]
    assert replay.title(files[0]).startswith(f"{first.away.abbr} at {first.home.abbr}")


def test_old_scores_and_replays_are_not_recorded(tmp_path):
    recorder = replay.Recorder(tmp_path)
    game = hockey()
    recorder.note(snap(game, failing=True), {game.key})
    recorder.note(snap(game, from_cache=True), {game.key})
    recorder.note(snap(replace(game, replay=True)), {game.key})
    recorder.note(snap(FINAL), {game.key})                  # it was over before we looked
    assert replay.recordings(tmp_path) == []


def test_damage_and_a_restart_lose_as_little_as_possible(tmp_path):
    game = hockey(status="P1 10:00")
    for status in ("P1 10:00", "P1 9:00"):                  # two runs of the program
        recorder = replay.Recorder(tmp_path)
        recorder.note(snap(replace(game, status=status)), {game.key})
        recorder.note(snap(replace(game, status=status + "0")), {game.key})
    path = tmp_path / "NHL_77.jsonl"
    path.write_text(path.read_text("utf-8") + '\n{"t": "2026-12-', "utf-8")
    assert len(replay.load(path).frames) == 4
    for bad in ("", "x\n{}\n[]", '{"t":"2026-12-29T00:00:00+00:00","change":{"period":2}}'):
        path.write_text(bad, "utf-8")
        with pytest.raises(ValueError):
            replay.load(path)
        assert replay.title(path) == ""


def test_only_the_newest_recordings_are_kept_and_other_files_are_left_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(replay, "KEEP", 2)
    (tmp_path / "notes.txt").write_text("mine")
    for i in range(4):
        game = replace(hockey(), id=str(i))
        replay.Recorder(tmp_path).note(snap(game), {game.key})
        os.utime(tmp_path / f"NHL_{i}.jsonl", (1000 + i, 1000 + i))
    assert {p.name for p in tmp_path.iterdir()} == {"notes.txt", "NHL_2.jsonl", "NHL_3.jsonl"}


def test_a_full_disk_does_not_disturb_the_scores(tmp_path, monkeypatch):
    recorder = replay.Recorder(tmp_path / "file")
    (tmp_path / "file").write_text("in the way")
    recorder.note(snap(hockey()), {hockey().key})


def test_saved_games_of_an_older_version_still_open():
    old = json.loads(json.dumps(service._encode_game(hockey())))
    old["situation"]["power_play"] = "home"
    assert service._decode_game(old) == hockey()


# ------------------------------------------------------------------ on screen
@pytest.fixture
def controller(monkeypatch):
    monkeypatch.setattr(splash, "SCREEN_SECONDS", 0.05)
    monkeypatch.setattr("scorebug.ui.replayer.AFTER_SCORE_MS", 5)
    monkeypatch.setattr("scorebug.ui.replayer.AFTER_CLOSE_MS", 5)
    c = application.Controller(Settings(leagues=["NHL"]),
                               feed_factory=lambda *a: DemoFeed(lambda s: None), tray=False)
    c.persist = False
    yield c
    c.shutdown()


def run(c, until, seconds=10):
    end = datetime.now() + timedelta(seconds=seconds)
    while not until() and datetime.now() < end:
        QApplication.processEvents()
    assert until()


def test_replay_plays_in_its_own_bug_with_the_animation(controller, monkeypatch):
    c = controller
    c.on_snapshot(snap(FINAL))
    c.replay_fetch = lambda game: replay.rebuild({"plays": PLAYS}, game)
    lines = []
    real = c.splash.play
    monkeypatch.setattr(c.splash, "play", lambda e, s, line="": (
        lines.append(line), real(e, s, line)))
    c.replayer.speed = 100_000
    finished, _, speed, playing = c._replay_menu()
    assert finished[0][1] == FINAL.key and speed == 30 and not playing
    c.start_replay(FINAL.key)
    run(c, lambda: c.replayer.key)
    bug = c.bugs.find(f"NHL:R{FINAL.id}")
    assert bug and bug.game.state is State.LIVE
    c.on_snapshot(snap(FINAL))                              # live data leaves it alone
    assert bug.game.replay and not bug.delayed
    run(c, lambda: not c.replayer.key)
    assert bug.game.status == "FINAL" and lines == ["Scorer 2", "Scorer 5", "Scorer 7"]
    assert c.model.games[FINAL.key] == FINAL                # and the bar never saw the replay


def test_closing_the_bug_or_stopping_ends_it(controller):
    c = controller
    c.on_snapshot(snap(FINAL))
    c.replay_fetch = lambda game: replay.rebuild({"plays": PLAYS}, game)
    for stop in (lambda: c.bugs.close_all(), c.stop_replay):
        c.start_replay(FINAL.key)
        run(c, lambda: c.replayer.key)
        assert c._replay_menu()[3]
        stop()
        assert not c.replayer.key


def test_a_failed_replay_changes_nothing(controller):
    c = controller
    c.on_snapshot(snap(FINAL))
    c.replay_fetch = lambda game: replay.rebuild({}, game)
    c.start_replay(FINAL.key)
    run(c, lambda: not c._wanted_replay)
    assert not c.replayer.key and len(c.bugs) == 0


def test_the_speed_is_kept_and_checked():
    assert validate({"replay_speed": 60}).replay_speed == 60
    for bad in (0, 7, "60", None, True, [30]):
        assert validate({"replay_speed": bad}).replay_speed == 30
