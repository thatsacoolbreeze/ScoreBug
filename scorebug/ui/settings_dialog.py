"""The settings window: dark to match, usable from the keyboard."""
from __future__ import annotations

from dataclasses import replace
from typing import Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QSlider, QVBoxLayout)

from ..apisports import read_key
from ..leagues import LEAGUES
from ..model import Game
from ..settings import Settings, validate
from . import theme
from .tray import app_icon

SCALES = (0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6)
NAMES = {"NFL": "NFL", "NHL": "NHL", "NBA": "NBA", "MLB": "MLB",
         "NCAAF": "College football", "NCAAM": "College basketball",
         "WJC": "World Juniors"}
# the tick is drawn from a file so the boxes match the dark theme
_CHECK = (theme.FONT_DIR.parent / "check.svg").as_posix()

STYLE = f"""
QDialog {{ background: #10161C; }}
QWidget {{ color: {theme.TEXT}; }}
QLabel#heading {{ color: {theme.GOLD}; letter-spacing: 1px; }}
QLabel#hint {{ color: {theme.DIM}; }}
QScrollBar:vertical {{ background: transparent; width: 9px; margin: 1px; }}
QScrollBar::handle:vertical {{ background: #3A4651; border-radius: 4px; min-height: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QListWidget, QLineEdit, QComboBox {{
    background: #171E25; border: 1px solid #2F3A45; border-radius: 4px; padding: 3px 6px;
    selection-background-color: #31465C; }}
QListWidget {{ padding: 3px; outline: 0; }}
QListWidget::item {{ padding: 3px 2px; border-radius: 3px; }}
QListWidget::item:selected {{ background: #2C3A49; color: {theme.TEXT}; }}
QListWidget:focus, QLineEdit:focus, QComboBox:focus {{ border-color: #6C8CB0; }}
QComboBox QAbstractItemView {{ background: #171E25; selection-background-color: #31465C; }}
QPushButton {{ background: #232D37; border: 1px solid #38444F; border-radius: 4px;
    padding: 5px 14px; }}
QPushButton:hover {{ background: #2D3944; }}
QPushButton:focus {{ border-color: #8FB2DA; }}
QPushButton:default {{ background: #C4002A; border-color: {theme.LIVE_RED}; }}
QCheckBox {{ spacing: 7px; }}
QCheckBox::indicator, QListWidget::indicator {{ width: 14px; height: 14px; border-radius: 3px;
    border: 1px solid #5A6774; background: #171E25; }}
QCheckBox::indicator:checked, QListWidget::indicator:checked {{
    background: #C4002A; border-color: {theme.LIVE_RED}; image: url("{_CHECK}"); }}
QCheckBox:focus {{ color: {theme.GOLD}; }}
QSlider::groove:horizontal {{ height: 4px; background: #2F3A45; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {theme.LIVE_RED}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; margin: -6px 0; border-radius: 7px;
    background: {theme.TEXT}; }}
"""


def _swatch(color: str, alt: str) -> QPixmap:
    pix = QPixmap(8, 14)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.fillRect(2, 0, 4, 14, theme.chip_color(color, alt))
    p.end()
    return pix


def _heading(text: str) -> QLabel:
    label = QLabel(text.upper())
    label.setObjectName("heading")
    label.setFont(theme.font("bold", 16, 1.0))
    return label


def _combo(choices: Iterable[tuple[str, object]], current) -> QComboBox:
    box = QComboBox()
    for text, data in choices:
        box.addItem(text, data)
    box.setCurrentIndex(max(0, box.findData(current)))
    return box


def screen_choices(chosen: str) -> list[tuple[str, str]]:
    """(label, screen name) for every screen, and for a chosen one that is unplugged."""
    screens = [("Primary screen", "")]
    screens += [(f"Screen {i + 1}  ({sc.size().width()} × {sc.size().height()})", sc.name())
                for i, sc in enumerate(QGuiApplication.screens())]
    if chosen not in [name for _, name in screens]:
        screens.append((f"{chosen} (not connected)", chosen))
    return screens


