"""Make the 30-second demo video from made-up games, without opening a window or a sound.

    .venv/Scripts/python.exe tools/make_video.py path/to/ffmpeg.exe [out.mp4]

A short invented game goes through replay mode, so its scores, alerts and scorer's line come
from the program's own code. Every moment is drawn, not filmed, so it is the same each time.
"""
from __future__ import annotations

import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import render_readme as front
import render_shots as shots
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from scorebug.closegames import CLOSE
from scorebug.demo import DemoFeed
from scorebug.details import ScoringPlay
from scorebug.model import Situation, Snapshot
from scorebug.replay import Replay, steps
from scorebug.scorers import find_plays, story
from scorebug.ui import paint, splash, theme

W, H, FPS, SECONDS = 1920, 1080, 30, 30.0
ZOOM = 1.5                                  # the bar and score bugs, larger than on a real screen
BAR_Y = H - 56 * ZOOM
FADE = 0.35

# start, end, heading, line below
CAPTIONS = (
    (4.0, 10.0, "Every game, along the edge of your screen", "Football, hockey, basketball and baseball"),
    (10.0, 15.0, "Click a game to open its score bug", "Score, clock and situation"),
    (15.0, 21.4, "When your team scores, you know", "The scorer's name follows"),
    (21.4, 24.8, "Follow up to four games at once", "In a row, or two by two"),
    (24.8, 27.4, "Missed it? Replay a finished game", "At 10, 30 or 60 times speed"),
)


def invented(game) -> Replay:
    """The last minutes of a third quarter, ending in a touchdown."""
    def at(second, clock, down, ball, score=17, last="", red=False):
        return second, replace(
            game, away_score=score, status=f"Q3 {clock}", clock=clock, period=3,
            away_line=("7", "10", str(score - 17)), home_line=("3", "7", "7"), home_score=17,
            situation=Situation(down_distance=down, ball_on=ball, possession="away", red_zone=red,
                                away_timeouts=3, home_timeouts=2, last_play=last))
    return Replay((
        at(0, "2:41", "1st & 10", "BUF 38"), at(24, "2:17", "2nd & 6", "BUF 42"),
        at(48, "1:52", "1st & 10", "MIA 45"), at(72, "1:30", "2nd & 3", "MIA 38"),
        at(96, "1:04", "1st & 10", "MIA 24"), at(120, "0:41", "2nd & 8", "MIA 22"),
        at(144, "0:22", "1st & Goal", "MIA 9", red=True),
        at(168, "0:16", "", "", 24, "touchdown")),
        (ScoringPlay("away", "Q3 0:16", "A. Sample 9 yd pass from B. Sample", "24-17"),))


def ease(part: float) -> float:
    part = min(1.0, max(0.0, part))
    return 1 - (1 - part) ** 3


def shown(t: float, start: float, end: float) -> float:
    """How visible something is that fades in and out."""
    return max(0.0, min(1.0, (t - start) / FADE, (end - t) / FADE))


