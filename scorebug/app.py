"""Puts the feed, the logos, the settings and the windows together."""
from __future__ import annotations

import argparse
import dataclasses
import getpass
import hashlib
import logging
import logging.handlers
import math
import sys
import threading
import time
import traceback
from datetime import date, timedelta

from PySide6.QtCore import QLockFile, QObject, QPoint, QPointF, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from . import apisports
from . import settings as settings_io
from .closegames import CloseWatch
from .model import Game, Snapshot, State
from .slate import is_favourite
from .ui import paint, theme
from .ui.appbar import ReservedStrip
from .ui.bar import BarModel, BarWidget, keep_on_top
from .ui.bug import BugWidget
from .ui.settings_dialog import SettingsDialog, screen_choices
from .ui.tray import OverlayMenu, Tray, app_icon

log = logging.getLogger("scorebug")


def day_value(day: str, today: date | None = None) -> date | None:
    """settings.day as the service wants it: None follows ESPN's current slate."""
    offset = {"yesterday": -1, "tomorrow": 1}.get(day)
    return None if offset is None else (today or date.today()) + timedelta(days=offset)


# =================================================================== logging
def setup_logging() -> None:
    """Rotating log in the data folder; unexpected errors are recorded, once each."""
    try:
        folder = settings_io.data_dir() / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        handler: logging.Handler = logging.handlers.RotatingFileHandler(
            folder / "scorebug.log", maxBytes=512_000, backupCount=3, encoding="utf-8")
    except OSError:
        handler = logging.NullHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)

    seen: dict[str, int] = {}

    def record(kind, value, tb) -> None:
        text = "".join(traceback.format_exception(kind, value, tb))
        key = "".join(traceback.format_tb(tb)) + kind.__name__
        seen[key] = seen.get(key, 0) + 1
        # a fault inside painting would repeat many times a second: log it once
        if seen[key] == 1 or seen[key] % 1000 == 0:
            log.error("unhandled error (seen %d times)\n%s", seen[key], text)

    sys.excepthook = record
    threading.excepthook = lambda a: record(a.exc_type, a.exc_value, a.exc_traceback)


# =================================================================== single instance
def server_name() -> str:
    try:
        user = getpass.getuser()
    except (OSError, KeyError, ImportError):
        user = ""
    seed = f"{user}|{settings_io.data_dir()}".encode("utf-8", "replace")
    return "ScoreBug2-" + hashlib.sha1(seed).hexdigest()[:12]


def signal_running(name: str) -> bool:
    """Ask a running copy to show itself. False if there is none."""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(400):
        return False
    socket.write(b"show\n")
    socket.waitForBytesWritten(400)
    socket.disconnectFromServer()
    return True


def acquire_instance(name: str, wait: float = 3.0) -> QLockFile | None:
    """The lock that makes this the only copy, or None after waking the other one.

    Two copies started together cannot both take the file, so only the winner
    opens the local server. A lock left by a crashed copy is taken over.
    """
    folder = settings_io.data_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    lock = QLockFile(str(folder / "scorebug.lock"))
    lock.setStaleLockTime(0)        # stale means the owner has gone, not that it is old
    if lock.tryLock(100) or lock.error() != QLockFile.LockError.LockFailedError:
        return lock                 # an unwritable folder must not stop the app
    deadline = time.monotonic() + wait
    while not signal_running(name) and time.monotonic() < deadline:
        time.sleep(0.1)             # the winner may not be listening yet
    return None


