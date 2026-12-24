"""Draw the pictures for the GitHub front page from the demo feed, without opening a window.

    .venv/Scripts/python.exe tools/render_readme.py [out_folder]

The app's own drawing code makes every part of them. The GIF needs Pillow (requirements-dev.txt).
"""
from __future__ import annotations

import sys
from pathlib import Path

import render_shots as shots
from PIL import Image
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QRadialGradient
from PySide6.QtWidgets import QApplication

from scorebug.demo import DemoFeed
from scorebug.model import ScoreEvent
from scorebug.ui import paint, splash, theme

OUT = shots.ROOT / "docs" / "images"
FOUR = ("NFL:1001", "NFL:1002", "NCAAF:1001", "NCAAF:1004")


def backdrop(p: QPainter, w: float, h: float) -> None:
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, QColor("#22303C"))
    g.setColorAt(1, QColor("#0D141A"))
    p.fillRect(QRectF(0, 0, w, h), g)
    glow = QRadialGradient(w / 2, 0, w * 0.6)
    glow.setColorAt(0, QColor(90, 125, 150, 80))
    glow.setColorAt(1, QColor(90, 125, 150, 0))
    p.fillRect(QRectF(0, 0, w, h), glow)


def place(p: QPainter, image: QImage, x: float, y: float, width: float | None = None) -> float:
    """Draw a picture and return the y below it."""
    width = width or image.width() / shots.DPR
    height = width * image.height() / image.width()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawImage(QRectF(x, y, width, height), image)
    return y + height


def words(p: QPainter, text: str, y: float, size: float, w: float, weight="bold",
          color=theme.TEXT, spacing=0.0) -> None:
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setPen(QColor(color))
    p.setFont(theme.font(weight, size, spacing))
    p.drawText(QRectF(0, y, w, size * 1.3), Qt.AlignmentFlag.AlignCenter, text)


def poster(snap, games, w: float, h: float, top: float) -> QImage:
    """The name, four score bugs and the bottom line."""
    image = shots.canvas(w, h)
    p = QPainter(image)
    backdrop(p, w, h)
    words(p, "SCOREBUG", top, 84, w, spacing=4)
    p.fillRect(QRectF(w / 2 - 40, top + 106, 80, 4), QColor(theme.GOLD))
    words(p, "Live scores on your Windows desktop, styled like a sports broadcast",
          top + 122, 27, w, "medium", "#C6D0D8")
    bugs = [shots.bug_image(games[k], False) for k in FOUR]
    bw, gap = bugs[0].width() / shots.DPR, 16
    bh = bugs[0].height() / shots.DPR
    left, y = (w - 2 * bw - gap) / 2, top + 192
    for n, bug in enumerate(bugs):
        place(p, bug, left + (n % 2) * (bw + gap), y + (n // 2) * (bh + gap))
    bar = shots.bar_image(shots.model_for(snap, width=w, leagues=["NFL"]))
    place(p, bar, 0, h - bar.height() / shots.DPR)
    p.end()
    return image


def scoring_gif(snap, games, path: Path) -> None:
    """The scoring animation above the bar, shortened from ten seconds to four."""
    w, band, seconds = 960, 132, 4.0
    event = ScoreEvent(games["NFL:1001"], "away", 7, "TOUCHDOWN")
    show = splash.Splash(event, w, band, paint.Ctx(dpr=1.0), seconds,
                         "A. Sample 12 yd pass from B. Sample")
    bar = shots.bar_image(shots.model_for(snap, width=w, leagues=["NFL"]))
    bar_h = bar.height() / shots.DPR
    step = 0.04
    moving = [n * step for n in range(16)]
    times = [(t, 40) for t in moving] + [(seconds / 2, int((seconds - 1.28) * 1000))] \
        + [(seconds - 0.6 + t, 40) for t in moving] + [(seconds + 1, 1500)]
    frames = []
    for t, _ in times:
        image = QImage(w, round(band + bar_h + 24), QImage.Format.Format_RGB888)
        p = QPainter(image)
        backdrop(p, w, image.height())
        place(p, bar, 0, image.height() - bar_h)
        if t < seconds:
            p.translate(0, 12)
            show.paint(p, t)
        p.end()
        frames.append(Image.frombytes("RGB", (image.width(), image.height()),
                                      bytes(image.constBits()), "raw", "RGB",
                                      image.bytesPerLine()))
    # one set of colours for every frame, so still parts do not flicker
    # and the bar counted several times, because its small team colours would lose out
    strip = frames[-1].crop((0, frames[0].height - round(bar_h), w, frames[0].height))
    sheet = Image.new("RGB", (w, frames[0].height * 2 + strip.height * 8))
    sheet.paste(frames[16], (0, 0))
    sheet.paste(frames[-1], (0, frames[0].height))
    for n in range(8):
        sheet.paste(strip, (0, frames[0].height * 2 + strip.height * n))
    palette = sheet.quantize(256)
    frames = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    frames[0].save(path, save_all=True, append_images=frames[1:], loop=0, optimize=True,
                   duration=[ms for _, ms in times])


def main(out: Path) -> None:
    app = QApplication.instance() or QApplication([])  # noqa: F841
    out.mkdir(parents=True, exist_ok=True)
    snap = DemoFeed(lambda s: None).snapshot()
    games = {g.key: g for g in snap.games}
    poster(snap, games, 1280, 520, 28).save(str(out / "hero.png"))
    social = poster(snap, games, 1280, 640, 66)
    social.setDevicePixelRatio(1)
    social.scaled(1280, 640, mode=Qt.TransformationMode.SmoothTransformation).save(
        str(out / "social-preview.png"))
    shots.stack([shots.league_pages(snap, k, width=960)[0] for k in ("NFL", "NHL", "NBA", "MLB")],
                8).save(str(out / "bottom-line.png"))
    scoring_gif(snap, games, out / "scoring.gif")
    for path in sorted(out.iterdir()):
        print(path.name, path.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)