class Film:
    def __init__(self):
        self.snap = DemoFeed(lambda s: None).snapshot()
        self.games = {g.key: g for g in self.snap.games}
        self.back = QImage(W, H, QImage.Format.Format_RGB888)
        p = QPainter(self.back)
        front.backdrop(p, W, H)
        p.end()
        width = W / ZOOM
        self.steps = list(steps(invented(self.games["NFL:1001"])))
        self.scored = next(e for s in self.steps for e in s.events if e.side)
        assert not any(e.label == CLOSE for s in self.steps for e in s.events)
        # on the live scenes the same game is drawn without its REPLAY mark
        self.live = [replace(s.game, replay=False) for s in self.steps]
        event = replace(self.scored, game=self.live[-1])
        real = replace(event, game=replace(self.live[-1], id="1001"))

        def with_game(game) -> Snapshot:        # the bar and the score bug always agree
            game = replace(game, id="1001")
            return Snapshot(tuple(game if g.key == game.key else g for g in self.snap.games),
                            self.snap.leagues)

        def strip(snap, league, w=width) -> QImage:
            return shots.league_pages(snap, league, width=w)[0]

        self.moments = [strip(with_game(g), "NFL") for g in self.live]
        self.pages = [self.moments[0]] + [strip(self.snap, k) for k in ("NHL", "NBA", "MLB")]
        self.large = [strip(with_game(self.live[0]), "NFL", 1000)] \
            + [strip(self.snap, k, 1000) for k in ("NHL", "NBA", "MLB")]
        flash = shots.model_for(replace(with_game(self.live[-1]), events=(real,)), width=width,
                                leagues=["NFL"])
        flash.tick_alerts()
        self.flash = shots.bar_image(flash)
        line = story(find_plays(self.scored, self.steps[-1].details), "football")
        self.splash = splash.Splash(event, W, 290, paint.Ctx(dpr=1.0), 4.9, line)
        self.bugs = [shots.bug_image(g, False) for g in self.live]
        self.bug_flash = shots.bug_image(self.live[-1], False, alert=event)
        self.replays = [shots.bug_image(s.game, False) for s in self.steps]
        self.four = [self.bugs[-1]] + [shots.bug_image(self.games[k], False)
                                       for k in front.FOUR[1:]]

    def moment(self, t: float) -> int:
        """How far the invented game has come."""
        last = len(self.live) - 1
        return last if t >= 15.5 else max(0, min(last - 1, int((t - 10.6) / 0.7)))

    def bar(self, t: float) -> QImage:
        if t < 10:
            return self.pages[int(max(0.0, t - 4.0) / 1.5) % 4]
        return self.flash if 15.5 <= t < 19.5 else self.moments[self.moment(t)]

    def draw(self, t: float) -> QImage:
        image = self.back.copy()
        p = QPainter(image)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform)
        self.title(p, t)
        for start, end, big, small in CAPTIONS:
            if (seen := shown(t, start, end)) > 0:
                p.setOpacity(seen)
                front.words(p, big, 84, 66, W)
                front.words(p, small, 172, 32, W, "medium", "#C6D0D8")
        for n, strip in enumerate(self.large):  # the pages of the bar, one after the other
            begin = 4.0 + n * 1.5
            if (seen := shown(t, begin, 10.0)) > 0:
                p.setOpacity(seen)
                front.place(p, strip, 160 + 60 * (1 - ease((t - begin) / 0.5)), 310 + n * 145,
                            W - 320)
        self.bug(p, t)
        if (seen := shown(t, 21.4, 24.8)) > 0:
            p.setOpacity(seen)
            wide, tall = 500 * ZOOM, 96 * ZOOM
            for n, bug in enumerate(self.four):
                front.place(p, bug, W / 2 - wide - 12 + (n % 2) * (wide + 24),
                            380 + (n // 2) * (tall + 24), wide)
        p.setOpacity(1)
        down = 1 - ease((t - 2.6) / 0.8) if t < 4 else 0.0
        if t > 2.6:
            front.place(p, self.bar(t), 0, BAR_Y + down * 56 * ZOOM, W)
        if 16.2 <= t < 21.1:
            p.save()
            p.translate(0, 560)
            self.splash.paint(p, t - 16.2)
            p.restore()
        p.setOpacity(0.75)
        p.setPen(QColor("#C6D0D8"))
        p.setFont(theme.font("medium", 24, 0.4))
        p.drawText(QRectF(28, BAR_Y - 46, 700, 32), Qt.AlignmentFlag.AlignLeft,
                   "Made-up games and players")
        p.end()
        return image

    def title(self, p: QPainter, t: float) -> None:
        if (seen := shown(t, 0.0, 3.9)) > 0:
            p.setOpacity(seen)
            front.words(p, "SCOREBUG", 350, 170, W, spacing=8)
            p.fillRect(QRectF(W / 2 - 70, 575, 140, 7), QColor(theme.GOLD))
            front.words(p, "Live scores on your Windows desktop", 615, 48, W, "medium", "#C6D0D8")
        if (seen := min(1.0, (t - 27.4) / FADE)) > 0:
            p.setOpacity(seen)
            front.words(p, "SCOREBUG", 330, 150, W, spacing=8)
            p.fillRect(QRectF(W / 2 - 70, 530, 140, 7), QColor(theme.GOLD))
            front.words(p, "Free and open source", 565, 48, W, "medium", "#C6D0D8")
            front.words(p, "github.com/thatsacoolbreeze/ScoreBug", 645, 48, W, "semibold")
            front.words(p, "An unofficial personal project. Not connected with ESPN or any league.",
                        735, 30, W, "medium", "#C6D0D8")

    def bug(self, p: QPainter, t: float) -> None:
        width = 500 * 1.9
        if 10.2 < t < 21.4:
            image = self.bug_flash if 15.5 <= t < 19.5 else self.bugs[self.moment(t)]
            p.setOpacity(shown(t, 10.2, 21.4))
            front.place(p, image, (W - width) / 2, 300 + 40 * (1 - ease((t - 10.2) / 0.5)), width)
        if (seen := shown(t, 24.8, 27.4)) > 0:
            p.setOpacity(seen)
            moment = min(len(self.replays) - 1, int((t - 24.9) / 0.27))
            front.place(p, self.replays[moment], (W - width) / 2, 400, width)


def poster(film: Film) -> QImage:
    """The picture on the front page that leads to the video."""
    image = film.draw(17.5)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    x, y = W - 230, 705
    paint.dot(p, x, y, 92, paint.qc("#05080A", 0.82))
    paint.triangle(p, x - 28, y, 76, theme.GOLD, 1)
    p.end()
    return image.scaledToWidth(1280, Qt.TransformationMode.SmoothTransformation)


def main(ffmpeg: str, out: Path) -> None:
    app = QApplication.instance() or QApplication([])  # noqa: F841
    film = Film()
    out.parent.mkdir(parents=True, exist_ok=True)
    poster(film).save(str(front.OUT / "demo-video.png"))
    encoder = subprocess.Popen(
        [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-an", "-c:v", "libx264", "-preset", "slow",
         "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)],
        stdin=subprocess.PIPE)
    for n in range(round(SECONDS * FPS)):
        image = film.draw(n / FPS)              # kept, because constBits() does not own it
        encoder.stdin.write(bytes(image.constBits()))
    encoder.stdin.close()
    if encoder.wait():
        raise SystemExit("ffmpeg failed")
    print(out, out.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]) if len(sys.argv) > 2 else front.OUT.parent / "demo.mp4")
