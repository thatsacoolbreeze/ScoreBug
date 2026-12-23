"""The strip of screen that Windows keeps free for the bar, and choosing a screen."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from scorebug import app as application
from scorebug.settings import Settings, load, validate
from scorebug.ui.appbar import ABM_NEW, ABM_QUERYPOS, ABM_REMOVE, ABM_SETPOS, ReservedStrip

SCREEN = (0, 0, 1920, 1080)


class FakeShell:
    """Answers as Windows does: only the outer edge moves clear of the taskbar."""

    def __init__(self, monitor=SCREEN, taskbar=48):
        self.monitor, self.taskbar = monitor, taskbar
        self.known: set[int] = set()
        self.calls: list[int] = []

    def message(self, code, hwnd, edge=0, rect=(0, 0, 0, 0)):
        self.calls.append(code)
        if code == ABM_NEW:
            fresh = hwnd not in self.known
            self.known.add(hwnd)
            return int(fresh), rect
        if code == ABM_REMOVE:
            self.known.discard(hwnd)
        if code in (ABM_QUERYPOS, ABM_SETPOS):
            left, top, right, bottom = rect
            rect = left, top, right, min(bottom, self.monitor[3] - self.taskbar)
        return 1, rect

    def monitor_at(self, x, y):
        return self.monitor


def test_strip_sits_above_the_taskbar_and_is_set_once():
    shell = FakeShell()
    strip = ReservedStrip(shell)
    assert strip.reserve(7, "bottom", SCREEN, 56) == (0, 976, 1920, 1032)
    assert strip.reserve(7, "bottom", SCREEN, 56) == (0, 976, 1920, 1032)
    assert shell.calls.count(ABM_NEW) == shell.calls.count(ABM_SETPOS) == 1
    assert strip.active


def test_strip_follows_edge_height_and_taskbar():
    shell = FakeShell()
    strip = ReservedStrip(shell)
    strip.reserve(7, "bottom", SCREEN, 56)
    assert strip.reserve(7, "bottom", SCREEN, 90) == (0, 942, 1920, 1032)
    assert strip.reserve(7, "top", SCREEN, 90) == (0, 0, 1920, 90)
    shell.taskbar = 100
    assert strip.reserve(7, "bottom", SCREEN, 90) == (0, 890, 1920, 980)


def test_strip_is_given_back_and_moves_to_a_new_window():
    shell = FakeShell()
    strip = ReservedStrip(shell)
    strip.reserve(7, "bottom", SCREEN, 56)
    strip.reserve(8, "bottom", SCREEN, 56)
    assert shell.known == {8}
    strip.release()
    strip.release()
    assert not shell.known and not strip.active and shell.calls.count(ABM_REMOVE) == 2


def test_strip_notices_that_explorer_restarted():
    shell = FakeShell()
    strip = ReservedStrip(shell)
    assert not strip.lost()
    strip.reserve(7, "bottom", SCREEN, 56)
    assert not strip.lost()
    shell.known.clear()
    assert strip.lost() and not strip.active
    strip.reserve(7, "bottom", SCREEN, 56)
    assert strip.active and shell.calls.count(ABM_SETPOS) == 2


def test_no_shell_reserves_nothing():
    strip = ReservedStrip.for_platform("offscreen")
    assert strip.monitor_at(0, 0) is None and strip.reserve(7, "top", SCREEN, 56) is None
    strip.release()
    assert not strip.lost() and not strip.active


def test_setting_is_on_by_default_and_checked():
    assert Settings().reserve_space
    assert not validate({"reserve_space": False}).reserve_space
    assert validate({"reserve_space": "no"}).reserve_space


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOREBUG_HOME", str(tmp_path))
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    QApplication.instance() or QApplication([])
    built = []

    def build(ratio=1, screen="", **settings):
        c = application.build(Settings(**settings), demo=True, screen=screen)
        c.persist = True
        size = c.bar.screen().geometry()
        c.shell = FakeShell((0, 0, size.width() * ratio, size.height() * ratio))
        c.strip = ReservedStrip(c.shell)
        built.append(c)
        c.place()
        assert not c.shell.known            # a bar that is not showing holds nothing
        c.bar.show()
        c.place()
        return c

    yield build
    for c in built:
        if c.dialog:
            c.dialog.close()
        c.shutdown()


@pytest.mark.parametrize("edge", ["bottom", "top"])
def test_bar_goes_where_windows_reserved(make, edge):
    c = make(edge=edge)
    screen, bar = c.bar.screen().geometry(), c.bar.geometry()
    assert bar.height() == c.model.height and bar.width() == screen.width()
    assert bar.top() == (0 if edge == "top" else screen.height() - 48 - bar.height())
    before = bar, c.shell.calls.count(ABM_SETPOS)
    c.place()
    assert (c.bar.geometry(), c.shell.calls.count(ABM_SETPOS)) == before
    area = c._areas()[0]
    assert not area.intersects(c.bar.geometry())
    assert area.bottom() == bar.top() - 1 if edge == "bottom" else area.top() == bar.bottom() + 1


def test_hide_and_quit_give_the_strip_back(make):
    c = make()
    c.set_hidden(True)
    c.place()
    assert not c.shell.known
    c.set_hidden(False)
    assert c.shell.known
    c.shutdown()
    assert not c.shell.known


def test_switching_it_off_gives_the_strip_back(make, tmp_path):
    c = make()
    c.open_settings()
    c.dialog.reserve_space.setChecked(False)
    c.dialog.apply()
    assert not c.shell.known and not load(tmp_path / "settings.json").reserve_space
    assert c.bar.geometry().bottom() == c.bar.screen().availableGeometry().bottom()


def test_strip_returns_after_explorer_restarts(make):
    c = make()
    c.shell.known.clear()
    c.housekeeping()
    assert c.shell.known and c.strip.active


def test_menu_lists_screens_and_moves_the_bar(make, tmp_path, monkeypatch):
    from scorebug.ui import settings_dialog
    choices = [("Primary screen", ""), ("Screen 1", "A"), ("Screen 2", "B")]
    for module in (application, settings_dialog):   # the test screen has no name of its own
        monkeypatch.setattr(module, "screen_choices", lambda chosen: choices)
    c = make(monitor="A")
    c.open_settings()
    c.menu.sync()
    c.menu.sync()                           # reopening must not repeat the list
    actions = c.menu.screen_menu.actions()
    assert [(a.text(), a.isChecked()) for a in actions] == [
        ("Primary screen", False), ("Screen 1", True), ("Screen 2", False)]
    actions[2].trigger()
    assert c.settings.monitor == "B" and load(tmp_path / "settings.json").monitor == "B"
    assert c.dialog.values().monitor == "B"


def test_choosing_a_screen_beats_the_command_line(make):
    c = make(screen="1")
    c.set_monitor("")
    assert c.screen_override == ""


def test_unplugged_screen_is_still_shown_as_the_choice(make):
    c = make(monitor="GONE")
    c.menu.sync()
    assert [a.text() for a in c.menu.screen_menu.actions() if a.isChecked()] == ["GONE (not connected)"]
