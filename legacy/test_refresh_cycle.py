import importlib.util
import queue
from pathlib import Path

spec = importlib.util.spec_from_file_location("scorebug", Path(__file__).with_name("ScoreBugStandalone.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
ScoreBugApp = module.ScoreBugApp


def test_cycle_mode_has_no_timer():
    app = object.__new__(ScoreBugApp)
    app.root = type(
        "DummyRoot",
        (),
        {"after": lambda self, *args, **kwargs: 123, "after_cancel": lambda self, *args, **kwargs: None},
    )()
    app.refresh_mode = "cycle"
    app.refresh_interval_seconds = 90
    app.refresh_job = None

    app.schedule_refresh()

    assert app.refresh_job is None


def test_timer_mode_schedules_delay():
    app = object.__new__(ScoreBugApp)
    calls = []

    class DummyRoot:
        def after(self, delay_ms, callback):
            calls.append((delay_ms, callback))
            return 999

        def after_cancel(self, token):
            calls.append(("cancel", token))

    app.root = DummyRoot()
    app.refresh_mode = "timer"
    app.refresh_interval_seconds = 90
    app.refresh_job = None

    app.schedule_refresh()

    assert app.refresh_job == 999
    assert calls and calls[0][0] == 90000


def test_stale_result_does_not_replace_current_request():
    app = object.__new__(ScoreBugApp)
    scheduled = []

    class DummyRoot:
        def after(self, delay_ms, callback):
            scheduled.append((delay_ms, callback))

    app.root = DummyRoot()
    app.request_id = 2
    app.loading = True
    app.result_queue = queue.Queue()
    app.result_queue.put((1, [{"sport": "NFL"}], "ok"))

    app.check_results()

    assert app.loading is True
    assert scheduled and scheduled[0][0] == 250


def test_score_cache_round_trip(tmp_path):
    app = object.__new__(ScoreBugApp)
    original_cache_file = module.CACHE_FILE
    module.CACHE_FILE = tmp_path / "scores.json"
    games = [{"sport": "NFL", "home": "BUF", "away": "MIA"}]

    try:
        app.write_cached_scores("2026-09-24", games)
        assert app.read_cached_scores("2026-09-24") == games
        assert app.read_cached_scores("2026-09-25") == []
    finally:
        module.CACHE_FILE = original_cache_file
