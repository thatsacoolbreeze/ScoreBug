"""Load, check and save the user's settings.

The file is hand-editable, so nothing in it is trusted: each field is checked on
its own and a bad value falls back to the default without touching the others.
"""
from __future__ import annotations

import json
import math
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .leagues import DEFAULT_LEAGUES, LEAGUES

FILE_NAME = "settings.json"
BAD_FILE_NAME = "settings.bad.json"
MAX_FOLLOWED = 20
_MAX_BYTES = 256 * 1024


@dataclass
class Settings:
    leagues: list[str] = field(default_factory=lambda: list(DEFAULT_LEAGUES))
    favourites: list[str] = field(default_factory=list)  # "NFL:BUF"
    followed: list[str] = field(default_factory=list)    # single games, "NFL:401547"
    motion: str = "pages"          # "pages" | "scroll"
    edge: str = "bottom"           # "bottom" | "top"
    monitor: str = ""              # screen name, "" = primary
    scale: float = 1.0             # 0.8 to 1.6
    page_seconds: int = 8          # 4 to 30
    scroll_speed: int = 3          # 1 to 5
    show_odds: bool = False
    score_alerts: bool = True
    use_24h: bool = False
    close_alerts: bool = True      # say when a game is close near the end
    auto_open: bool = True         # open the score bug when one of my games starts
    bug_layout: str = "row"        # "row" | "block", for several score bugs
    splash: bool = True            # scoring animation in my teams' games, and on the bug
    horn: bool = False             # with a horn when one of my teams scores
    reserve_space: bool = True     # keep maximized windows clear of the bar
    replay_speed: int = 30         # 10, 30 or 60 times
    day: str = "today"             # "today" | "yesterday" | "tomorrow"; never saved
    bug_pos: list[int] | None = None


def data_dir() -> Path:
    if home := os.environ.get("SCOREBUG_HOME"):
        return Path(home)
    base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    return Path(base) / "ScoreBug"


def atomic_write(path: Path, data: bytes) -> None:
    """Replace a file in one step, so a crash never leaves half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)  # already gone after a successful replace


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return float(value) if math.isfinite(value) else None
    except OverflowError:
        return None


def _leagues(value: Any) -> list[str] | None:
    if not isinstance(value, list):
        return None
    known = [k for k in dict.fromkeys(v for v in value if isinstance(v, str)) if k in LEAGUES]
    return known or None  # following nothing would leave an empty bar


def _favourites(value: Any) -> list[str] | None:
    if not isinstance(value, list):
        return None
    out: dict[str, None] = {}
    for item in value:
        if not isinstance(item, str):
            continue
        league, _, abbr = item.strip().upper().partition(":")
        if league in LEAGUES and re.fullmatch(r"[A-Z0-9&'\-]{1,6}", abbr):
            out[f"{league}:{abbr}"] = None
    return list(out)[:200]


def _followed(value: Any) -> list[str] | None:
    if not isinstance(value, list):
        return None
    keys = [v for v in value if isinstance(v, str) and v.partition(":")[0] in LEAGUES
            and re.fullmatch(r"[0-9A-Za-z]{1,20}", v.partition(":")[2])]
    return list(dict.fromkeys(keys))[-MAX_FOLLOWED:]     # old games fall off the front


def validate(raw: dict) -> Settings:
    """Settings from untrusted values; unknown keys are ignored."""
    out = Settings()
    if (leagues := _leagues(raw.get("leagues"))) is not None:
        out.leagues = leagues
    if (favourites := _favourites(raw.get("favourites"))) is not None:
        out.favourites = favourites
    if (followed := _followed(raw.get("followed"))) is not None:
        out.followed = followed
    for name, choices in (("motion", ("pages", "scroll")), ("edge", ("bottom", "top")),
                          ("bug_layout", ("row", "block"))):
        if raw.get(name) in choices:
            setattr(out, name, raw[name])
    if isinstance(raw.get("monitor"), str):
        out.monitor = raw["monitor"][:200]
    if (scale := _number(raw.get("scale"))) is not None:
        out.scale = min(1.6, max(0.8, scale))
    for name, low, high in (("page_seconds", 4, 30), ("scroll_speed", 1, 5)):
        if (number := _number(raw.get(name))) is not None:
            setattr(out, name, int(min(high, max(low, round(number)))))
    for name in ("show_odds", "score_alerts", "use_24h", "reserve_space",
                 "close_alerts", "auto_open", "splash", "horn"):
        if isinstance(raw.get(name), bool):
            setattr(out, name, raw[name])
    if raw.get("replay_speed") in (10, 30, 60):
        out.replay_speed = int(raw["replay_speed"])
    pos = raw.get("bug_pos")
    if isinstance(pos, (list, tuple)) and len(pos) == 2:
        numbers = [_number(p) for p in pos]
        if all(n is not None and abs(n) <= 100_000 for n in numbers):
            out.bug_pos = [round(n) for n in numbers]
    return out


def load(path: Path | None = None) -> Settings:
    path = Path(path) if path else data_dir() / FILE_NAME
    try:
        with open(path, "rb") as stream:
            data = stream.read(_MAX_BYTES + 1)
    except OSError:  # missing or locked: nothing to back up
        return Settings()
    try:
        if len(data) > _MAX_BYTES:
            raise ValueError("settings file too large")
        raw = json.loads(data.decode("utf-8-sig"))  # Notepad may add a BOM
        if not isinstance(raw, dict):
            raise ValueError("settings must be an object")
    except (ValueError, RecursionError):
        try:  # keep the user's file so hand edits are not lost
            os.replace(path, path.with_name(BAD_FILE_NAME))
        except OSError:
            pass
        return Settings()
    return validate(raw)


def save(settings: Settings, path: Path | None = None) -> None:
    path = Path(path) if path else data_dir() / FILE_NAME
    values = asdict(validate(asdict(settings)))
    del values["day"]  # every start is "today"
    atomic_write(path, json.dumps(values, indent=2).encode("utf-8"))
