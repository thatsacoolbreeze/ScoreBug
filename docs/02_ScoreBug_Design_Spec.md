# ScoreBug 2 design specification

*Rev C, 29 December 2026, for version 2.2.0. Owner: Jake (project lead). Prepared with Claude (AI coworker, by Anthropic).*

ScoreBug 2 is a Windows desktop overlay that shows live scores the way a sports broadcast does. It has two parts:

- **Bottom line:** a thin strip along the edge of the screen that pages through today's games.
- **Score bug:** a small floating panel for one game, with clock, situation and score by period. Click a game on the bottom line to open it; up to four can be open.

It is an unofficial personal project. It is styled like a broadcast but uses no ESPN logo, name or artwork on screen.

## 1. What was wrong with version 1

| Fault | Evidence | Fix in version 2 |
|---|---|---|
| Scores stop updating when all games fit on one page | Measured 23 Dec 2026: with 3 games, 1 fetch and never another; with 20 games, 10 fetches in the same time | A timer refreshes each league, separate from what is on screen |
| The date is fixed when the app starts, so it shows yesterday's games after midnight | `selected_date` is set once in `__init__` | "Today" follows ESPN's current day |
| The bar covers the Windows taskbar | Bar at y 1008 to 1080; free area ends at 1032 | Placed inside the monitor's free area |
| The bar goes blank with "LOADING SCORES..." on every refresh | `refresh()` clears the canvas | Scores change in place, nothing is cleared |
| Rough logos and text | 500 px logos shrunk by skipping pixels | Smooth scaling at the real pixel density |
| Settings are lost on exit, and each click opens another settings window | Not saved; no check for an open window | Saved to disk; one settings window |
| Typing a space in settings pauses the bar | Key bound to the whole app | Keys belong to the bar only |
| No NBA, no situation, no way to pick teams | Feature gap | Seven leagues, live situation, favourite teams |
| Three overlapping versions of the app | Python, HTML and PowerShell copies | One app; the old files are kept in `legacy\` |

## 2. Structure

```
scorebug/
  model.py      Game, Team, Situation, Snapshot        (no other imports from the app)
  leagues.py    the seven leagues and their addresses
  espn.py       ESPN JSON -> Game objects              (pure, no network)
  apisports.py  API-Sports JSON -> Game objects, the user's key, and pacing
  sources.py    which of the two each league uses
  service.py    when to fetch, what to keep, what changed
  logos.py      download and disk cache of team logos
  settings.py   load, check and save settings
  slate.py      order of games, and the limit of 24 for college leagues
  teams.py      the My teams card: last result and next game
  details.py    best players and scorers for the drawer
  lookup.py     asks for those two in the background
  scorers.py    holds a score back until ESPN names the scorer
  closegames.py which games are close near the end
  demo.py       made-up live games for testing and screenshots
  ui/           theme, painting, bar, score bug, settings window, tray, reserved strip (appbar.py)
  app.py        puts it together
```

Rule: `model`, `leagues`, `espn`, `service`, `logos`, `settings` and `demo` never import Qt. That keeps them testable without a screen.

### Interfaces

```python
# espn.py
def parse_scoreboard(data: dict, league: League) -> list[Game]   # skips a malformed event, never raises for one
def fetch(league: League, day: date | None, timeout=10) -> dict  # day None = ESPN's current slate

# service.py
class ScoreService:
    def __init__(self, leagues, on_snapshot, *, day=None, fetcher=fetch, cache_dir=None, clock=time.monotonic)
    def start(self); def stop(self)
    def refresh_now(self)
    def configure(self, *, leagues=None, day=...)
    # on_snapshot(Snapshot) is called from the worker thread after every change

# logos.py
class LogoStore:
    def __init__(self, cache_dir, on_ready)   # on_ready(url: str, path: Path), from a worker thread
    def get(self, url: str) -> Path | None    # cached path now, else None and starts a download

# settings.py
@dataclass
class Settings:
    leagues: list[str]; favourites: list[str]        # favourites are "NFL:BUF"
    followed: list[str]    # single games by key, "NFL:401547"; the last 20 are kept
    motion: str            # "pages" | "scroll"
    edge: str              # "bottom" | "top"
    monitor: str           # screen name, "" = primary
    scale: float           # 0.8 to 1.6
    page_seconds: int      # 4 to 30
    scroll_speed: int      # 1 to 5
    show_odds: bool; score_alerts: bool; use_24h: bool
    close_alerts: bool; auto_open: bool
    splash: bool; horn: bool   # scoring animation; its sound, off unless switched on
    bug_layout: str        # "row" | "block", for several score bugs
    reserve_space: bool    # keep maximized windows clear of the bar
    day: str               # "today" | "yesterday" | "tomorrow"; never saved
    bug_pos: list[int] | None
