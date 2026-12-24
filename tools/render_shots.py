"""Render the display to PNG files from the demo feed, without opening a window.

    .venv/Scripts/python.exe tools/render_shots.py [out_folder]
"""
from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QRect, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFontDatabase, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from scorebug.demo import DemoFeed, demo_card, demo_details  # noqa: E402
from scorebug.leagues import LEAGUES  # noqa: E402
from scorebug.model import LeagueStatus, ScoreEvent, Snapshot  # noqa: E402
from scorebug.settings import Settings  # noqa: E402
from scorebug.ui import myteams, paint, splash  # noqa: E402
from scorebug.ui.bar import BarModel  # noqa: E402
from scorebug.ui.bugs import BugGroup  # noqa: E402

DPR = 2.0


def canvas(width: float, height: float, fill: str = "#00000000") -> QImage:
    image = QImage(round(width * DPR), round(height * DPR), QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(DPR)
    image.fill(QColor(fill))
    return image


def bar_image(model: BarModel) -> QImage:
    image = canvas(model.width, model.height)
    p = QPainter(image)
    model.render(p)
    p.end()
    return image


def stack(images: list[QImage], gap: float = 10) -> QImage:
    width = max(i.width() / DPR for i in images)
    height = sum(i.height() / DPR for i in images) + gap * (len(images) - 1)
    sheet = canvas(width, height, "#6A7480")
    p = QPainter(sheet)
    y = 0.0
    for image in images:
        p.drawImage(QRectF(0, y, image.width() / DPR, image.height() / DPR), image)
        y += image.height() / DPR + gap
    p.end()
    return sheet


def model_for(snapshot: Snapshot, width: float = 1920, logos=None, **settings) -> BarModel:
    settings.setdefault("leagues", list(LEAGUES))
    model = BarModel(Settings(**settings), logos)
    model.set_size(width, DPR)
    model.apply(snapshot)
    return model


def league_pages(snapshot: Snapshot, league: str, **kw) -> list[QImage]:
    model = model_for(snapshot, leagues=[league], **kw)
    images = []
    for page in range(len(model.pages)):
        model.page = page
        images.append(bar_image(model))
    return images


def bug_image(game, drawer: bool, scale: float = 1.0, hover: bool = False, delayed: bool = False,
              alert=None, logos=None, show_odds: bool = True) -> QImage:
    ctx = paint.Ctx(s=scale, dpr=DPR, show_odds=show_odds, logos=logos,
                    delayed=frozenset({game.league}) if delayed else frozenset())
    w, h = paint.bug_size(game, ctx, drawer)
    image = canvas(w, h)
    p = QPainter(image)
    paint.paint_bug(p, game, ctx, drawer, hover, alert)
    p.end()
    return image


def grid(images: list[QImage], columns: int = 2, gap: float = 14) -> QImage:
    cw = max(i.width() for i in images) / DPR
    rows = [images[i:i + columns] for i in range(0, len(images), columns)]
    heights = [max(i.height() for i in row) / DPR for row in rows]
    sheet = canvas(columns * cw + (columns + 1) * gap, sum(heights) + (len(rows) + 1) * gap,
                   "#6A7480")
    p = QPainter(sheet)
    y = gap
    for row, height in zip(rows, heights):
        for n, image in enumerate(row):
            p.drawImage(QRectF(gap + n * (cw + gap), y, image.width() / DPR, image.height() / DPR),
                        image)
        y += height + gap
    p.end()
    return sheet


def several_bugs(games: list, layout: str) -> QImage:
    """Score bugs as the program lines them up on a 1920-pixel screen."""
    group = BugGroup(lambda: paint.Ctx(), lambda: [QRect(0, 0, 1920, 1080)], QPoint(0, 0), layout)
    for game in games:
        group.open(game)
    box = QRect()
    for bug in group:
        box = box.united(bug.geometry())
    image = canvas(box.width(), box.height(), "#6A7480")
    for bug in group:
        bug.render(image, bug.pos() - box.topLeft())
    group.close_all()
    return image


def splash_image(event: ScoreEvent, line: str) -> QImage:
    image = canvas(1920, 216, "#6A7480")
    p = QPainter(image)
    splash.Splash(event, 1920, 216, paint.Ctx(dpr=DPR), 10, line).paint(p, 5)
    p.end()
    return image


def alert_event(snapshot: Snapshot, key: str, side: str, points: int, label: str) -> ScoreEvent:
    return ScoreEvent(next(g for g in snapshot.games if g.key == key), side, points, label)


def render(out: Path) -> list[Path]:
    app = QApplication.instance() or QApplication([])
    out.mkdir(parents=True, exist_ok=True)
    snap = DemoFeed(lambda s: None).snapshot()
    games = {g.key: g for g in snap.games}
    written = []

    def save(name: str, image: QImage) -> None:
        path = out / f"{name}.png"
        image.save(str(path))
        written.append(path)

    for n, league in enumerate(LEAGUES, 1):
        save(f"{n:02d}_bar_{LEAGUES[league].label.lower()}", stack(league_pages(snap, league)))

    scroll = model_for(snap, motion="scroll")
    frames = []
    for offset in (0, 1530, scroll.belt_width - 800):
        scroll.offset = offset
        frames.append(bar_image(scroll))
    save("10_scroll", stack(frames))

    events = (alert_event(snap, "NFL:1001", "away", 7, "TOUCHDOWN"),
              alert_event(snap, "NFL:1002", "home", 3, "FIELD GOAL"),
              alert_event(snap, "NFL:1004", "away", 7, "TOUCHDOWN"))
    alert = model_for(Snapshot(snap.games, snap.leagues, events), leagues=["NFL"])
    alert.tick_alerts()
    frames = [bar_image(alert)]
    for league, key, side, label in (("NHL", "NHL:1001", "away", "GOAL"),
                                     ("MLB", "MLB:1001", "home", "HOME RUN")):
        m = model_for(Snapshot(snap.games, snap.leagues,
                               (alert_event(snap, key, side, 1, label),)), leagues=[league])
        m.tick_alerts()
        frames.append(bar_image(m))
    save("11_score_alert", stack(frames))

    old = datetime.now(timezone.utc) - timedelta(minutes=8)
    late = Snapshot(snap.games, tuple(LeagueStatus(s.league, old, True) for s in snap.leagues))
    only_nhl = Snapshot(tuple(g for g in snap.games if g.league == "NHL"),
                        (LeagueStatus("NHL", old, True), LeagueStatus("NBA", None, True)))
    save("12_delayed", stack([bar_image(model_for(late, leagues=["NFL"])),
                              bar_image(model_for(only_nhl, leagues=["NHL", "NBA"]))]))

    now = datetime.now(timezone.utc)
    healthy = tuple(LeagueStatus(k, now) for k in ("NFL", "NHL"))
    down = tuple(LeagueStatus(k, None, True) for k in ("NFL", "NHL"))
    loading = tuple(LeagueStatus(k, None) for k in ("NFL", "NHL"))
    save("13_no_games", stack([bar_image(model_for(Snapshot((), s), leagues=["NFL", "NHL"]))
                               for s in (healthy, down, loading)]))

    hover = model_for(snap, width=900, leagues=["NFL"])
    image = bar_image(hover)
    p = QPainter(image)
    paint.paint_controls(p, QRectF(0, 0, hover.width, hover.height), hover.ctx(), "next")
    p.end()
    save("14_hover_controls", image)

    mine = model_for(snap, leagues=["NFL", "NHL", "NBA"], favourites=["NHL:BOS"],
                     followed=["NFL:1001"])
    mine.page = next(i for i, page in enumerate(mine.pages) if page.league == "NBA")
    save("15_my_games", bar_image(mine))
    close = ScoreEvent(games["NFL:1002"], "", 0, "CLOSE GAME")
    model = model_for(Snapshot(snap.games, snap.leagues, (close,)), leagues=["NFL"])
    model.tick_alerts()
    save("16_close_game", bar_image(model))

    four = [games[k] for k in ("NFL:1001", "NFL:1002", "NCAAF:1001", "NCAAF:1004")]
    save("21_four_in_a_row", several_bugs(four, "row"))
    save("22_two_by_two", several_bugs(four, "block"))
    shots = []
    for key in ("NFL:1001", "NHL:1001"):
        extra = demo_details(games[key])
        ctx = paint.Ctx(dpr=DPR)
        image = canvas(*paint.bug_size(games[key], ctx, True, extra))
        p = QPainter(image)
        paint.paint_bug(p, games[key], ctx, True, False, None, extra)
        p.end()
        shots.append(image)
    save("23_players_and_scorers", grid(shots))
    save("25_scoring_animation", stack([
        splash_image(ScoreEvent(games["NHL:1001"], "away", 1, "GOAL"),
                     "A. Sample   •   ASSISTS  B. Sample, C. Sample"),
        splash_image(ScoreEvent(games["NFL:1001"], "away", 7, "TOUCHDOWN"),
                     "A. Sample 12 yd pass from B. Sample")]))
    cards = [demo_card(k) for k in ("NHL:TOR", "NFL:BUF")]
    image = canvas(*myteams.card_size(len(cards), paint.Ctx()))
    p = QPainter(image)
    myteams.paint_card(p, cards, paint.Ctx(dpr=DPR))
    p.end()
    save("26_my_teams", image)

    for name, keys in (("football", ("NFL:1001", "NFL:1002")), ("hockey", ("NHL:1001", "NHL:1004")),
                       ("basketball", ("NBA:1001", "NCAAM:1001")),
                       ("baseball", ("MLB:1001", "MLB:1003"))):
        shots = [bug_image(games[k], d) for d in (False, True) for k in keys]
        save(f"20_bug_{name}", grid(shots))
    save("24_bug_states", grid([
        bug_image(games["NFL:1008"], False), bug_image(games["NFL:1009"], True),
        bug_image(games["NFL:1010"], False), bug_image(games["NFL:1003"], False),
        bug_image(games["NBA:1002"], False, delayed=True),
        bug_image(games["NFL:1001"], False, hover=True,
                  alert=alert_event(snap, "NFL:1001", "away", 7, "TOUCHDOWN")),
        bug_image(games["MLB:1005"], True), bug_image(games["NBA:1003"], True)]))

    for scale in (0.8, 1.6):
        model = model_for(snap, width=1920, leagues=["NFL"], scale=scale)
        save(f"30_scale_{int(scale * 100)}",
             stack([bar_image(model), bug_image(games["NFL:1001"], True, scale=scale)]))

    try:
        from scorebug.ui.settings_dialog import SettingsDialog
    except ImportError:
        pass
    else:
        dialog = SettingsDialog(Settings(leagues=["NFL", "NHL", "NBA", "MLB"],
                                         favourites=["NFL:BUF", "NHL:TOR"]), snap.games)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        app.processEvents()
        image = canvas(dialog.width(), dialog.height())
        dialog.render(image)
        save("40_settings", image)
        dialog.close()
    return written


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.gettempdir()) / "scorebug_shots"
    for path in render(folder):
        print(path)
