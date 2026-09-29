"""Standalone native ScoreBug overlay.

BEGINNER OVERVIEW
-----------------
This file is a complete program. It does not need the HTML, PowerShell, or
CMD files used by the other version. It defaults to fixed game panels and
keeps a scrolling ticker available in settings.

The program follows this cycle:
1. Create a small borderless window at the bottom of the screen.
2. Ask ESPN for games for the selected date.
3. Put the returned games into a list of simple dictionaries.
4. Draw the games as broadcast-style panels or as scrolling ticker text.
5. Rotate through pages when there are more games than fit on screen.
6. Open a settings window when the ticker is clicked.

Important beginner terms:
- A class is a reusable blueprint. ``ScoreBugApp`` is the blueprint for the app.
- ``self`` means "this particular app object". It stores values the methods share.
- A method is a function inside a class.
- A callback is a function Tkinter calls later after an event or timer.
- A thread lets network work happen without freezing the window.

Run with: python ScoreBugStandalone.py
"""
# Keep postponed annotations so modern type hints do not need runtime imports.
from __future__ import annotations

# Standard-library modules: no third-party installation is required.
import base64
import hashlib
import json
import queue
import threading
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from pathlib import Path
from tkinter import font as tkfont
from tkinter import messagebox, ttk
from urllib.parse import urlencode
from urllib.request import Request, urlopen

# Each league has its own ESPN scoreboard endpoint.
FEEDS = {
    "NFL": "https://site.web.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard",
    "NHL": "https://site.web.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard",
    "NCAA": "https://site.web.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard",
    "MLB": "https://site.web.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard",
}
# Some servers reject requests without a browser-like User-Agent.
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
REQUEST_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.espn.com/",
}
CACHE_FILE = Path(__file__).with_name("scorebug_cache.json")
LOGO_CACHE_DIR = Path(__file__).with_name("scorebug_logos")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PANEL_WIDTH = 220
PANEL_GAP = 8
PANEL_INTERVAL_MS = 8000


def score_status_label(event: dict, sport: str) -> str:
    """Format ESPN event data as a compact live, upcoming, or final label."""
    status = event.get("status", {})
    event_type = status.get("type", {})
    state = event_type.get("state", "pre")
    detail = str(event_type.get("shortDetail") or event_type.get("description") or "").strip()
    detail_lower = detail.lower()

    if any(word in detail_lower for word in ("postponed", "canceled", "cancelled", "suspended", "delayed")):
        return detail.upper()
    if state == "in":
        if detail and detail_lower not in {"live", "in progress", "scheduled"}:
            return f"LIVE  {detail.upper()}"
        period = status.get("period")
        clock = status.get("displayClock")
        if period and clock:
            period_prefix = {"NFL": "Q", "NCAA": "Q", "NHL": "P", "MLB": "IN"}.get(sport, "P")
            return f"LIVE  {period_prefix}{period} {clock}"
        return "LIVE"
    if state == "post":
        return detail.upper() if detail_lower.startswith("final") else "FINAL"

    event_date = event.get("date")
    if event_date:
        try:
            start_time = datetime.fromisoformat(event_date.replace("Z", "+00:00")).astimezone()
            return start_time.strftime("%I:%M %p").lstrip("0")
        except (AttributeError, TypeError, ValueError):
            pass
    return detail.upper() if detail and detail_lower != "scheduled" else "UPCOMING"


