"""Mouse, wheel and menu, driven with synthetic events through the real windows."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QContextMenuEvent, QCursor, QEnterEvent, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from scorebug import app as application
from scorebug.demo import DemoFeed
from scorebug.settings import Settings
from scorebug.ui import paint, theme
from scorebug.ui.bar import HOLD_SECONDS

LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
NONE = Qt.KeyboardModifier.NoModifier


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    theme.load_fonts()
    return instance


@pytest.fixture
def snap():
    return DemoFeed(lambda s: None).snapshot()


@pytest.fixture
def make(app, snap, tmp_path, monkeypatch):
    monkeypatch.setenv("SCOREBUG_HOME", str(tmp_path))
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    built = []

    def build(**settings):
        settings.setdefault("leagues", ["NFL", "NHL"])
        c = application.build(Settings(**settings), demo=True)
        built.append(c)
        c.place()
        c.bar.show()
        c.on_snapshot(snap)
        return c

    yield build
    for c in built:
        c.menu.close()
        c.shutdown()


def enter(widget, pos=QPointF(5, 5)):
    where = QPointF(widget.mapToGlobal(pos.toPoint()))
    QApplication.sendEvent(widget, QEnterEvent(pos, pos, where))


def leave(widget):
    QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))


def mouse(widget, kind, global_pos: QPoint, button=LEFT, buttons=LEFT):
    local = QPointF(widget.mapFromGlobal(global_pos))
    QApplication.sendEvent(widget, QMouseEvent(kind, local, QPointF(global_pos), button, buttons,
                                               NONE))


def wheel(widget, delta: int):
    at = QPointF(400, 20)
    QApplication.sendEvent(widget, QWheelEvent(
        at, QPointF(widget.mapToGlobal(at.toPoint())), QPoint(), QPoint(0, delta),
        Qt.MouseButton.NoButton, NONE, Qt.ScrollPhase.NoScrollPhase, False))


def cell_centre(c, key: str) -> QPoint:
    return dict(c.model.cell_rects())[key].center().toPoint()


def control(c, name: str) -> QPoint:
    return paint.control_rects(c.bar.rect().toRectF(), c.model.ctx())[name].center().toPoint()


def click(widget, pos: QPoint):
    QTest.mouseClick(widget, LEFT, NONE, pos)


def test_hover_holds_the_page_and_the_buttons_work(make):
    c = make()
    bar, model = c.bar, c.model
    assert bar._page_timer.isActive()
    enter(bar)
    assert not bar._page_timer.isActive()
    click(bar, control(c, "next"))
    assert model.page == 1
    bar._end_flip()
    click(bar, control(c, "prev"))
    assert model.page == 0
    bar._end_flip()
    click(bar, control(c, "settings"))
    assert c.dialog is not None and c.dialog.isVisible()
    c.dialog.reject()
    click(bar, control(c, "hide"))
    assert c.hidden and not bar.isVisible()
    c.set_hidden(False)
    enter(bar)
    leave(bar)
    assert bar._page_timer.isActive()


def test_a_forgotten_mouse_does_not_hold_the_page_for_good(make, monkeypatch):
    c = make()
    bar, now, at = c.bar, [100.0], [c.bar.mapToGlobal(QPoint(300, 20))]
    c.model.clock = lambda: now[0]
    monkeypatch.setattr(QCursor, "pos", lambda: at[0])
    enter(bar)
    assert not bar._page_timer.isActive() and bar._hover_timer.isActive()
    now[0] += HOLD_SECONDS - 1
    bar._check_pointer()
    assert not bar._page_timer.isActive()
    now[0] += 1
    bar._check_pointer()                            # lying still: the pages go on
    assert bar._page_timer.isActive() and bar._hover
    at[0] = at[0] + QPoint(5, 0)
    bar._check_pointer()                            # in use again
    assert not bar._page_timer.isActive()
    at[0] = bar.mapToGlobal(QPoint(300, -200))
    bar._check_pointer()                            # gone, and Windows never said so
    assert bar._page_timer.isActive() and not bar._hover and not bar._hover_timer.isActive()


def test_buttons_are_not_there_to_click_without_hover(make):
    c = make()
    click(c.bar, control(c, "hide"))
    assert not c.hidden


def test_wheel_changes_page_one_notch_at_a_time(make):
    c = make()
    wheel(c.bar, -120)
    assert c.model.page == 1
    c.bar._end_flip()
    wheel(c.bar, 120)
    assert c.model.page == 0
    c.bar._end_flip()
    for _ in range(3):
        wheel(c.bar, -40)           # a touchpad: three small pieces make one notch
    assert c.model.page == 1


def test_wheel_moves_the_scrolling_strip(make):
    c = make(motion="scroll")
    wheel(c.bar, -120)
    assert c.model.offset == pytest.approx(paint.CELL_W)


def test_click_opens_the_bug_then_closes_it(make):
    c = make()
    click(c.bar, cell_centre(c, "NFL:1002"))
    assert c.bug.isVisible() and c.bug.key == "NFL:1002"
    click(c.bar, cell_centre(c, "NFL:1001"))
    assert c.bug.isVisible() and c.bug.key == "NFL:1001"
    assert c.model.selected == {"NFL:1001", "NFL:1002"}         # side by side
    click(c.bar, cell_centre(c, "NFL:1001"))
    assert c.bug.key == "NFL:1002" and c.model.selected == {"NFL:1002"}
    click(c.bar, cell_centre(c, "NFL:1002"))
    assert not c.bug.isVisible() and not c.model.selected


def test_bug_drawer_and_close_button(make):
    c = make()
    c.toggle_bug("NFL:1001")
    rects = paint.bug_hit_rects(c.bug.ctx())
    click(c.bug, rects["toggle"].center().toPoint())
    assert c.bug.drawer and c.bug.height() > paint.BUG_H
    click(c.bug, rects["toggle"].center().toPoint())
    assert not c.bug.drawer
    enter(c.bug)
    click(c.bug, rects["close"].center().toPoint())
    assert not c.bug.isVisible() and not c.model.selected


def drag(c, delta: QPoint, during=None):
    start = c.bug.mapToGlobal(QPoint(90, 40))
    mouse(c.bug, QEvent.Type.MouseButtonPress, start)
    mouse(c.bug, QEvent.Type.MouseMove, start + delta, Qt.MouseButton.NoButton)
    if during:
        during()
    mouse(c.bug, QEvent.Type.MouseButtonRelease, start + delta, buttons=Qt.MouseButton.NoButton)


def test_drag_moves_the_bug_and_remembers_it(make, tmp_path):
    c = make()
    c.persist = True
    c.toggle_bug("NFL:1001")
    before = c.bug.pos()
    drag(c, QPoint(-60, 70))
    assert c.bug.pos() == before + QPoint(-60, 70)
    assert c.settings.bug_pos == [c.bug.x(), c.bug.y()]
    assert (tmp_path / "settings.json").exists()


def test_new_scores_do_not_snatch_the_bug_during_a_drag(make, snap):
    from dataclasses import replace
    from scorebug.model import Snapshot
    c = make()
    c.toggle_bug("NFL:1001")
    before = c.bug.pos()
    newer = Snapshot(tuple(replace(g, away_score=31) if g.key == "NFL:1001" else g
                           for g in snap.games), snap.leagues)
    held = []

    def update():
        c.on_snapshot(newer)
        held.append(c.bug.pos())

    drag(c, QPoint(-100, 100), update)
    assert held == [before + QPoint(-100, 100)]
    assert c.bug.pos() == before + QPoint(-100, 100)


def free_of_bar(c) -> bool:
    screen = c.bar.screen().availableGeometry()
    return screen.contains(c.bug.geometry()) and not c.bug.geometry().intersects(c.bar.geometry())


@pytest.mark.parametrize("edge", ["bottom", "top"])
def test_bug_never_rests_on_the_bar(make, edge):
    c = make(edge=edge)
    c.toggle_bug("NFL:1001")
    assert free_of_bar(c)                                   # default position
    toward = 5000 if edge == "bottom" else -5000
    drag(c, QPoint(0, toward))
    assert free_of_bar(c)                                   # dropped onto the bar
    screen = c.bar.screen().availableGeometry()
    edge_y = screen.bottom() - c.bug.height() + 1 if edge == "bottom" else screen.top()
    assert c.bug.y() == edge_y + (-c.model.height if edge == "bottom" else c.model.height)
    c.bug.set_drawer(True)
    assert free_of_bar(c)


@pytest.mark.parametrize("edge, saved", [("bottom", [100, 5000]), ("top", [100, 0])])
def test_restored_position_is_moved_off_the_bar(make, edge, saved):
    c = make(edge=edge, bug_pos=saved)
    c.toggle_bug("NFL:1001")
    assert free_of_bar(c)


def test_right_click_opens_the_menu_on_bar_and_bug(make):
    c = make()
    for widget in (c.bar, c.bug):
        if widget is c.bug:
            c.toggle_bug("NFL:1001")
        QTest.mouseClick(widget, RIGHT, NONE, QPoint(150, 20))
        assert c.menu.isVisible()
        c.menu.close()


def action(c, text: str):
    c.menu.sync()
    return next(a for a in c.menu.actions() if a.text() == text)


def test_menu_pause_and_resume(make):
    c = make()
    action(c, "Pause").trigger()
    assert c.paused and not c.bar._page_timer.isActive()
    action(c, "Resume").trigger()
    assert not c.paused and c.bar._page_timer.isActive()


def test_menu_day(make):
    c = make()
    c.toggle_bug("NFL:1001")
    c.menu.days["tomorrow"].trigger()
    assert c.settings.day == "tomorrow" and not c.bug.isVisible()
    c.menu.sync()
    assert c.menu.days["tomorrow"].isChecked()


def test_menu_hide_and_show_keep_the_bug(make):
    c = make()
    c.toggle_bug("NFL:1001")
    c.bug.set_drawer(True)
    where = c.bug.pos()
    action(c, "Hide").trigger()
    assert not c.bar.isVisible() and not c.bug.isVisible()
    c.set_hidden(True)                      # asked twice: must not forget the bug
    action(c, "Show").trigger()
    assert c.bar.isVisible() and c.bug.isVisible()
    assert c.bug.drawer and c.bug.pos() == where and c.bug.key == "NFL:1001"


def test_without_a_tray_hide_does_nothing(make, monkeypatch):
    c = make()
    c.toggle_bug("NFL:1001")
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False))
    c.set_hidden(True)
    assert c.bar.isVisible() and c.bug.isVisible() and not c.hidden


def test_menu_quit(make, monkeypatch):
    c = make()
    quits = []
    monkeypatch.setattr(QApplication.instance(), "quit", lambda: quits.append(True), raising=False)
    action(c, "Quit").trigger()
    assert quits and c._stopped and not c.bar.isVisible()


def test_scroll_speed_slider_lines_up_with_its_label(app, snap):
    from PySide6.QtWidgets import QFormLayout
    from scorebug.ui.settings_dialog import SettingsDialog
    dialog = SettingsDialog(Settings(motion="scroll"), snap.games)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    dialog.show()
    app.processEvents()
    form = dialog.findChild(QFormLayout)
    label = form.labelForField(dialog.scroll_speed)
    assert abs(label.geometry().center().y() - dialog.scroll_speed.geometry().center().y()) <= 1
    dialog.close()


def test_removing_a_league_closes_its_bug(make):
    from dataclasses import replace
    c = make()
    c.toggle_bug("NFL:1001")
    c.apply_settings(replace(c.settings, leagues=["NHL"]))
    assert not c.bug.isVisible() and c.bug.game is None and not c.model.selected


@pytest.mark.parametrize("wanted", ["\u00b2", "9" * 5000, "0", "nonsense"])
def test_odd_monitor_names_fall_back_to_the_primary(make, wanted):
    c = make(monitor=wanted)
    assert c._screens()[0] is QApplication.primaryScreen()
    c.screen_override = wanted
    assert c._screens()[0] is QApplication.primaryScreen()


def test_only_one_of_two_copies_takes_the_lock(app, tmp_path, monkeypatch):
    monkeypatch.setenv("SCOREBUG_HOME", str(tmp_path))
    woken = []
    monkeypatch.setattr(application, "signal_running", lambda name: woken.append(name) or True)
    first = application.acquire_instance("x")
    assert first is not None and first.isLocked()
    assert application.acquire_instance("x") is None and woken == ["x"]
    first.unlock()
    again = application.acquire_instance("x")
    assert again is not None
    again.unlock()


def test_a_lock_left_by_a_crashed_copy_is_taken_over(app, tmp_path, monkeypatch):
    import subprocess
    import sys
    monkeypatch.setenv("SCOREBUG_HOME", str(tmp_path))
    crash = ("import os, sys; from PySide6.QtCore import QLockFile; "
             "lock = QLockFile(sys.argv[1]); assert lock.tryLock(0); os._exit(0)")
    subprocess.run([sys.executable, "-c", crash, str(tmp_path / "scorebug.lock")], check=True)
    assert (tmp_path / "scorebug.lock").exists()
    lock = application.acquire_instance("x", wait=0)
    assert lock is not None and lock.isLocked()
    lock.unlock()