def data_dir() -> Path     # SCOREBUG_HOME if set, else %LOCALAPPDATA%\ScoreBug
def load(path=None) -> Settings; def save(settings, path=None)

# demo.py
class DemoFeed:                # same start/stop/refresh_now/configure as ScoreService
    def __init__(self, on_snapshot, *, speed=1.0, seed=7)
    def snapshot(self) -> Snapshot     # fixed, repeatable frame for tests and screenshots
```

## 3. Refresh rules

| Situation in a league | Next fetch |
|---|---|
| A game of a favourite team, or a followed game, is live | 8 s |
| Another game is live | 15 s |
| A game starts within 15 minutes, or should have started | 30 s |
| Games later today | 5 min |
| Nothing left today | 15 min |
| The last fetch failed | 15 s, doubling each time, at most 5 min |
| The PC wakes, or Windows is online again | At once, for a league that failed or whose scores are old |

The last good scores stay on screen when a fetch fails. After 3 minutes without a good fetch of a league with a live game, its games are marked as delayed. Leagues are independent: one failing never affects another.

"Today" keeps games that start within 30 hours or started in the last 36. The NFL is shown by week: 7 days ahead and 60 hours back. Without this, ESPN's current list can include bowl games weeks away or next season's first day.

## 4. Look

Broadcast style: dense, flat, high contrast, readable from two metres.

| Token | Value | Use |
|---|---|---|
| Bar | `#0E1318` to `#161D24`, top to bottom | Strip background |
| Cell line | `#2A343D` | Hairline between games |
| Text | `#F4F7F9` | Leading or tied team, live scores |
| Dim text | `#93A1AD` | Losing team in finals, records, times |
| Live red | `#E4002B` | Live marker, league tab, alert |
| Gold | `#FFC72C` | Situation, possession, delayed marker |

Type: Barlow Condensed (Medium, SemiBold, Bold), bundled under the Open Font License. Figures are drawn in fixed-width slots so scores never jiggle.

**Bottom line**, 56 px high at scale 1.0:

- League tab at the left: white text on red, slanted right edge. It changes with the league on screen.
- Game cells about 210 px wide, filling the strip evenly. Two rows, away above home: a slim bar in team colour, logo, abbreviation (rank before it for college), possession marker, score.
- Status column at the right of the cell: period and clock for live games with a red dot, start time and channel before the game, FINAL after. A second gold line shows the situation: `3RD & 7`, bases and outs, `PP`.
- The winner is bright; the loser is dim.
- Pages change with a 350 ms vertical flip. In scroll mode the strip moves at a constant speed with no visible seam.
- Score alert: the cell fills with the scoring team's colour and shows the label for 4 s.
- The mouse over the bar holds the page and shows small buttons: previous, next, settings, hide. A mouse that has not moved for 15 seconds no longer holds the page, and the bar checks for itself that the mouse is still there.

**Score bug**, 500 x 96 px at scale 1.0, plus a detail drawer:

- Away panel, centre block, home panel. Each team panel is filled with the team's colour and holds logo, abbreviation, record, and a large score.
- The centre block shows period and clock, with the situation below.
- Football timeouts are three small dashes under each team. Baseball shows a base diamond, balls and strikes, and outs.
- The drawer shows score by period, channel and the last play or headline.
- Drag to move. The position is remembered and corrected if that monitor is gone.

Team colours are adjusted only as far as needed for the text on them to reach a contrast of 4.5:1. A team without a logo gets a badge with its abbreviation in its own colour.

### Second score source

Each league names its source. ESPN is the default; the World Juniors use API-Sports hockey. The key is read from `%LOCALAPPDATA%\ScoreBug\api-sports.key`, encrypted by Windows for that account. It is sent only in a header, never logged, and never sent on to another address by a redirect.

The free plan allows 100 requests a day, counted from midnight UTC (7 PM Eastern in winter). One request returns all of a day's games.

| When | Time between updates on the free plan |
|---|---|
| A favourite or followed game, first two periods | About 2 to 2.5 minutes |
| The same, third period and overtime | 75 seconds |
| Intermission | At least 4 minutes |
| Other games | 2 to 11 minutes, by what is left. Only the part of a favourite's game before midnight UTC is saved for |
| No game on | When the next one starts, or 3 hours |

