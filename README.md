# ScoreBug

Live scores on your Windows desktop, styled like a sports broadcast.

![The bottom line, showing NFL games](Deliverables/03_Images/screenshots/01_bar_nfl.png)

![The score bug, for one game](Deliverables/03_Images/screenshots/20_bug_football.png)

*Screenshots use made-up games and letter badges. The app shows real games with team logos.*

## Start it

1. Install [Python](https://www.python.org/downloads/) 3.11 or newer, if you don't have it.
2. Double-click **`ScoreBug.cmd`**. The first start sets it up, which takes a minute or two.

To try it with made-up live games:

```powershell
.\ScoreBug.cmd --demo
```

## What it does

- **Bottom line:** a thin strip just above the taskbar that pages through today's games, league by league. It can scroll instead, or sit at the top.
- **Keeps out of the way:** maximized windows stop at the bar, as they do at the taskbar. Settings can turn this off.
- **Any screen:** pick one from the right-click menu.
- **Score bug:** click a game for a floating panel with the clock, the situation and the score by period. Drag it anywhere. Up to four can be open side by side, in a row or two by two.
- **Leagues:** NFL, NHL, NBA, MLB, college football and men's college basketball. Also the World Juniors, with a free key (see below).
- **Live detail:** down and distance, possession, timeouts, red zone, bases, count and outs, power play.
- **Score alerts:** the game lights up in the team's colour for a touchdown, goal or run.
- **Close games:** the bar turns to any game that is close near the end and lights it up in gold.
- **Your games stay in view:** games of your favourite teams, and any single game you follow, are pinned at the front of the bar beside a gold star. Their score bug opens by itself when they start.
- **Scoring animation:** a goal, touchdown, field goal or run in one of your games flashes on the score bug at once. When ESPN says who scored, it crosses the screen in the team's colours for ten seconds. There is no sound unless you switch on the horn for your own teams in Settings. It never takes a click. Other games show it on the score bug only.
- **My teams:** a card with each favourite's last result, next game, start time and channel.
- **Players and scorers:** open the drawer under the score bug.
- **Honest about old data:** if the feed stops, the last scores stay and are marked as delayed.

## Controls

| Do this | To |
|---|---|
| Click a game | Open or close its score bug |
| Move the mouse over the bar | Show the buttons and hold the page, until the mouse has not moved for 15 seconds |
| Scroll the wheel over the bar | Change page |
| Right-click a game | Follow it, or stop following it |
| Click the gold star, or right-click > My teams | See your teams' last and next games |
| Click the arrow on the score bug | See the periods, players and scorers |
| Right-click the bar, the score bug or the tray icon | My teams, Settings, Pause, Day, Screen, Score bugs, Refresh now, Hide, Quit |

Settings and saved scores are kept in `%LOCALAPPDATA%\ScoreBug`.

## World Juniors

ESPN does not carry this tournament, so its scores come from [API-Sports](https://api-sports.io/), which needs your own free key. Save the key with this line in PowerShell. It is encrypted for your Windows account and stays out of this folder:

```powershell
New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\ScoreBug" | Out-Null; Read-Host "Paste the API-Sports key" -AsSecureString | ConvertFrom-SecureString | Set-Content "$env:LOCALAPPDATA\ScoreBug\api-sports.key"
```

Then switch on World Juniors in Settings. The free plan allows 100 requests a day, so most of them are spent on your favourite team's games.

## Limits

- Scores come from an ESPN web address with no published terms or guarantee for this use. It can change or stop at any time.
- Scores lag the live event: ESPN's own delay, plus up to 15 seconds.
- Unofficial personal project, not connected with ESPN or any league. Team names and logos belong to their owners.

## For development

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
```

```powershell
.venv\Scripts\python -m pytest
```

| Folder | What is in it |
|---|---|
| `scorebug/` | The app |
| `tests/` | Automated tests. None of them uses the network. |
| `tools/` | Screenshot maker, and the document and drawing kit |
| `docs/` | Design specification, decision log, status, project rules |
| `Deliverables/` | Case study, drawings and flow charts, screenshots |
| `legacy/` | Version 1, kept for reference |

Start with [the design specification](docs/02_ScoreBug_Design_Spec.md) and [the decision log](docs/03_Decision_Log.md).

## Credits

Jake (product owner and project lead), with Claude (Anthropic) as AI coworker. Claude wrote the code, tests and drafts. Jake set the requirements. Font: Barlow Condensed, under the SIL Open Font License.
