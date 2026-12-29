<p align="center">
  <img src="docs/images/hero.png" alt="ScoreBug: four score bugs above the bottom line of NFL games" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-2.1.0-E4002B" alt="Version 2.1.0">
  <img src="https://img.shields.io/badge/platform-Windows-1D428A" alt="Platform: Windows">
  <img src="https://img.shields.io/badge/python-3.11%2B-FFC72C" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/display-Qt%20%28PySide6%29-552583" alt="Display: Qt, PySide6">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-007A33" alt="License: MIT"></a>
</p>

<p align="center">
  <a href="#get-started">Get started</a> ·
  <a href="#features">Features</a> ·
  <a href="#controls">Controls</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="Deliverables/01_Documents/SB-DOC-001_ScoreBug_Engineering_Case_Study.pdf">Case study</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

ScoreBug puts today's games on your Windows desktop. A thin **bottom line** pages through every league you follow, and a floating **score bug** shows the clock, the situation and the score of any game you click.

*Pictures on this page use made-up games and letter badges. The app shows real games with team logos.*

## Get started

**Easiest:** download **`ScoreBug-…-Setup.exe`** from the [latest release](https://github.com/thatsacoolbreeze/ScoreBug/releases/latest) and open it. It needs 64-bit Windows 10 or 11, and nothing else. The file is not signed, so Windows may warn about an unknown publisher: choose **More info**, then **Run anyway**. Remove it under Settings > Apps.

**From the source,** with [Python](https://www.python.org/downloads/) 3.11 or newer:

1. Get the files: **Code > Download ZIP** and unzip it, or

   ```powershell
   git clone https://github.com/thatsacoolbreeze/ScoreBug.git
   ```

2. Double-click **`ScoreBug.cmd`**. The first start sets it up, which takes a minute or two.

No games on right now? Try it with made-up live ones:

```powershell
.\ScoreBug.cmd --demo
```

## See it in 30 seconds

[![Watch the demo video: a touchdown crosses the screen](docs/images/demo-video.png)](docs/demo.mp4)

Made-up games and players, no sound. Press the picture to play it on GitHub.

## Features

### Every game along the edge of your screen

![The bottom line showing NFL, NHL, NBA and MLB games](docs/images/bottom-line.png)

- **Seven leagues:** NFL, NHL, NBA, MLB, college football, men's college basketball and the [World Juniors](#world-juniors).
- **Live detail:** down and distance, possession, red zone, bases, count, outs and power play.
- **Out of the way:** maximized windows stop at the bar, as they do at the taskbar. Put it at the top or bottom of any screen.

### A score bug for the games you care about

![Two score bugs with players and scoring open](Deliverables/03_Images/screenshots/23_players_and_scorers.png)

- Click a game to open its score bug, and drag it anywhere. Up to four line up in a row or two by two.
- Open the drawer for the score by period, the best players and who scored.

### Scoring animation

![A touchdown animation crossing the screen above the bottom line](docs/images/scoring.gif)

- A score in a game you follow flashes at once, then crosses the screen in the team's colours when ESPN names the scorer. It stays for ten seconds (shortened here) and never takes a click.
- Other games show it on the score bug only. There is no sound unless you switch it on.

### Replay a finished game

- Right-click the bar, choose **Replay** and pick a finished NHL, NFL, NBA or college game. It plays in its own score bug at 10, 30 or 60 times speed, marked REPLAY, with the scoring animations. The bar keeps showing live scores.
- Games of your teams are also recorded on your PC while ScoreBug runs, so you can replay those of any league later. The newest 30 are kept.

### Your teams first

<p align="center">
  <img src="Deliverables/03_Images/screenshots/26_my_teams.png" alt="The My teams card with each team's last result and next game" width="520">
</p>

- Favourite teams, and any single game you follow, stay pinned at the front of the bar.
- **My teams** shows each favourite's last result, next game and channel.
- When any game is close near the end, the bar turns to it and lights it up in gold.
- If the feed stops, the last scores stay up and are clearly marked as delayed.

## Controls

| Do this | To |
|---|---|
| Click a game | Open or close its score bug |
| Move the mouse over the bar | Show the buttons and hold the page, until the mouse has not moved for 15 seconds |
| Scroll the wheel over the bar | Change page |
| Right-click a game | Follow it, or stop following it |
| Click the gold star | See your teams' last and next games |
| Click the arrow on the score bug | See the periods, players and scorers |
| Right-click the bar, the score bug or the tray icon | My teams, Settings, Pause, Day, Screen, Score bugs, Refresh now, Hide, Quit |

Settings and saved scores are kept in `%LOCALAPPDATA%\ScoreBug`.

<a id="world-juniors"></a>
<details>
<summary><b>Setting up the World Juniors</b> (needs a free key)</summary>

<br>

ESPN does not carry this tournament, so its scores come from [API-Sports](https://api-sports.io/), which needs your own free key. Save the key with this line in PowerShell. It is encrypted for your Windows account and stays out of this folder:

```powershell
New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\ScoreBug" | Out-Null; Read-Host "Paste the API-Sports key" -AsSecureString | ConvertFrom-SecureString | Set-Content "$env:LOCALAPPDATA\ScoreBug\api-sports.key"
```

Then switch on World Juniors in Settings. The free plan allows 100 requests a day, so most of them are spent on your favourite team's games.

</details>

## How it works

[![Plain-language schematic of ScoreBug: ask, tidy up, decide, show](Deliverables/02_System_Drawings/png/SB-SYS-001_how_it_works.png)](Deliverables/02_System_Drawings/ScoreBug_System_Drawings.pdf)

Fetching, reading and deciding are plain Python with no display code. The display is Qt. Each league refreshes on its own timer: every 8 seconds while one of your teams plays, every 15 seconds while another game is live, and much less often when nothing is on.

| Read | For |
|---|---|
| [Case study](Deliverables/01_Documents/SB-DOC-001_ScoreBug_Engineering_Case_Study.pdf) | The problem, the decisions and the results, in 10 pages |
| [System drawings](Deliverables/02_System_Drawings/ScoreBug_System_Drawings.pdf) | Nine drawings and flow charts |
| [Screenshot book](Deliverables/01_Documents/SB-DOC-004_ScoreBug_Screenshots.pdf) | Every screen and state |
| [Design specification](docs/02_ScoreBug_Design_Spec.md) | How it looks, behaves and is built |
| [Decision log](docs/03_Decision_Log.md) | What was decided, what else was considered, and why |
| [Status](docs/04_Status_and_Next_Steps.md) | What has been checked in live games, and what has not |

## Development

After the first start, from the project folder:

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
```

```powershell
.venv\Scripts\python -m pytest
```

There are 396 automated tests, and none of them uses the network.

| Folder | What is in it |
|---|---|
| [`scorebug/`](scorebug) | The app |
| [`tests/`](tests) | Automated tests |
| [`docs/`](docs) | Specification, decisions, status and the pictures on this page |
| [`Deliverables/`](Deliverables) | Case study, drawings and screenshots |
| [`tools/`](tools) | Screenshot, video and installer makers, and the document and drawing kit |
| [`legacy/`](legacy) | Version 1, kept for reference |

## Limits

- Scores come from an ESPN web address with no published terms or guarantee for this use. It can change or stop at any time.
- Scores lag the live event: ESPN's own delay, plus up to 8 seconds for your teams and 15 for other games. World Juniors scores can be a minute or more behind, because of the request limit.
- Some parts have not been seen in a live game yet, including NHL, the World Juniors and the full-screen animation. The [status page](docs/04_Status_and_Next_Steps.md) keeps the list.

## Credits

**Jake**, product owner and project lead, set the requirements, made decisions and tested it in live games. **Claude** (Anthropic), AI coworker, wrote the code, tests and drafts.

ScoreBug is an unofficial personal project, not connected with ESPN or any league.

## License

ScoreBug's own code and documents are under the [MIT License](LICENSE). It does not cover other people's material:

- Team and league names, logos and colours belong to their owners.
- Scores and other data belong to ESPN and API-Sports, including the samples in `tests/fixtures/`.
- The Barlow Condensed font is under the [SIL Open Font License](scorebug/assets/fonts/OFL.txt).
