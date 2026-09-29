# ScoreBug

ScoreBug is a small Windows sports scoreboard overlay. It fetches game data from ESPN and displays a scrolling score ticker above other windows.

This folder contains two implementations:

- `ScoreBugStandalone.py` is the recommended native version. It uses Python and Tkinter and does not require third-party Python packages.
- `ScoreBugOverlay.html` and its launcher scripts are the older browser-based version.

## Native Version

Run the native overlay from PowerShell or Command Prompt:

```powershell
python ScoreBugStandalone.py
```

You can also open `ScoreBugStandalone.py` in VS Code and run it with the selected Python interpreter.

Requirements:

- Windows
- Python 3.9 or newer
- Tkinter, normally included with the standard Windows Python installation
- Internet access for live ESPN scores

The app starts as a borderless, always-on-top ticker across the bottom of the primary monitor. Click the ticker to open settings.

## Controls

- **Pause** button: stop or resume ticker movement
- **Refresh** button: fetch the latest scores immediately
- **Space**: pause or resume
- **Ctrl+R** or **F5**: refresh immediately
- **Escape**: close the overlay
- Click the ticker: open settings

Settings include:

- Date to display
- Ticker speed
- Sport filter: All, NFL, NHL, NCAA, or MLB
- Automatic refresh mode: after a complete ticker cycle or at a selected interval

## How The Code Works

`ScoreBugApp` owns the application and its Tkinter windows.

1. Tkinter creates a borderless overlay window and canvas.
2. The app starts a background thread so network requests do not freeze the UI.
3. ESPN scoreboard feeds are requested for NFL, NHL, NCAA football, and MLB.
4. Each response is normalized into a small game dictionary containing teams, scores, status, sport, and logo data.
5. Results are placed in a thread-safe queue.
6. Tkinter periodically checks that queue and redraws the ticker on the UI thread.
7. The ticker moves left every animation interval and draws two copies of the text so the loop appears continuous.

The app uses ESPN's team logo URLs when available. Logos are downloaded in the background, converted into Tkinter image data, and displayed over the text ticker. If a logo cannot be loaded, the team abbreviation remains visible.

## Reliability Features

### Stale response protection

Every refresh receives a request ID. If settings change while an older network request is finishing, the older response is ignored instead of replacing the newer selection.

### Background loading

Network requests run on daemon threads. The ticker remains responsive while ESPN is loading.

### Offline cache

Successful results are saved to `scorebug_cache.json` beside the script. If all feeds fail, the app shows cached scores for the selected date and labels them as cached.

The cache is generated at runtime and can be deleted safely if it becomes outdated.

### Feed fallback

If a direct ESPN request fails, the app retries through the configured fallback route before reporting a feed outage.

## Tests And Validation

The focused tests are in `test_refresh_cycle.py`. If pytest is installed, run:

```powershell
python -m pytest -q
```

The project can always be syntax-checked without pytest:

```powershell
python -m py_compile ScoreBugStandalone.py test_refresh_cycle.py
```

The tests cover automatic refresh scheduling, stale response protection, and cache round-tripping.

## Other Launchers

The folder also contains browser and native-host launchers for the older HTML implementation:

- `LaunchScoreBug.cmd`
- `LaunchScoreBugOverlay.cmd`
- `LaunchScoreBugOverlay.ps1`
- `StartScoreBugNative.ps1`
- `StartScoreBugOverlay.ps1`

These launch the HTML overlay and may require Microsoft Edge or Google Chrome. They are separate from `ScoreBugStandalone.py`.

## Project Files

- `ScoreBugStandalone.py`: current native Tkinter implementation
- `test_refresh_cycle.py`: focused regression tests
- `scorebug_cache.json`: generated local score cache
- `ScoreBug.py`: earlier Python/browser implementation
- `ScoreBug.html`: earlier browser UI
- `ScoreBugOverlay.html`: browser overlay UI
- `*.cmd` and `*.ps1`: launcher scripts