class SettingsDialog(QDialog):
    applied = Signal(object)        # a new Settings
    preview_requested = Signal(bool)    # show the scoring animation, with the horn or not

    def __init__(self, settings: Settings, games: Iterable[Game] = (), parent=None):
        super().__init__(parent)
        self.setWindowTitle("ScoreBug settings")
        self.setWindowIcon(app_icon())
        self.setFont(theme.font("medium", 16))
        self.setStyleSheet(STYLE)
        self._base = settings
        self._favourites: dict[str, None] = dict.fromkeys(settings.favourites)
        self._teams: dict[str, tuple[str, str, str]] = {}
        self.add_teams(games, rebuild=False)

        columns = QHBoxLayout()
        columns.setSpacing(18)
        columns.addLayout(self._leagues_column(settings), 3)
        columns.addLayout(self._teams_column(), 4)
        columns.addLayout(self._display_column(settings), 4)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Apply
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.apply)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setDefault(True)

        for button in buttons.buttons():
            button.setFont(self.font())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(14)
        layout.addLayout(columns)
        layout.addWidget(buttons)
        self._rebuild_teams()
        # as tall as the other fields, so the groove sits on its label's centre line
        self.motion.ensurePolished()
        self.scroll_speed.setFixedHeight(self.motion.sizeHint().height())
        self.resize(760, 430)

    # ------------------------------------------------------------- columns
    def _leagues_column(self, settings: Settings) -> QVBoxLayout:
        column = QVBoxLayout()
        column.addWidget(_heading("Leagues"))
        self.leagues = QListWidget()
        self.leagues.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.leagues.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        order = list(settings.leagues) + [k for k in LEAGUES if k not in settings.leagues]
        for key in order:
            name = NAMES.get(key, key)
            if LEAGUES[key].source == "apisports" and not read_key():
                name += " (needs a key)"
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if key in settings.leagues
                               else Qt.CheckState.Unchecked)
            self.leagues.addItem(item)
        self.leagues.setCurrentRow(0)
        column.addWidget(self.leagues)
        row = QHBoxLayout()
        for text, step in (("Move up", -1), ("Move down", 1)):
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, s=step: self.move_league(s))
            row.addWidget(button)
        column.addLayout(row)
        hint = QLabel("Order here is the order on the bar.")
        hint.setObjectName("hint")
        column.addWidget(hint)
        return column

    def _teams_column(self) -> QVBoxLayout:
        column = QVBoxLayout()
        column.addWidget(_heading("Favourite teams"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search, or type NFL:BUF and press Enter")
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self.add_typed)
        column.addWidget(self.search)
        self.teams = QListWidget()
        self.teams.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.teams.itemChanged.connect(self._team_toggled)
        column.addWidget(self.teams)
        hint = QLabel("Favourites stay at the front of the bar. Teams appear as their games load. "
                      "To follow one game, right-click it on the bar.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        column.addWidget(hint)
        return column

    def _display_column(self, s: Settings) -> QVBoxLayout:
        column = QVBoxLayout()
        column.addWidget(_heading("Display"))
        form = QFormLayout()
        form.setVerticalSpacing(8)
        form.setHorizontalSpacing(10)
        self.motion = _combo((("Flip pages", "pages"), ("Scroll", "scroll")), s.motion)
        self.page_seconds = _combo([(f"{n} seconds", n) for n in range(4, 31)], s.page_seconds)
        self.scroll_speed = QSlider(Qt.Orientation.Horizontal)
        self.scroll_speed.setRange(1, 5)
        self.scroll_speed.setPageStep(1)
        self.scroll_speed.setValue(s.scroll_speed)
        self.edge = _combo((("Bottom", "bottom"), ("Top", "top")), s.edge)
        self.monitor = _combo(screen_choices(s.monitor), s.monitor)
        nearest = min(SCALES, key=lambda v: abs(v - s.scale))
        self.scale = _combo([(f"{round(v * 100)}%", v) for v in SCALES], nearest)
        self.day = _combo((("Yesterday", "yesterday"), ("Today", "today"),
                           ("Tomorrow", "tomorrow")), s.day)
        form.addRow("Motion", self.motion)
        form.addRow("Each page", self.page_seconds)
        form.addRow("Scroll speed", self.scroll_speed)
        form.addRow("Screen edge", self.edge)
        form.addRow("Monitor", self.monitor)
        form.addRow("Size", self.scale)
        form.addRow("Day", self.day)
        column.addLayout(form)
        column.addSpacing(6)
        self.show_odds = QCheckBox("Show betting odds")
        self.score_alerts = QCheckBox("Flash score alerts")
        self.splash = QCheckBox("Scoring animation")
        self.horn = QCheckBox("Horn when my team scores")
        self.close_alerts = QCheckBox("Alert when a game is close late")
        self.auto_open = QCheckBox("Open my games when they start")
        self.use_24h = QCheckBox("24-hour clock")
        self.reserve_space = QCheckBox("Keep maximized windows clear of the bar")
        for box_, value in ((self.show_odds, s.show_odds), (self.score_alerts, s.score_alerts),
                            (self.splash, s.splash), (self.horn, s.horn),
                            (self.close_alerts, s.close_alerts), (self.auto_open, s.auto_open),
                            (self.use_24h, s.use_24h), (self.reserve_space, s.reserve_space)):
            box_.setChecked(value)
            if box_ is self.splash:
                row = QHBoxLayout()
                row.addWidget(box_)
                row.addStretch()
                self.preview = QPushButton("Show me")
                self.preview.setAutoDefault(False)
                self.preview.clicked.connect(
                    lambda: self.preview_requested.emit(self.horn.isChecked()))
                row.addWidget(self.preview)
                column.addLayout(row)
            else:
                column.addWidget(box_)
        self.horn.setEnabled(s.splash)
        self.splash.toggled.connect(self.horn.setEnabled)
        column.addStretch()
        self.motion.currentIndexChanged.connect(self._motion_changed)
        self._motion_changed()
        return column

    def _motion_changed(self) -> None:
        scrolling = self.motion.currentData() == "scroll"
        self.scroll_speed.setEnabled(scrolling)
        self.page_seconds.setEnabled(not scrolling)

    # ------------------------------------------------------------- leagues
    def move_league(self, step: int) -> None:
        row = self.leagues.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < self.leagues.count():
            return
        self.leagues.insertItem(target, self.leagues.takeItem(row))
        self.leagues.setCurrentRow(target)

    def chosen_leagues(self) -> list[str]:
        items = (self.leagues.item(i) for i in range(self.leagues.count()))
        return [i.data(Qt.ItemDataRole.UserRole) for i in items
                if i.checkState() == Qt.CheckState.Checked]

    # ------------------------------------------------------------- teams
    def add_teams(self, games: Iterable[Game], rebuild: bool = True) -> None:
        """Remember every team seen; called again as new scores arrive."""
        before = len(self._teams)
        for game in games:
            for team in (game.away, game.home):
                self._teams[f"{game.league}:{team.abbr.upper()}"] = (
                    team.full_name or team.name, team.color, team.alt_color)
        if rebuild and len(self._teams) != before:
            self._rebuild_teams()

    def _rebuild_teams(self) -> None:
        self.teams.blockSignals(True)
        self.teams.clear()
        keys = list(self._favourites) + sorted(k for k in self._teams if k not in self._favourites)
        for key in keys:
            league, _, abbr = key.partition(":")
            name, color, alt = self._teams.get(key, ("", "#4A5560", "#C8D0D6"))
            item = QListWidgetItem(f"{NAMES_SHORT.get(league, league)}   {abbr}   {name}".rstrip())
            item.setIcon(_swatch(color, alt))
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if key in self._favourites
                               else Qt.CheckState.Unchecked)
            self.teams.addItem(item)
        self.teams.blockSignals(False)
        self._filter(self.search.text())

    def _filter(self, text: str) -> None:
        words = text.lower().replace(":", " ").split()
        for i in range(self.teams.count()):
            item = self.teams.item(i)
            haystack = f"{item.text()} {item.data(Qt.ItemDataRole.UserRole)}".lower()
            item.setHidden(not all(w in haystack for w in words))

    def _team_toggled(self, item: QListWidgetItem) -> None:
        key = item.data(Qt.ItemDataRole.UserRole)
        if item.checkState() == Qt.CheckState.Checked:
            self._favourites[key] = None
        else:
            self._favourites.pop(key, None)

    def add_typed(self) -> None:
        """Accept free text such as NFL:BUF for a team not playing today."""
        key = self.search.text().strip().upper().replace(" ", "")
        league, _, abbr = key.partition(":")
        if league == "CFB":
            league = "NCAAF"
        elif league == "CBB":
            league = "NCAAM"
        if league not in LEAGUES or not 1 <= len(abbr) <= 6:
            return
        self._favourites[f"{league}:{abbr}"] = None
        self.search.clear()
        self._rebuild_teams()

    # ------------------------------------------------------------- result
    def values(self) -> Settings:
        new = replace(
            self._base,
            leagues=self.chosen_leagues() or list(self._base.leagues),
            favourites=list(self._favourites),
            motion=self.motion.currentData(), edge=self.edge.currentData(),
            monitor=self.monitor.currentData(), scale=self.scale.currentData(),
            page_seconds=self.page_seconds.currentData(), scroll_speed=self.scroll_speed.value(),
            show_odds=self.show_odds.isChecked(), score_alerts=self.score_alerts.isChecked(),
            splash=self.splash.isChecked(), horn=self.horn.isChecked(),
            close_alerts=self.close_alerts.isChecked(), auto_open=self.auto_open.isChecked(),
            use_24h=self.use_24h.isChecked(), reserve_space=self.reserve_space.isChecked())
        checked = validate(vars(new))
        checked.day = self.day.currentData()
        checked.bug_pos = self._base.bug_pos
        return checked

    def rebase(self, settings: Settings) -> None:
        """Settings changed elsewhere (bug dragged, day, screen or game picked from the menu)."""
        if settings.monitor != self._base.monitor:
            self.monitor.clear()
            for label, name in screen_choices(settings.monitor):
                self.monitor.addItem(label, name)
            self.monitor.setCurrentIndex(self.monitor.findData(settings.monitor))
        self._base = replace(self._base, bug_pos=settings.bug_pos, monitor=settings.monitor,
                             followed=list(settings.followed), bug_layout=settings.bug_layout,
                             replay_speed=settings.replay_speed)
        self.day.setCurrentIndex(self.day.findData(settings.day))

    def apply(self) -> None:
        new = self.values()
        self._base = new
        self.applied.emit(new)

    def _ok(self) -> None:
        self.apply()
        self.accept()

    def keyPressEvent(self, event) -> None:
        # Enter in the search box adds a team; it must not press OK as well.
        if self.search.hasFocus() and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            return
        super().keyPressEvent(event)


NAMES_SHORT = {k: v.label for k, v in LEAGUES.items()}
