"""Up to four score bugs at once: opening, lining up, dragging, closing."""
from __future__ import annotations

import os
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from scorebug.demo import DemoFeed
from scorebug.model import Snapshot, State
from scorebug.settings import Settings, validate
from scorebug.ui import paint
from scorebug.ui.bugs import GAP, MOST, BugGroup

GAMES = [g for g in DemoFeed(lambda s: None).snapshot().games if g.state is State.LIVE][:6]
HD = QRect(0, 0, 1920, 1032)


@pytest.fixture(scope="module", autouse=True)
def app():
    return QApplication.instance() or QApplication([])


def group(count=0, areas=(HD,), position=None, layout="row", scale=1.0):
    made = BugGroup(lambda: paint.Ctx(s=scale), lambda: list(areas), position, layout)
    for game in GAMES[:count]:
        made.open(game)
    return made


def boxes(bugs):
    return [b.geometry() for b in bugs]


@pytest.mark.parametrize("layout", ["row", "block"])
@pytest.mark.parametrize("scale", [1.0, 1.6])
@pytest.mark.parametrize("position", [None, QPoint(1700, 1000), QPoint(0, 0)])
@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_they_fit_the_screen_and_never_overlap(layout, scale, position, count):
    bugs = group(count, position=position, layout=layout, scale=scale)
    found = boxes(bugs)
    assert len(found) == count and all(HD.contains(r) for r in found)
    assert not any(a.intersects(b) for i, a in enumerate(found) for b in found[:i])
    bugs.close_all()


def test_four_in_a_row_shrink_a_little_and_a_block_does_not():
    row, block = group(4), group(4, layout="block")
    assert len({r.top() for r in boxes(row)}) == 1 and 0.9 < row.latest.fit < 1
    assert [b.fit for b in block] == [1.0] * 4
    assert len({r.top() for r in boxes(block)}) == 2 == len({r.left() for r in boxes(block)})
    assert [b.fit for b in group(3)] == [1.0] * 3
    row.set_layout("block")
    assert row.latest.fit == 1.0


def test_a_fifth_takes_the_place_of_a_finished_game_then_the_oldest():
    bugs = group(MOST)
    second = GAMES[1]
    bugs.apply_snapshot(Snapshot((replace(second, state=State.FINAL),)))
    bugs.open(GAMES[4])
    assert len(bugs) == MOST and bugs.find(second.key) is None and bugs.find(GAMES[0].key)
    bugs.open(GAMES[5])
    assert bugs.find(GAMES[0].key) is None
    assert bugs.open(GAMES[5]) is bugs.latest and len(bugs) == MOST


def test_an_open_drawer_moves_the_row_below():
    bugs = group(4, layout="block")
    first, _, third, _ = bugs
    before = third.y()
    first.set_drawer(True)
    assert third.y() - before == first.height() - round(paint.BUG_H)
    assert third.y() == first.y() + first.height() + GAP


def test_dragging_one_moves_them_all_and_the_place_is_kept():
    bugs = group(3, position=QPoint(100, 100))
    saved = []
    bugs.moved_by_user.connect(saved.append)
    before = [b.pos() for b in bugs]
    second = bugs.order[1]
    start = second.mapToGlobal(QPoint(90, 40))
    QTest.mousePress(second, Qt.MouseButton.LeftButton, pos=QPoint(90, 40))
    for step in (QPoint(20, 10), QPoint(50, 60)):
        QTest.mouseMove(second, second.mapFromGlobal(start + step))
        bugs.place()                                    # an update in the middle of a drag
    QTest.mouseRelease(second, Qt.MouseButton.LeftButton, pos=second.mapFromGlobal(start + QPoint(50, 60)))
    assert [b.pos() for b in bugs] == [p + QPoint(50, 60) for p in before]
    assert saved == [bugs.order[0].pos()] == [bugs.anchor]
    bugs.close(bugs.order[0])
    assert bugs.order[0].pos() == bugs.anchor           # the rest close the gap


def test_dropped_on_another_screen_they_all_go_there():
    left = QRect(-1920, 0, 1920, 1080)
    bugs = group(2, areas=(HD, left), position=QPoint(100, 100))
    first = bugs.order[0]
    first._dragged = True
    bugs._drag(first, QPoint())
    first.move(QPoint(-900, 200))
    bugs._dropped(first)
    assert all(left.contains(r) for r in boxes(bugs))


def test_layout_is_a_checked_setting():
    assert Settings().bug_layout == "row"
    assert validate({"bug_layout": "block"}).bug_layout == "block"
    assert validate({"bug_layout": "pile"}).bug_layout == "row"