About 20 requests are kept for the next afternoon. These are design figures from a simulated game, not yet from a real one. The game clock is not shown, because how the source counts it has not been seen yet; so there is no close-game alert either, only overtime. Scores count as delayed after 12 minutes.

## 5. Behaviour

- Order: live favourites, live, favourites, starting soon, finals. Games stay grouped by league.
- **My games** are those of a favourite team, and single games followed from the right-click menu. Up to three are pinned at the front of the bar after a gold star, on every page and while scrolling, and are not repeated in their league. Fewer are pinned on a narrow bar, so that two other games always fit. Live ones come first, then followed ones. A favourite's game is pinned from 18 hours before its start; any game leaves 12 hours after its start unless it is still live. The rest come first in their league.
- The score bug opens by itself, once, when one of my games is under way. It never replaces a live game that is already open, and does nothing while the bar is hidden.
- **Close finishes:** each game is announced once, and once more if it goes to overtime. The cell turns gold for 8 s. In page mode the bar turns to that game, unless it is paused or under the mouse. Old or cached scores never trigger it.

| Sport | Close means |
|---|---|
| Football | Within 8 points in the last 5 minutes |
| Basketball | Within 5 points in the last 3 minutes |
| Hockey | Within 1 goal in the last 5 minutes |
| Baseball | Within 1 run from the ninth inning |

- Right-click the bar, the bug or the tray icon for the menu: Follow (on a game), My teams, Settings, Pause, Day, Screen, Score bugs, Refresh now, Hide, Quit.
- Screen moves the bar to any connected screen at once, and the choice is remembered. It is the same setting as Monitor in the settings window.
- The bar reserves its strip with Windows (an "app bar", as the taskbar is), so maximized windows stop at it. The strip is given back when the bar is hidden, closed or crashes, and is asked for again if Explorer restarts. The setting "Keep maximized windows clear of the bar" turns it off.
- The overlay never takes keyboard focus from the program in use.
- No games: "No NFL, NHL games today", not an empty strip.
- One copy at a time. Starting it again shows the running one.

### Several score bugs

Clicking a game opens its score bug beside those already open, up to four (`ui/bugs.py`). A fifth takes the place of a finished game, or else of the oldest one. They line up in one row or two by two, chosen in the right-click menu, which can also close them all. Dragging one moves them all, and the place is remembered. If a row is wider than the screen, every score bug in it is made just small enough to fit: 94% for four at normal size on a 1920-pixel screen. My games open by themselves only while there is room, or a finished game to replace.

### Scoring animation, My teams, players

- **Scoring animation** (`ui/splash.py`): a named score plays at once on its own score bug, if that is open, for 3 seconds. In one of my games it then crosses the screen the score bug is on, or the bar's screen while the bug is closed, for 10 seconds, with who scored and how. Either team's score counts. Other games stop at the score bug. Extra points and baskets have no animation. The window lets every click through and never takes the focus. At most two wait their turn.
- **Waiting for the scorer** (`scorers.py`): the game summary is asked for every 5 seconds until the scoring play is in it. A goal posted without assists waits 20 seconds more for them. After 60 seconds the animation plays without the details. A score called back while it waits is dropped, and one on screen is taken away. A World Juniors goal is looked up at most three times, 25 seconds apart, because each look costs one of the 100 daily requests. Two goals between two updates share one animation that names both scorers.
- **Horn:** off unless it is switched on in Settings; ScoreBug makes no other sound. It plays with the full-screen animation, only when a favourite team scores a goal, touchdown or home run. The sound is made by `tools/make_horn.py` from plain tones, so no recording is used. Both have a switch in Settings, and **Show me** plays a preview.
- **My teams** (`teams.py`, `ui/myteams.py`): opened from the gold star or the menu. Two to four ESPN requests for each team, only when it is opened and at most every 15 minutes. Games on the bar replace older schedule data. Out of season it looks back to last season's final game. World Juniors teams show only games already on the bar.
- **Players and scorers** (`details.py`): ESPN's game summary, about 50 KB, asked for only while the drawer is open: every 45 seconds, and at once after a score except in basketball. Up to three players for each team and the last six scoring plays. For the World Juniors the goals are listed without players, and are asked for once after each score.

## 6. Acceptance checks

1. A live game's score changes on screen without a flash and without any page turn.
2. With the network off, the last scores stay and are marked as delayed; they recover without a restart.
3. The bar never overlaps the taskbar on any monitor, and a maximized window never runs under the bar.
4. Sharp at 100%, 125%, 150% and 200% display scaling.
5. Runs for hours with steady memory and under 3% of one processor core when idle on a page.
6. Every state of every sport draws without clipped text.