# =================================================================== controller
class Controller(QObject):
    snapshot_ready = Signal(object)     # from the feed's worker thread
    logo_ready = Signal(str)            # from a logo worker thread

    def __init__(self, settings, *, feed_factory, logo_store=None, screen: str = "",
                 tray: bool = True):
        """``feed_factory(on_snapshot, leagues, day)`` builds the score feed."""
        super().__init__()
        theme.load_fonts()
        self.settings = settings
        self.screen_override = screen
        self.logo_store = logo_store
        self.logos = paint.LogoCache(logo_store)
        self.persist = True             # the demo never rewrites the user's settings
        self.hidden = False
        self.paused = False
        self._bug_was_open = False
        self.dialog: SettingsDialog | None = None
        self._snapshot: Snapshot | None = None
        self._close = CloseWatch()
        self._started: set[str] = set()     # my games whose start has been dealt with
        self._today = date.today()
        self._stopped = False

        self.model = BarModel(settings, self.logos)
        self.bar = BarWidget(self.model)
        position = QPoint(*settings.bug_pos) if settings.bug_pos else None
        self.bug = BugWidget(self._bug_ctx, self._areas, position)
        self.strip = ReservedStrip.for_platform(QGuiApplication.platformName())
        self.menu = OverlayMenu(lambda: (self.paused, self.settings.day, self.hidden),
                                self._screen_menu)
        self.tray = Tray(self.menu, self) if tray else None

        self.snapshot_ready.connect(self.on_snapshot, Qt.ConnectionType.QueuedConnection)
        self.logo_ready.connect(self.on_logo, Qt.ConnectionType.QueuedConnection)
        self.bar.game_clicked.connect(self.toggle_bug)
        self.bar.menu_requested.connect(self._bar_menu)
        self.bug.menu_requested.connect(lambda at: self.show_menu(at, self.bug.key))
        self.bar.settings_requested.connect(self.open_settings)
        self.bar.hide_requested.connect(lambda: self.set_hidden(True))
        self.bug.closed.connect(self._bug_closed)
        self.bug.moved_by_user.connect(self._bug_moved)
        self.menu.settings_requested.connect(self.open_settings)
        self.menu.pause_toggled.connect(lambda: self.set_paused(not self.paused))
        self.menu.day_chosen.connect(self.set_day)
        self.menu.screen_chosen.connect(self.set_monitor)
        self.menu.follow_toggled.connect(self.toggle_follow)
        self.menu.refresh_requested.connect(self.refresh_now)
        self.menu.visibility_toggled.connect(lambda: self.set_hidden(not self.hidden))
        self.menu.quit_requested.connect(self.quit)

        self._set_focus()
        self.feed = feed_factory(self.snapshot_ready.emit, list(settings.leagues),
                                 day_value(settings.day))

        # several screen changes arrive together: place once they have settled
        self._placer = QTimer(self)
        self._placer.setSingleShot(True)
        self._placer.setInterval(150)
        self._placer.timeout.connect(self.place)
        app = QGuiApplication.instance()
        app.screenAdded.connect(self._screen_added)
        app.screenRemoved.connect(lambda _: self._placer.start())
        app.primaryScreenChanged.connect(lambda _: self._placer.start())
        for screen_ in app.screens():
            self._watch(screen_)

        self._topmost = QTimer(self)
        self._topmost.setInterval(5000)
        self._topmost.timeout.connect(self._stay_on_top)
        self._housekeeping = QTimer(self)
        self._housekeeping.setInterval(15_000)
        self._housekeeping.timeout.connect(self.housekeeping)

        self._server: QLocalServer | None = None

    # -------------------------------------------------------------- life
    def start(self) -> None:
        self.place()
        self.bar.show()
        self.place()                    # the window now knows its real pixel density
        if self.tray:
            self.tray.show()
        self._topmost.start()
        self._housekeeping.start()
        self.feed.start()

    def listen(self, name: str) -> None:
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not self._server.listen(name):
            QLocalServer.removeServer(name)
            self._server.listen(name)
        self._server.newConnection.connect(self._second_start)

    def _second_start(self) -> None:
        while connection := self._server.nextPendingConnection():
            connection.disconnected.connect(connection.deleteLater)
            self.set_hidden(False)

    def shutdown(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        for timer in (self._topmost, self._housekeeping, self._placer):
            timer.stop()
        for step in (self.feed.stop, getattr(self.logo_store, "close", None),
                     self._server.close if self._server else None,
                     self.tray.hide if self.tray else None,
                     self.strip.release, self.bar.hide, self.bug.hide):
            if step:
                try:
                    step()
                except Exception:
                    log.exception("error while closing")

    def quit(self) -> None:
        self.shutdown()
        QApplication.instance().quit()

    # -------------------------------------------------------------- data
    def on_snapshot(self, snapshot: Snapshot) -> None:
        close = self._close.check(snapshot)     # kept up to date even while switched off
        if close and self.settings.close_alerts:
            snapshot = dataclasses.replace(snapshot, events=snapshot.events + close)
        self._snapshot = snapshot
        self.bar.apply_snapshot(snapshot)
        self.bug.apply_snapshot(snapshot, self.settings.score_alerts)
        if self.dialog:
            self.dialog.add_teams(snapshot.games)
        self._open_started(snapshot)

    def _open_started(self, snapshot: Snapshot) -> None:
        """Open the score bug by itself, once, when one of my games is under way."""
        if self.hidden or not self.settings.auto_open:
            return
        cached = {s.league for s in snapshot.leagues if s.from_cache}
        mine = set(self.settings.favourites) | set(self.settings.followed)
        fresh = [g for g in snapshot.games
                 if g.state is State.LIVE and g.league not in cached
                 and g.league in self.settings.leagues
                 and g.key not in self._started and is_favourite(g, mine)]
        if not fresh:
            return
        self._started.update(g.key for g in fresh)
        shown = self.bug.game if self.bug.isVisible() else None
        if shown is None or shown.state is not State.LIVE:  # never take a live game away
            self._open_bug(min(fresh, key=lambda g: g.key not in self.settings.followed))

    def on_logo(self, url: str) -> None:
        self.model.logo_ready(url)
        self.bar.update()
        self.bug.update()

    def refresh_now(self) -> None:
        self.feed.refresh_now()

    def housekeeping(self) -> None:
        """Every few seconds: age the scores, and notice a new day."""
        if self.strip.lost():
            self.place()
        if self.model.refresh_delayed():
            self.bar.update()
        self.bug.check_age()
        if date.today() != self._today:
            self._today = date.today()
            if self.settings.day != "today":
                self.feed.configure(day=day_value(self.settings.day))
            self.bar.update()
            self.bug.refresh()

    # -------------------------------------------------------------- windows
    def _screens(self) -> list:
        """All screens, the chosen one first."""
        screens = list(QGuiApplication.screens())
        primary = QGuiApplication.primaryScreen()
        wanted = self.screen_override or self.settings.monitor
        chosen = next((s for s in screens if s.name() == wanted), None)
        # isdecimal, not isdigit: "²" is a digit that int() cannot read
        if chosen is None and wanted.isdecimal() and len(wanted) < 4 \
                and 1 <= int(wanted) <= len(screens):
            chosen = screens[int(wanted) - 1]
        chosen = chosen or primary
        return [chosen] + [s for s in screens if s is not chosen]

    def _areas(self) -> list[QRect]:
        """Where the bug may rest on each screen, the bar's own screen first.

        The strip the bar occupies is not available to it on that screen.
        """
        areas = [QRect(s.availableGeometry()) for s in self._screens()]
        if self.strip.active:
            # Windows has already taken the strip out of the free area, or is about to
            bar = self.bar.geometry()
            if self.settings.edge == "top":
                areas[0].setTop(max(areas[0].top(), bar.bottom() + 1))
            else:
                areas[0].setBottom(min(areas[0].bottom(), bar.top() - 1))
        elif self.settings.edge == "top":
            areas[0].setTop(areas[0].top() + self.model.height)
        else:
            areas[0].setBottom(areas[0].bottom() - self.model.height)
        return areas

    def _watch(self, screen) -> None:
        for signal in (screen.geometryChanged, screen.availableGeometryChanged,
                       screen.logicalDotsPerInchChanged, screen.physicalDotsPerInchChanged):
            signal.connect(lambda *_: self._placer.start())

    def _screen_added(self, screen) -> None:
        self._watch(screen)
        self._placer.start()

    def place(self) -> None:
        screen = self._screens()[0]
        self.bar.setScreen(screen)
        area = self._reserve(screen)
        if area is None:
            self.strip.release()
            area = screen.availableGeometry()
        self.bar.place(area)
        if self.bug.isVisible():
            self.bug.refresh(force=True)

    def _reserve(self, screen) -> QRect | None:
        """The strip Windows keeps free for the bar, or None without one.

        The bar goes exactly there. Placing it by the free area instead would chase
        itself, because reserving the strip makes the free area smaller.
        """
        if not self.settings.reserve_space or not self.bar.isVisible():
            return None
        geometry, ratio = screen.geometry(), screen.devicePixelRatio()
        # a screen's top left corner is the same in Qt's units and in real pixels
        monitor = self.strip.monitor_at(geometry.x() + 1, geometry.y() + 1)
        if monitor is None:
            return None
        height = self.model.height
        strip = self.strip.reserve(int(self.bar.winId()), self.settings.edge, monitor,
                                   math.ceil(height * ratio))
        if strip is None:
            return None
        left, top, right, _ = strip
        return QRect(geometry.x() + round((left - monitor[0]) / ratio),
                     geometry.y() + math.ceil((top - monitor[1]) / ratio),
                     round((right - left) / ratio), height)

    def _stay_on_top(self) -> None:
        if QApplication.activePopupWidget() is None:    # never cover an open menu
            keep_on_top(self.bar)
            keep_on_top(self.bug)

    def set_hidden(self, hidden: bool) -> None:
        if hidden:
            if self.hidden or not (self.tray and QSystemTrayIcon.isSystemTrayAvailable()):
                return                          # without a tray nothing could bring it back
            self.hidden = True
            self._bug_was_open = self.bug.isVisible()
            self.strip.release()
            self.bar.hide()
            self.bug.hide()
        else:
            self.hidden = False
            self.bar.show()
            self.place()
            if self._bug_was_open:
                self.bug.refresh(force=True)    # size and place may be out of date
                self.bug.show()
                self._bug_was_open = False
            self._stay_on_top()

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        self.bar.set_paused(paused)

    def _bar_menu(self, point: QPoint) -> None:
        self.show_menu(point, self.bar.key_at(QPointF(self.bar.mapFromGlobal(point))))

    def show_menu(self, point: QPoint, key: str = "") -> None:
        game = self.model.games.get(key)
        self.menu.target = (key, f"{game.away.abbr} at {game.home.abbr}",
                            key in self.settings.followed) if game else None
        self.menu.popup(point)

    def _bug_ctx(self) -> paint.Ctx:
        return self.model.ctx()

    def toggle_bug(self, key: str) -> None:
        if self.bug.isVisible() and self.bug.key == key:
            self.bug.hide()
            self.bar.set_selected("")
            return
        game = self.model.games.get(key)
        if game is None:
            return
        self._open_bug(game)

    def _open_bug(self, game: Game) -> None:
        self.bug.show_game(game)
        if self._snapshot:
            self.bug.apply_snapshot(Snapshot(self._snapshot.games, self._snapshot.leagues))
        keep_on_top(self.bug)
        self.bar.set_selected(game.key)

    def _bug_closed(self) -> None:
        self._bug_was_open = False
        self.bar.set_selected("")

    def _bug_moved(self, pos: QPoint) -> None:
        self.settings.bug_pos = [pos.x(), pos.y()]
        self._save()
        if self.dialog:
            self.dialog.rebase(self.settings)

    # -------------------------------------------------------------- settings
    def _save(self) -> None:
        if not self.persist:
            return
        try:
            settings_io.save(self.settings)
        except OSError:
            log.warning("could not save the settings", exc_info=True)

    def open_settings(self) -> None:
        if self.dialog is None:
            games = self._snapshot.games if self._snapshot else ()
            self.dialog = SettingsDialog(self.settings, games)
            self.dialog.applied.connect(self.apply_settings)
            self.dialog.finished.connect(self._dialog_closed)
        self.dialog.showNormal()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def _dialog_closed(self) -> None:
        if self.dialog:
            self.dialog.deleteLater()
            self.dialog = None

    def apply_settings(self, new) -> None:
        old = dataclasses.replace(self.settings)
        self.settings = new
        self.model.settings = new
        self._set_focus()
        if old.monitor != new.monitor:
            self.screen_override = ""       # a choice made now beats --screen
        self._save()
        if old.leagues != new.leagues or old.day != new.day:
            self.feed.configure(leagues=list(new.leagues), day=day_value(new.day))
        gone = self.bug.game is not None and self.bug.game.league not in new.leagues
        if old.day != new.day or gone:
            self.bug.dismiss()
            self._bug_closed()
        self.model.apply_settings()
        self.place()
        self.bug.refresh(force=True)

    def _set_focus(self) -> None:
        """Tell the source with few requests which games matter most."""
        apisports.focus = frozenset(self.settings.favourites + self.settings.followed)

    def set_day(self, day: str) -> None:
        if day != self.settings.day:
            self.apply_settings(dataclasses.replace(self.settings, day=day))
            if self.dialog:
                self.dialog.rebase(self.settings)

    def toggle_follow(self, key: str) -> None:
        """Follow one game, or stop. The rest of the bar stays where it is."""
        followed = [k for k in self.settings.followed if k != key]
        adding = len(followed) == len(self.settings.followed)
        if adding:
            followed = (followed + [key])[-settings_io.MAX_FOLLOWED:]
        self.settings = dataclasses.replace(self.settings, followed=followed)
        self.model.settings = self.settings
        self._set_focus()
        self._save()
        if self.dialog:
            self.dialog.rebase(self.settings)
        self.bar.refresh_view()                 # ends a page turn before the pins move
        if self._snapshot:
            self.bar.apply_snapshot(Snapshot(self._snapshot.games, self._snapshot.leagues))
        game = self.model.games.get(key)
        if adding and self.settings.auto_open and game and game.state is State.LIVE:
            self._started.add(key)
            self._open_bug(game)

    def _screen_menu(self) -> tuple[list[tuple[str, str]], str]:
        current = self._screens()[0].name() if self.screen_override else self.settings.monitor
        return screen_choices(current), current

    def set_monitor(self, name: str) -> None:
        if name != self.settings.monitor or self.screen_override:
            self.screen_override = ""
            self.apply_settings(dataclasses.replace(self.settings, monitor=name))
            if self.dialog:
                self.dialog.rebase(self.settings)


# =================================================================== entry
def _real_feed(on_snapshot, leagues, day):
    from .service import ScoreService
    return ScoreService(leagues, on_snapshot, day=day,
                        cache_dir=settings_io.data_dir() / "cache")


def _demo_feed(on_snapshot, leagues, day):
    from .demo import DemoFeed
    feed = DemoFeed(on_snapshot)
    feed.configure(leagues=leagues)
    return feed


def _logo_store(controller_signal):
    from .logos import LogoStore
    return LogoStore(settings_io.data_dir() / "logos",
                     lambda url, path: controller_signal.emit(url))


def build(settings, *, demo: bool, screen: str = "", tray: bool = True) -> Controller:
    controller = Controller(settings, feed_factory=_demo_feed if demo else _real_feed,
                            screen=screen, tray=tray)
    controller.persist = not demo
    if not demo:
        store = _logo_store(controller.logo_ready)
        controller.logo_store = controller.logos.store = store
    return controller


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scorebug", description="Live scores overlay.")
    parser.add_argument("--demo", action="store_true", help="made-up live games, no network")
    parser.add_argument("--screen", default="", help="monitor name or number (1, 2, …)")
    args = parser.parse_args(argv)
    setup_logging()

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("ScoreBug")
    app.setWindowIcon(app_icon())
    app.setQuitOnLastWindowClosed(False)
    name = server_name()
    lock = acquire_instance(name)
    if lock is None:
        return 0
    controller = None
    try:
        settings = settings_io.load()
        if args.demo and not (settings_io.data_dir() / settings_io.FILE_NAME).exists():
            from .leagues import LEAGUES
            settings.leagues = list(LEAGUES)
        controller = build(settings, demo=args.demo, screen=args.screen)
        controller.listen(name)
        app.aboutToQuit.connect(controller.shutdown)
        controller.start()
        return app.exec()
    except Exception:
        log.exception("could not start")
        QMessageBox.critical(None, "ScoreBug", "ScoreBug could not start. The details are in\n"
                             f"{settings_io.data_dir() / 'logs' / 'scorebug.log'}")
        return 1
    finally:
        if controller:
            controller.shutdown()
        lock.unlock()
