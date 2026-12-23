"""Tray icon (drawn here, no third-party artwork) and the shared right-click menu."""
from __future__ import annotations

from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from . import theme

MENU_STYLE = f"""
QMenu {{ background: #171E25; color: {theme.TEXT}; border: 1px solid #38444F; padding: 4px; }}
QMenu::item {{ padding: 5px 26px 5px 22px; border-radius: 3px; }}
QMenu::item:selected {{ background: #2C3844; }}
QMenu::separator {{ height: 1px; background: #2A343D; margin: 4px 6px; }}
QMenu::indicator {{ width: 12px; height: 12px; left: 6px; }}
"""


def app_icon() -> QIcon:
    """A tiny scoreboard: red tab, two team rows, two scores."""
    icon = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 128, 256):
        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        u = size / 32
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1B242C"))
        p.drawRoundedRect(QRectF(0, 2 * u, 32 * u, 28 * u), 5 * u, 5 * u)
        p.setBrush(QColor(theme.LIVE_RED))
        p.drawRoundedRect(QRectF(0, 2 * u, 32 * u, 10 * u), 5 * u, 5 * u)
        p.drawRect(QRectF(0, 8 * u, 32 * u, 4 * u))
        for y, width, color in ((15.5, 14, theme.TEXT), (22.5, 11, theme.DIM)):
            p.setBrush(QColor(color))
            p.drawRect(QRectF(4 * u, y * u, width * u, 3.6 * u))
            p.setBrush(QColor(theme.GOLD if color == theme.TEXT else theme.DIM))
            p.drawRect(QRectF(22 * u, y * u, 6 * u, 3.6 * u))
        p.end()
        icon.addPixmap(pix)
    return icon


class OverlayMenu(QMenu):
    """Follow this game, My teams, Settings, Pause, Day, Screen, Score bugs, Refresh now, Hide, Quit (spec section 5)."""

    settings_requested = Signal()
    teams_requested = Signal()
    pause_toggled = Signal()
    day_chosen = Signal(str)
    screen_chosen = Signal(str)
    follow_toggled = Signal(str)
    refresh_requested = Signal()
    visibility_toggled = Signal()
    layout_chosen = Signal(str)
    close_bugs_requested = Signal()
    quit_requested = Signal()

    def __init__(self, state, screens, parent=None):
        """Both are read as the menu opens.

        ``state()`` returns (paused, day, hidden, layout of the score bugs); ``screens()`` returns the
        (label, name) choices and the name of the one in use.
        """
        super().__init__(parent)
        self._state = state
        self._screens = screens
        self.setStyleSheet(MENU_STYLE)
        self.target: tuple[str, str, bool] | None = None    # (key, name, followed) under the mouse
        self._follow_key = ""
        self.follow = self.addAction("Follow")
        self.follow.setCheckable(True)
        self.follow.setVisible(False)
        self.follow.triggered.connect(lambda: self.follow_toggled.emit(self._follow_key))
        self.addAction("My teams").triggered.connect(self.teams_requested)
        self.addAction("Settings…").triggered.connect(self.settings_requested)
        self.addSeparator()
        self.pause = self.addAction("Pause")
        self.pause.triggered.connect(self.pause_toggled)
        days = self.addMenu("Day")
        days.setStyleSheet(MENU_STYLE)
        group = QActionGroup(self)
        self.days: dict[str, QAction] = {}
        for key in ("yesterday", "today", "tomorrow"):
            action = days.addAction(key.capitalize())
            action.setCheckable(True)
            group.addAction(action)
            action.triggered.connect(lambda _=False, k=key: self.day_chosen.emit(k))
            self.days[key] = action
        self.screen_menu = self.addMenu("Screen")
        self.screen_menu.setStyleSheet(MENU_STYLE)
        self._screen_group = QActionGroup(self)
        self.bug_menu = self.addMenu("Score bugs")
        self.bug_menu.setStyleSheet(MENU_STYLE)
        shapes = QActionGroup(self)
        self.shapes: dict[str, QAction] = {}
        for key, text in (("row", "One row"), ("block", "Two by two")):
            action = self.bug_menu.addAction(text)
            action.setCheckable(True)
            shapes.addAction(action)
            action.triggered.connect(lambda _=False, k=key: self.layout_chosen.emit(k))
            self.shapes[key] = action
        self.bug_menu.addSeparator()
        self.bug_menu.addAction("Close all").triggered.connect(self.close_bugs_requested)
        self.addAction("Refresh now").triggered.connect(self.refresh_requested)
        self.addSeparator()
        self.hide_show = self.addAction("Hide")
        self.hide_show.triggered.connect(self.visibility_toggled)
        self.addAction("Quit").triggered.connect(self.quit_requested)
        self.aboutToShow.connect(self.sync)

    def sync(self) -> None:
        paused, day, hidden, layout = self._state()
        self.shapes[layout].setChecked(True)
        target, self.target = self.target, None     # the tray opens this menu with no game
        self.follow.setVisible(target is not None)
        if target:
            self._follow_key, name, followed = target
            self.follow.setText(f"Follow {name}")
            self.follow.setChecked(followed)
        self.pause.setText("Resume" if paused else "Pause")
        self.hide_show.setText("Show" if hidden else "Hide")
        self.days[day if day in self.days else "today"].setChecked(True)
        for action in self._screen_group.actions():     # screens come and go
            self._screen_group.removeAction(action)
            action.deleteLater()
        self.screen_menu.clear()
        choices, current = self._screens()
        for label, name in choices:
            action = self.screen_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(name == current)
            self._screen_group.addAction(action)
            action.triggered.connect(lambda _=False, n=name: self.screen_chosen.emit(n))


class Tray(QObject):
    def __init__(self, menu: OverlayMenu, parent=None):
        super().__init__(parent)
        self.icon = QSystemTrayIcon(app_icon(), self)
        self.icon.setToolTip("ScoreBug")
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(self._activated)
        self._menu = menu

    def _activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._menu.visibility_toggled.emit()

    def show(self) -> None:
        self.icon.show()

    def hide(self) -> None:
        self.icon.hide()