class ScoreBugApp:
    """Owns the native ticker window, score loading, and settings dialog."""

    def __init__(self) -> None:
        # Create a borderless Tk window so only the score strip is visible.
        # Tkinter is Python's built-in library for making desktop windows.
        self.root = tk.Tk()
        self.root.title("ScoreBug Standalone")
        # True removes the title bar, minimize/maximize buttons, and close button.
        self.root.overrideredirect(True)
        # True keeps the ticker above normal application windows.
        self.root.attributes("-topmost", True)
        self.root.configure(bg="#0c1216")

        # Place the strip across the bottom working area of the primary monitor.
        # Ask Windows for the monitor size so the bar can span the screen.
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        self.bar_height = 72
        # geometry uses: width x height + left position + top position.
        self.root.geometry(f"{screen_width}x{self.bar_height}+0+{screen_height - self.bar_height}")

        # These values are changed by the settings dialog.
        # These are the app's current settings. Methods read them through self.
        self.selected_date = date.today().isoformat()
        self.selected_sport = "ALL"
        self.duration = 90
        self.refresh_mode = "cycle"
        self.refresh_interval_seconds = 90
        self.refresh_job = None
        self.display_mode = "panels"
        self.page_index = 0
        self.page_job = None
        # This list starts empty and is filled after ESPN responds.
        self.games: list[dict[str, str]] = []
        self.logo_images: dict[str, tk.PhotoImage] = {}
        # The first drawing starts just off the right side of the screen.
        self.scroll_x = screen_width
        self.loading = False
        self.paused = False
        # Worker threads put completed requests here; Tk reads them safely later.
        self.request_id = 0
        self.result_queue: queue.Queue[tuple[int, list[dict[str, str]], list[str]]] = queue.Queue()
        self.logo_queue: queue.Queue[tuple[int, dict[str, str]]] = queue.Queue()
        self.feed_status = ""

        # Draw the thin red broadcast accent and the scrolling ticker canvas.
        # A Frame is a simple rectangular UI area; this one is the red top line.
        self.accent = tk.Frame(self.root, bg="#e10600", height=4)
        self.accent.pack(fill="x", side="top")
        # Canvas lets us draw text at exact x/y coordinates for animation.
        self.canvas = tk.Canvas(self.root, bg="#101b20", highlightthickness=0, height=68)
        self.canvas.pack(fill="both", expand=True)
        self.controls = tk.Frame(self.root, bg="#101b20")
        self.controls.place(relx=1.0, y=12, anchor="ne")
        self.pause_button = tk.Button(
            self.controls,
            text="Pause",
            command=self.toggle_pause,
            bg="#26343a",
            fg="white",
            activebackground="#3b4c54",
            activeforeground="white",
            relief="flat",
            padx=8,
            pady=2,
        )
        self.pause_button.pack(side="left", padx=3)
        tk.Button(
            self.controls,
            text="Refresh",
            command=self.manual_refresh,
            bg="#26343a",
            fg="white",
            activebackground="#3b4c54",
            activeforeground="white",
            relief="flat",
            padx=8,
            pady=2,
        ).pack(side="left", padx=(0, 8))
        # Clicking anywhere on the ticker opens its settings.
        # bind connects a mouse event to a method. Button-1 means left click.
        self.canvas.bind("<Button-1>", self.open_settings)
        self.root.bind_all("<Escape>", lambda _event: self.root.destroy())
        self.root.bind_all("<space>", self.toggle_pause)
        self.root.bind_all("<Control-r>", self.manual_refresh)
        self.root.bind_all("<F5>", self.manual_refresh)
        self.canvas.focus_set()

        # Schedule UI work on Tk's event loop; no blocking work happens here.
        # after(milliseconds, function) schedules a function without blocking.
        self.root.after(35, self.animate)
        self.root.after(250, self.check_results)
        self.root.after(250, self.check_logo_results)
        self.root.after(300, self.refresh)
        self.schedule_refresh()

    def fetch_feed(self, url: str, date_query: str) -> dict:
        """Download one league's JSON scoreboard from ESPN's web API host."""
        parameters = urlencode({
            "region": "us",
            "lang": "en",
            "contentorigin": "espn",
            "dates": date_query,
        })
        request = Request(f"{url}?{parameters}", headers=REQUEST_HEADERS)
        with urlopen(request, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("events", []), list):
            raise ValueError("ESPN returned an unexpected scoreboard payload")
        return data

    @staticmethod
    def team_logo_url(team: dict) -> str:
        """Support both ESPN's singular logo field and its older logos list."""
        logo = team.get("logo")
        if isinstance(logo, str) and logo:
            return logo
        logos = team.get("logos", [])
        if logos and isinstance(logos[0], dict):
            return logos[0].get("href", "")
        return ""

    def load_scores(self, date_query: str, request_id: int) -> None:
        """Fetch leagues concurrently and always post one completion result."""
        games_by_sport: dict[str, list[dict[str, str]]] = {}
        failed_sports: set[str] = set()
        try:
            with ThreadPoolExecutor(max_workers=len(FEEDS)) as executor:
                requests = {
                    executor.submit(self.fetch_feed, url, date_query): sport
                    for sport, url in FEEDS.items()
                }
                for future in as_completed(requests):
                    sport = requests[future]
                    try:
                        data = future.result()
                        sport_games = []
                        for event in data.get("events", []):
                            competitors = event.get("competitions", [{}])[0].get("competitors", [])
                            home = next((item for item in competitors if item.get("homeAway") == "home"), {})
                            away = next((item for item in competitors if item.get("homeAway") == "away"), {})
                            event_type = event.get("status", {}).get("type", {})
                            home_team = home.get("team", {})
                            away_team = away.get("team", {})
                            sport_games.append({
                                "sport": sport,
                                "home": home_team.get("abbreviation", "HOME"),
                                "away": away_team.get("abbreviation", "AWAY"),
                                "home_score": str(home.get("score", "-")),
                                "away_score": str(away.get("score", "-")),
                                "state": event_type.get("state", "pre"),
                                "detail": event_type.get("shortDetail") or event_type.get("description") or "Scheduled",
                                "status_text": score_status_label(event, sport),
                                "home_logo_url": self.team_logo_url(home_team),
                                "away_logo_url": self.team_logo_url(away_team),
                            })
                        games_by_sport[sport] = sport_games
                    except Exception:
                        failed_sports.add(sport)
        except Exception:
            failed_sports.update(sport for sport in FEEDS if sport not in games_by_sport)
        finally:
            games = [game for sport in FEEDS for game in games_by_sport.get(sport, [])]
            ordered_failures = [sport for sport in FEEDS if sport in failed_sports]
            self.result_queue.put((request_id, games, ordered_failures))

    def download_logo(self, logo_url: str) -> str:
        """Fetch one PNG logo into a disk cache and return its local path."""
        if not logo_url:
            return ""
        cache_url = logo_url.replace("/scoreboard/", "/")
        cache_path = LOGO_CACHE_DIR / f"{hashlib.sha256(cache_url.encode('utf-8')).hexdigest()}.png"
        try:
            if cache_path.is_file():
                with cache_path.open("rb") as cached_file:
                    if cached_file.read(8) == PNG_SIGNATURE:
                        return str(cache_path)
                cache_path.unlink(missing_ok=True)

            request = Request(cache_url, headers={
                "User-Agent": USER_AGENT,
                "Accept": "image/png,image/*;q=0.8,*/*;q=0.5",
                "Referer": "https://www.espn.com/",
            })
            with urlopen(request, timeout=8) as response:
                image_data = response.read(1_000_001)
            if len(image_data) > 1_000_000 or not image_data.startswith(PNG_SIGNATURE):
                return ""
            LOGO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            temporary_path = cache_path.with_suffix(".tmp")
            temporary_path.write_bytes(image_data)
            temporary_path.replace(cache_path)
            return str(cache_path)
        except (OSError, TimeoutError):
            return ""

    def start_logo_load(self, request_id: int, games: list[dict[str, str]]) -> None:
        """Download missing logos in the background after scores are visible."""
        logo_urls = {
            game.get(key, "")
            for game in games
            for key in ("home_logo_url", "away_logo_url")
            if game.get(key)
        }
        if logo_urls:
            threading.Thread(target=self.load_logos, args=(request_id, logo_urls), daemon=True).start()

    def load_logos(self, request_id: int, logo_urls: set[str]) -> None:
        """Resolve unique logo URLs concurrently and return local cache paths."""
        logo_paths: dict[str, str] = {}
        try:
            with ThreadPoolExecutor(max_workers=min(8, len(logo_urls))) as executor:
                downloads = {executor.submit(self.download_logo, url): url for url in logo_urls}
                for future in as_completed(downloads):
                    url = downloads[future]
                    try:
                        logo_paths[url] = future.result()
                    except Exception:
                        logo_paths[url] = ""
        except Exception:
            pass
        self.logo_queue.put((request_id, logo_paths))

    def refresh(self) -> None:
        """Start a score refresh without freezing the ticker window."""
        # Do not start a second request while one is already running.
        if self.loading:
            return
        if self.page_job is not None:
            self.root.after_cancel(self.page_job)
            self.page_job = None
        self.loading = True
        self.feed_status = ""
        self.request_id += 1
        request_id = self.request_id
        date_query = self.selected_date.replace("-", "")
        self.canvas.delete("all")
        # Show immediate feedback while the network request is in progress.
        self.canvas.create_text(18, 37, anchor="w", text="LOADING SCORES...", fill="white", font=("Segoe UI", 13, "bold"))
        # Daemon means the worker will not keep Python alive after the window closes.
        threading.Thread(target=self.load_scores, args=(date_query, request_id), daemon=True).start()

    def manual_refresh(self, _event=None) -> str:
        """Refresh immediately when the user presses Ctrl+R or F5."""
        self.refresh()
        return "break"

    def toggle_pause(self, _event=None) -> str:
        """Pause or resume movement without hiding the current scores."""
        self.paused = not self.paused
        self.pause_button.configure(text="Resume" if self.paused else "Pause")
        self.canvas.delete("pause-indicator")
        if self.paused:
            if self.display_mode == "panels":
                self.draw_scores()
            else:
                self.canvas.create_text(
                    max(90, self.root.winfo_width() - 16),
                    18,
                    anchor="e",
                    text="PAUSED",
                    fill="#ffcc00",
                    font=("Segoe UI", 10, "bold"),
                    tags="pause-indicator",
                )
        if self.paused:
            if self.page_job is not None:
                self.root.after_cancel(self.page_job)
                self.page_job = None
        else:
            self.schedule_page_turn()
        return "break"

    def read_cached_scores(self, selected_date: str) -> list[dict[str, str]]:
        """Return the last successful scores for a date, if available."""
        try:
            cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            games = cache.get(selected_date, [])
            return games if isinstance(games, list) else []
        except (OSError, json.JSONDecodeError, AttributeError):
            return []

    def write_cached_scores(self, selected_date: str, games: list[dict[str, str]]) -> None:
        """Persist successful scores for temporary feed outages."""
        try:
            cache = {}
            if CACHE_FILE.exists():
                loaded = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    cache = loaded
            cache[selected_date] = games
            temporary_file = CACHE_FILE.with_suffix(".tmp")
            temporary_file.write_text(json.dumps(cache), encoding="utf-8")
            temporary_file.replace(CACHE_FILE)
        except (OSError, TypeError, json.JSONDecodeError):
            pass

    def check_results(self) -> None:
        """Move completed worker results onto the visible ticker."""
        try:
            # get_nowait reads without freezing. The queue was filled by the worker.
            request_id, games, failed_sports = self.result_queue.get_nowait()
            if request_id != self.request_id:
                self.root.after(250, self.check_results)
                return
            self.page_index = 0
            self.loading = False
            self.feed_status = ""
            cached_games = self.read_cached_scores(self.selected_date)
            if len(failed_sports) == len(FEEDS):
                self.games = cached_games
                if self.games:
                    self.feed_status = "OFFLINE CACHE"
                    self.scroll_x = self.root.winfo_width()
                    self.draw_scores()
                else:
                    self.draw_message("SCORE FEED UNAVAILABLE")
            elif failed_sports:
                stale_games = [game for game in cached_games if game.get("sport") in failed_sports]
                self.games = games + stale_games
                self.feed_status = f"PARTIAL: {', '.join(failed_sports)}"
                self.scroll_x = self.root.winfo_width()
                if self.games:
                    self.draw_scores()
                else:
                    self.draw_message("SCORE FEED PARTIAL")
                    self.draw_feed_status()
            else:
                self.games = games
                self.write_cached_scores(self.selected_date, self.games)
                self.scroll_x = self.root.winfo_width()
                self.draw_scores()
            if self.games:
                self.start_logo_load(request_id, self.games)
            self.schedule_page_turn()
        except queue.Empty:
            # No response yet; the next scheduled check will try again.
            pass
        self.root.after(250, self.check_results)

    def filtered_games(self) -> list[dict[str, str]]:
        """Return games for the selected sport, with live games first."""
        # A list comprehension creates a new list containing matching games.
        games = self.games if self.selected_sport == "ALL" else [game for game in self.games if game["sport"] == self.selected_sport]
        order = {"in": 0, "pre": 1, "post": 2}
        # sorted creates a new list. lambda tells sorted which value to compare.
        return sorted(games, key=lambda game: order.get(game["state"], 3))

    def game_text(self, game: dict[str, str]) -> str:
        """Convert one normalized game into ticker text."""
        status = game.get("status_text") or self.cached_status_text(game)
        return f"{game['sport']}  {game['away']} {game['away_score']} - {game['home']} {game['home_score']}  [{status}]"

    def draw_message(self, message: str) -> None:
        """Replace the ticker with a status message."""
        self.canvas.delete("all")
        self.canvas.create_text(18, 37, anchor="w", text=message, fill="#a7b2b6", font=("Segoe UI", 13, "bold"))

    def draw_feed_status(self) -> None:
        """Show cache or partial-feed status in the reserved control area."""
        if self.feed_status:
            self.canvas.create_text(
                self.root.winfo_width() - self.controls.winfo_reqwidth() // 2,
                37,
                anchor="center",
                text=self.feed_status,
                fill="#ffcc00",
                font=("Segoe UI", 7, "bold"),
                tags="status-indicator",
            )

    def draw_scores(self) -> None:
        """Draw the selected game display mode."""
        games = self.filtered_games()
        if not games:
            self.draw_message(f"NO GAMES FOR {self.selected_date}")
            self.draw_feed_status()
            return
        self.canvas.delete("all")
        if self.display_mode == "panels":
            self.draw_score_panels(games)
        else:
            self.draw_ticker(games)
        self.draw_feed_status()

    def draw_ticker(self, games: list[dict[str, str]]) -> None:
        """Draw two copies of the scores so the ticker loops continuously."""
        # join combines many strings with a separator between each game.
        separator = "     |     "
        text = separator.join(self.game_text(game) for game in games) + separator
        # Drawing the text twice makes the end of the ticker flow into its start.
        self.canvas.create_text(self.scroll_x, 37, anchor="w", text=text + text, fill="white", font=("Segoe UI", 13, "bold"), tags="ticker")
        ticker_font = tkfont.Font(family="Segoe UI", size=13, weight="bold")
        copy_width = ticker_font.measure(text)
        for copy in range(2):
            prefix = ""
            for game in games:
                game_text = self.game_text(game)
                away_prefix = f"{game['sport']}  "
                home_prefix = f"{away_prefix}{game['away']} {game['away_score']} - "
                self.draw_logo(game.get("away_logo", ""), self.scroll_x + copy * copy_width + ticker_font.measure(prefix + away_prefix) + 8)
                self.draw_logo(game.get("home_logo", ""), self.scroll_x + copy * copy_width + ticker_font.measure(prefix + home_prefix) + 8)
                prefix += game_text + separator
        if self.paused:
            self.canvas.create_text(
                max(90, self.root.winfo_width() - 16),
                18,
                anchor="e",
                text="PAUSED",
                fill="#ffcc00",
                font=("Segoe UI", 10, "bold"),
                tags="pause-indicator",
            )

    def panel_capacity(self) -> int:
        """Return how many fixed-width panels fit beside the overlay controls."""
        controls_width = self.controls.winfo_reqwidth()
        available_width = max(1, self.canvas.winfo_width() - controls_width - 28)
        return max(1, (available_width + PANEL_GAP) // (PANEL_WIDTH + PANEL_GAP))

    def draw_score_panels(self, games: list[dict[str, str]]) -> None:
        """Draw one page of fixed-width broadcast-style game panels."""
        capacity = self.panel_capacity()
        page_count = (len(games) + capacity - 1) // capacity
        self.page_index %= page_count
        visible_games = games[self.page_index * capacity:(self.page_index + 1) * capacity]
        for index, game in enumerate(visible_games):
            left = 14 + index * (PANEL_WIDTH + PANEL_GAP)
            top = 7
            right = left + PANEL_WIDTH
            self.canvas.create_rectangle(
                left,
                top,
                right,
                63,
                fill="#172429",
                outline="#34444a",
                width=1,
                tags="panel",
            )
            self.canvas.create_text(
                left + 9,
                17,
                anchor="w",
                text=game.get("sport", "SPORT"),
                fill="#9aadb2",
                font=("Segoe UI", 8, "bold"),
                tags="panel",
            )
            status_text = game.get("status_text") or self.cached_status_text(game)
            if game.get("state") == "in":
                status_color = "#ff625a"
            elif game.get("state") == "post":
                status_color = "#a6b2b5"
            else:
                status_color = "#76cdb0"
            status_font = tkfont.Font(family="Segoe UI", size=8, weight="bold")
            max_status_width = PANEL_WIDTH - 76
            while status_text and status_font.measure(status_text) > max_status_width:
                status_text = status_text[:-1]
            if len(status_text) < len(game.get("status_text") or self.cached_status_text(game)):
                status_text = status_text[:-3].rstrip() + "..."
            self.canvas.create_text(
                right - 9,
                17,
                anchor="e",
                text=status_text,
                fill=status_color,
                font=status_font,
                tags="panel",
            )
            for row, side in enumerate(("away", "home")):
                center_y = 31 + row * 17
                self.draw_logo(game.get(f"{side}_logo", ""), left + 18, center_y, tags="panel")
                self.canvas.create_text(
                    left + 31,
                    center_y,
                    anchor="w",
                    text=game.get(side, side.upper()),
                    fill="#e8eff0",
                    font=("Segoe UI", 10, "bold"),
                    tags="panel",
                )
                score = game.get(f"{side}_score", "-")
                self.canvas.create_text(
                    right - 10,
                    center_y,
                    anchor="e",
                    text=score if score not in {"", "-"} else "--",
                    fill="white",
                    font=("Segoe UI", 12, "bold"),
                    tags="panel",
                )
        if page_count > 1:
            self.canvas.create_text(
                self.root.winfo_width() - self.controls.winfo_reqwidth() // 2,
                51,
                anchor="center",
                text=f"{self.page_index + 1} / {page_count}",
                fill="#9aadb2",
                font=("Segoe UI", 8),
                tags="panel-page",
            )
        if self.paused:
            self.canvas.create_text(
                self.root.winfo_width() - self.controls.winfo_reqwidth() // 2,
                51,
                anchor="center",
                text="PAUSED",
                fill="#ffcc00",
                font=("Segoe UI", 8, "bold"),
                tags="pause-indicator",
            )

    @staticmethod
    def cached_status_text(game: dict[str, str]) -> str:
        """Provide readable labels for score-cache entries from older versions."""
        state = game.get("state", "pre")
        detail = game.get("detail", "").strip()
        if state == "in":
            return f"LIVE  {detail.upper()}" if detail and detail.lower() != "live" else "LIVE"
        if state == "post":
            return detail.upper() if detail.lower().startswith("final") else "FINAL"
        return detail.upper() if detail and detail.lower() != "scheduled" else "UPCOMING"

    def draw_logo(self, logo_data: str, x: float, y: float = 37, tags: str = "ticker") -> None:
        """Draw a small cached logo, leaving the text ticker as fallback."""
        if not logo_data:
            return
        try:
            image = self.logo_images.get(logo_data)
            if image is None:
                if logo_data.startswith(("iVBORw0KGgo", "R0lGOD")):
                    image = tk.PhotoImage(data=logo_data)
                else:
                    image = tk.PhotoImage(file=logo_data)
                scale = max(image.width(), image.height()) // 18
                if scale > 1:
                    image = image.subsample(scale, scale)
                self.logo_images[logo_data] = image
            self.canvas.create_image(x, y, image=image, anchor="center", tags=tags)
        except tk.TclError:
            return

    def check_logo_results(self) -> None:
        """Attach downloaded local logos to games on Tk's UI thread."""
        try:
            request_id, logo_paths = self.logo_queue.get_nowait()
            if request_id == self.request_id:
                changed = False
                for game in self.games:
                    for side in ("home", "away"):
                        logo_url = game.get(f"{side}_logo_url", "")
                        if logo_url in logo_paths:
                            game[f"{side}_logo"] = logo_paths[logo_url]
                            changed = changed or bool(logo_paths[logo_url])
                if changed:
                    self.draw_scores()
        except queue.Empty:
            pass
        self.root.after(250, self.check_logo_results)

    def animate(self) -> None:
        """Move the score text left and restart it after one copy passes."""
        if self.display_mode == "ticker" and self.games and not self.loading and not self.paused:
            # Smaller numbers move more slowly; larger numbers move faster.
            self.scroll_x -= 2
            self.canvas.move("ticker", -2, 0)
            items = self.canvas.bbox("ticker")
            if items and self.scroll_x < -max(200, items[2] // 2):
                reset_x = self.root.winfo_width()
                self.canvas.move("ticker", reset_x - self.scroll_x, 0)
                self.scroll_x = reset_x
                if self.refresh_mode == "cycle":
                    self.refresh()
        self.root.after(max(15, int(self.duration * 35 / 90)), self.animate)

    def schedule_refresh(self) -> None:
        """Schedule the next periodic refresh based on the chosen mode."""
        if self.refresh_job is not None:
            try:
                self.root.after_cancel(self.refresh_job)
            except Exception:
                pass
            self.refresh_job = None

        if self.refresh_mode != "timer":
            return

        self.refresh_job = self.root.after(self.refresh_interval_seconds * 1000, self.periodic_refresh)

    def periodic_refresh(self) -> None:
        """Refresh scores on the selected interval or after a completed cycle."""
        if self.refresh_mode != "timer":
            return
        self.refresh()
        self.schedule_refresh()

    def schedule_page_turn(self) -> None:
        """Schedule the next panel page when not all games fit on screen."""
        if self.page_job is not None:
            self.root.after_cancel(self.page_job)
            self.page_job = None
        games = self.filtered_games()
        page_count = (len(games) + self.panel_capacity() - 1) // self.panel_capacity()
        if self.display_mode == "panels" and page_count > 1 and not self.paused and not self.loading:
            self.page_job = self.root.after(PANEL_INTERVAL_MS, self.advance_page)

    def advance_page(self) -> None:
        """Show the next panel page and refresh after a complete page cycle."""
        self.page_job = None
        if self.display_mode != "panels" or self.paused or self.loading:
            return
        games = self.filtered_games()
        capacity = self.panel_capacity()
        page_count = (len(games) + capacity - 1) // capacity
        if page_count <= 1:
            return
        self.page_index = (self.page_index + 1) % page_count
        wrapped = self.page_index == 0
        self.draw_scores()
        if wrapped and self.refresh_mode == "cycle":
            self.refresh()
        else:
            self.schedule_page_turn()

    def open_settings(self, _event=None) -> None:
        """Open the date, speed, sport, and return controls."""
        # Toplevel creates a second window owned by the main ticker window.
        settings = tk.Toplevel(self.root)
        settings.title("ScoreBug Settings")
        settings.attributes("-topmost", True)
        settings.resizable(False, False)
        settings.configure(bg="#101b20")
        settings.geometry("560x285")

        tk.Label(settings, text="Date (YYYY-MM-DD)", bg="#101b20", fg="#dce5e8").grid(row=0, column=0, padx=10, pady=12, sticky="w")
        # StringVar connects a Python value to an Entry text box.
        date_var = tk.StringVar(value=self.selected_date)
        tk.Entry(settings, textvariable=date_var, width=13).grid(row=0, column=1, padx=5, pady=12)
        tk.Button(settings, text="Today", command=lambda: date_var.set(date.today().isoformat())).grid(row=0, column=2, padx=5)

        tk.Label(settings, text="Ticker speed", bg="#101b20", fg="#dce5e8").grid(row=1, column=0, padx=10, sticky="w")
        # Scale is a slider. The value is the animation duration in seconds.
        speed = tk.Scale(settings, from_=30, to=180, orient="horizontal", length=180, bg="#101b20", fg="white", highlightthickness=0)
        speed.set(self.duration)
        speed.grid(row=1, column=1, columnspan=2, sticky="w")

        tk.Label(settings, text="Sport", bg="#101b20", fg="#dce5e8").grid(row=2, column=0, padx=10, pady=8, sticky="w")
        # Combobox gives the user a drop-down list of sport filters.
        sport = ttk.Combobox(settings, values=["ALL", *FEEDS.keys()], state="readonly", width=10)
        sport.set(self.selected_sport)
        sport.grid(row=2, column=1, sticky="w")

        tk.Label(settings, text="Display", bg="#101b20", fg="#dce5e8").grid(row=3, column=0, padx=10, pady=8, sticky="w")
        display_mode = ttk.Combobox(settings, values=["Broadcast panels", "Scrolling ticker"], state="readonly", width=16)
        display_mode.set("Broadcast panels" if self.display_mode == "panels" else "Scrolling ticker")
        display_mode.grid(row=3, column=1, sticky="w")

        tk.Label(settings, text="Auto refresh", bg="#101b20", fg="#dce5e8").grid(row=4, column=0, padx=10, pady=8, sticky="w")
        refresh_mode = ttk.Combobox(settings, values=["Cycle complete", "Every N seconds"], state="readonly", width=16)
        refresh_mode.set("Cycle complete" if self.refresh_mode == "cycle" else "Every N seconds")
        refresh_mode.grid(row=4, column=1, sticky="w")

        tk.Label(settings, text="Seconds", bg="#101b20", fg="#dce5e8").grid(row=5, column=0, padx=10, pady=8, sticky="w")
        interval = tk.Scale(settings, from_=30, to=600, orient="horizontal", length=180, bg="#101b20", fg="white", highlightthickness=0)
        interval.set(self.refresh_interval_seconds)
        interval.grid(row=5, column=1, columnspan=2, sticky="w")

        def apply_and_close() -> None:
            """Validate settings, save them, close the dialog, and reload."""
            try:
                chosen = date_var.get().strip()
                # This raises ValueError if the user types an invalid date.
                date.fromisoformat(chosen)
            except ValueError:
                messagebox.showerror("Invalid date", "Use YYYY-MM-DD.", parent=settings)
                return
            # Copy the dialog values back into the main app object.
            self.selected_date = chosen
            self.selected_sport = sport.get()
            self.duration = int(speed.get())
            self.display_mode = "panels" if display_mode.get() == "Broadcast panels" else "ticker"
            self.page_index = 0
            self.refresh_mode = "cycle" if refresh_mode.get() == "Cycle complete" else "timer"
            self.refresh_interval_seconds = int(interval.get())
            settings.destroy()
            self.schedule_refresh()
            # Closing the dialog and refreshing makes the change visible.
            # Allow a newer request to replace an older one still finishing.
            self.loading = False
            self.refresh()

        tk.Button(settings, text="Apply and refresh", command=apply_and_close).grid(row=6, column=1, pady=12, sticky="w")
        tk.Button(settings, text="Close", command=settings.destroy).grid(row=6, column=2, pady=12, sticky="w")
        settings.bind("<Escape>", lambda _event: settings.destroy())
        settings.protocol("WM_DELETE_WINDOW", settings.destroy)

    def run(self) -> None:
        """Start Tk's event loop and keep the overlay alive."""
        self.root.mainloop()


if __name__ == "__main__":
    # Only start the application when this file is run directly.
    ScoreBugApp().run()
