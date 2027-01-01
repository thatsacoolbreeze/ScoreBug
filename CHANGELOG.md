# Changelog

## Unreleased

**Changed**
- Favourite and followed games show in their own sport too, not only at the front.
- World Juniors: a favourite's game is checked at a steady pace to its end, at most 2 minutes apart while requests remain.

**Removed**
- The horn and its setting. ScoreBug makes no sound.
- The power play mark. ESPN's scores never say when there is one.

## 2.2.0 (29 December 2026)

**Added**
- Replay mode, for finished games and for recordings of your own teams' games.
- World Juniors goals name the scorer and the assists, in the animation and in the drawer.
- The minute of a World Juniors game, and close-game alerts for it.
- A setup file that needs no Python.
- A 30-second demo video, and the MIT License.

**Changed**
- Games of your teams refresh every 8 seconds instead of 15.
- Scores catch up at once when the PC wakes or comes back online.
- A failed World Juniors request is tried again after 1 minute instead of 5.
- Two goals between two updates are shown as "2 GOALS" with both scorers.

**Fixed**
- A World Juniors break could name the wrong period. It says BREAK when the source is not clear.
- A goal the source took back and returned a moment later played its animation twice.
- A World Juniors score could drop by one for a minute while the source caught up.

## 2.1.0 (23 December 2026)

**Added**
- Favourite teams and followed games, pinned at the front of the bar.
- My teams card: last result, next game and channel.
- Scoring animation across the screen, with the scorer's name.
- Players and scorers in the score bug's drawer.
- Up to four score bugs at once, in a row or two by two.
- Close-game alerts.
- World Juniors, from a second score source with your own free key.
- Screen menu, to move the bar to any screen.

**Changed**
- Maximized windows now stop at the bar instead of being covered by it.
- A mouse left lying on the bar no longer holds the page for good.
- No sound unless it is switched on.

## 2.0.0 (23 December 2026)

Rebuilt from the start.

- New bottom line and score bug, drawn with Qt.
- Each league refreshes on its own timer, so scores no longer stop updating.
- NBA, live situation, settings that are saved, and a demo mode.
- Old scores are kept and marked as delayed when the feed fails.

## 1 (September 2026)

First version, with Tkinter, HTML and PowerShell copies. Kept in [`legacy/`](legacy).
