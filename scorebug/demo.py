"""Made-up live games for testing and screenshots. Never imports Qt.

Team names and colours are real so the display is tested against awkward ones;
records, scores, headlines and odds are invented. No team has a logo address, so
the fallback badge is what the demo shows.
"""
from __future__ import annotations

import random
import threading
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone

from .details import Details, Leader, ScoringPlay
from .leagues import LEAGUES
from .model import Game, LeagueStatus, ScoreEvent, Situation, Snapshot, State, Team
from .teams import TeamCard

# abbr: (nickname, full name, colour, alternate colour)
_TEAMS: dict[str, dict[str, tuple[str, str, str, str]]] = {
    "NFL": {
        "BUF": ("Bills", "Buffalo Bills", "#00338D", "#D50A0A"),
        "MIA": ("Dolphins", "Miami Dolphins", "#008E97", "#FC4C02"),
        "KC": ("Chiefs", "Kansas City Chiefs", "#E31837", "#FFB612"),
        "DEN": ("Broncos", "Denver Broncos", "#0A2343", "#FC4C02"),
        "PIT": ("Steelers", "Pittsburgh Steelers", "#000000", "#FFB612"),
        "BAL": ("Ravens", "Baltimore Ravens", "#29126F", "#9E7C0C"),
        "DAL": ("Cowboys", "Dallas Cowboys", "#002A5C", "#B0B7BC"),
        "PHI": ("Eagles", "Philadelphia Eagles", "#06424D", "#A5ACAF"),
        "GB": ("Packers", "Green Bay Packers", "#204E32", "#FFB612"),
        "CHI": ("Bears", "Chicago Bears", "#0B1C3A", "#E64100"),
        "SF": ("49ers", "San Francisco 49ers", "#AA0000", "#B3995D"),
        "SEA": ("Seahawks", "Seattle Seahawks", "#002A5C", "#69BE28"),
        "NO": ("Saints", "New Orleans Saints", "#D3BC8D", "#000000"),
        "ATL": ("Falcons", "Atlanta Falcons", "#A71930", "#000000"),
        "LV": ("Raiders", "Las Vegas Raiders", "#000000", "#A5ACAF"),
        "LAC": ("Chargers", "Los Angeles Chargers", "#0080C6", "#FFC20E"),
        "DET": ("Lions", "Detroit Lions", "#0076B6", "#BBBBBB"),
        "MIN": ("Vikings", "Minnesota Vikings", "#4F2683", "#FFC62F"),
        "CIN": ("Bengals", "Cincinnati Bengals", "#FB4F14", "#000000"),
        "CLE": ("Browns", "Cleveland Browns", "#472A08", "#FF3C00"),
    },
    "NHL": {
        "BOS": ("Bruins", "Boston Bruins", "#231F20", "#FDB71A"),
        "PIT": ("Penguins", "Pittsburgh Penguins", "#000000", "#FDB71A"),
        "TOR": ("Maple Leafs", "Toronto Maple Leafs", "#003E7E", "#FFFFFF"),
        "DET": ("Red Wings", "Detroit Red Wings", "#C8102E", "#FFFFFF"),
        "MTL": ("Canadiens", "Montreal Canadiens", "#A6192E", "#192168"),
        "CBJ": ("Blue Jackets", "Columbus Blue Jackets", "#002D62", "#E31937"),
        "STL": ("Blues", "St. Louis Blues", "#002D72", "#FFB81C"),
        "TB": ("Lightning", "Tampa Bay Lightning", "#003E7E", "#FFFFFF"),
        "WPG": ("Jets", "Winnipeg Jets", "#002D62", "#C8102E"),
        "NSH": ("Predators", "Nashville Predators", "#FDBB30", "#002D62"),
        "EDM": ("Oilers", "Edmonton Oilers", "#00205B", "#FF4C00"),
        "COL": ("Avalanche", "Colorado Avalanche", "#860038", "#005EA3"),
        "VGK": ("Golden Knights", "Vegas Golden Knights", "#344043", "#B4975A"),
        "SJ": ("Sharks", "San Jose Sharks", "#00788A", "#070707"),
    },
    "NBA": {
        "BOS": ("Celtics", "Boston Celtics", "#008348", "#FFFFFF"),
        "NY": ("Knicks", "New York Knicks", "#1D428A", "#F58426"),
        "LAL": ("Lakers", "Los Angeles Lakers", "#552583", "#FDB927"),
        "GS": ("Warriors", "Golden State Warriors", "#FDB927", "#1D428A"),
        "MIL": ("Bucks", "Milwaukee Bucks", "#00471B", "#EEE1C6"),
        "PHI": ("76ers", "Philadelphia 76ers", "#1D428A", "#E01234"),
        "DEN": ("Nuggets", "Denver Nuggets", "#0E2240", "#FEC524"),
        "OKC": ("Thunder", "Oklahoma City Thunder", "#007AC1", "#EF3B24"),
        "MIA": ("Heat", "Miami Heat", "#98002E", "#000000"),
        "ORL": ("Magic", "Orlando Magic", "#0150B5", "#9CA0A3"),
        "BKN": ("Nets", "Brooklyn Nets", "#000000", "#FFFFFF"),
        "SA": ("Spurs", "San Antonio Spurs", "#000000", "#C4CED4"),
    },
    "MLB": {
        "NYY": ("Yankees", "New York Yankees", "#132448", "#C4CED4"),
        "BOS": ("Red Sox", "Boston Red Sox", "#0D2B56", "#BD3039"),
        "LAD": ("Dodgers", "Los Angeles Dodgers", "#005A9C", "#FFFFFF"),
        "SF": ("Giants", "San Francisco Giants", "#000000", "#FD5A1E"),
        "CHC": ("Cubs", "Chicago Cubs", "#0E3386", "#CC3433"),
        "STL": ("Cardinals", "St. Louis Cardinals", "#BE0A14", "#001541"),
        "HOU": ("Astros", "Houston Astros", "#002D62", "#EB6E1F"),
        "SEA": ("Mariners", "Seattle Mariners", "#005C5C", "#0C2C56"),
        "PIT": ("Pirates", "Pittsburgh Pirates", "#000000", "#FDB827"),
        "SD": ("Padres", "San Diego Padres", "#2F241D", "#FFC425"),
        "ATL": ("Braves", "Atlanta Braves", "#0C2340", "#BA0C2F"),
        "NYM": ("Mets", "New York Mets", "#002D72", "#FF5910"),
    },
    "WJC": {
        "CAN": ("Canada", "Canada", "#D80621", "#FFFFFF"),
        "SUI": ("Switzerland", "Switzerland", "#DA291C", "#FFFFFF"),
        "SWE": ("Sweden", "Sweden", "#006AA7", "#FECC02"),
        "FIN": ("Finland", "Finland", "#003580", "#FFFFFF"),
    },
    "NCAAF": {
        "OSU": ("Buckeyes", "Ohio State Buckeyes", "#BA0C2F", "#A8ADB4"),
        "MICH": ("Wolverines", "Michigan Wolverines", "#00274C", "#FFCB05"),
        "UGA": ("Bulldogs", "Georgia Bulldogs", "#BA0C2F", "#000000"),
        "TEX": ("Longhorns", "Texas Longhorns", "#C15D26", "#FFFFFF"),
        "IOWA": ("Hawkeyes", "Iowa Hawkeyes", "#000000", "#FFCD00"),
        "TENN": ("Volunteers", "Tennessee Volunteers", "#FF8200", "#FFFFFF"),
        "ORE": ("Ducks", "Oregon Ducks", "#154733", "#FEE123"),
        "WASH": ("Huskies", "Washington Huskies", "#33006F", "#E8D3A2"),
    },
    "NCAAM": {
        "DUKE": ("Blue Devils", "Duke Blue Devils", "#00539B", "#FFFFFF"),
        "UNC": ("Tar Heels", "North Carolina Tar Heels", "#7BAFD4", "#13294B"),
        "KU": ("Jayhawks", "Kansas Jayhawks", "#0051BA", "#E8000D"),
        "UK": ("Wildcats", "Kentucky Wildcats", "#0033A0", "#FFFFFF"),
        "GONZ": ("Bulldogs", "Gonzaga Bulldogs", "#041E42", "#C8102E"),
        "UCLA": ("Bruins", "UCLA Bruins", "#2774AE", "#FFD100"),
        "PUR": ("Boilermakers", "Purdue Boilermakers", "#000000", "#CFB991"),
        "IU": ("Hoosiers", "Indiana Hoosiers", "#990000", "#FFFFFF"),
    },
}

L, P, F, O = State.LIVE, State.PRE, State.FINAL, State.OFF


def _team(league: str, abbr: str, record: str, rank: int | None = None) -> Team:
    name, full, color, alt = _TEAMS[league][abbr]
    return Team(id=abbr, abbr=abbr, name=name, full_name=full, color=color,
                alt_color=alt, record=record, rank=rank)


def _at(hour: int, minute: int = 0, days: int = 0) -> datetime:
    """A local start time today (or ``days`` from today)."""
    local = datetime.combine(date.today() + timedelta(days=days), time(hour, minute))
    return local.astimezone().astimezone(timezone.utc)


def _game(league: str, n: int, away: tuple, home: tuple, state: State, status: str,
          score: tuple[int, int] | None = None, **kw) -> Game:
    return Game(
        id=str(1000 + n), league=league, state=state, start=kw.pop("start", _at(19, 0)),
        away=_team(league, *away), home=_team(league, *home), status=status,
        away_score=None if score is None else score[0],
        home_score=None if score is None else score[1], **kw)


def _fb(down: str = "", ball: str = "", poss: str = "", red: bool = False,
        to: tuple[int, int] = (3, 3), last: str = "") -> Situation:
    return Situation(down_distance=down, ball_on=ball, possession=poss, red_zone=red,
                     away_timeouts=to[0], home_timeouts=to[1], last_play=last)


def _lines(away: str, home: str) -> dict:
    return {"away_line": tuple(away.split()), "home_line": tuple(home.split())}


def base_games() -> tuple[Game, ...]:
    """The fixed opening frame: every state of every sport."""
    g = _game
    return (
        g("NFL", 1, ("BUF", "11-3"), ("MIA", "8-6"), L, "Q3 4:12", (24, 17), period=3, clock="4:12",
          broadcast="CBS", **_lines("7 10 7", "3 7 7"),
          situation=_fb("3rd & 7", "MIA 32", "away", to=(2, 3),
                        last="Pass short right for 6 yards")),
        g("NFL", 2, ("KC", "9-5"), ("DEN", "10-4"), L, "Q4 1:52", (20, 23), period=4, clock="1:52",
          broadcast="NBC", **_lines("3 7 3 7", "10 3 7 3"),
          situation=_fb("1st & Goal", "DEN 6", "away", True, (1, 2),
                        "Pass deep middle for 24 yards")),
        g("NFL", 3, ("PIT", "8-6"), ("BAL", "9-5"), L, "HALF", (10, 13), period=2, clock="0:00",
          broadcast="FOX", **_lines("3 7", "10 3"), situation=_fb(to=(3, 3))),
        g("NFL", 4, ("DAL", "6-7-1"), ("PHI", "9-5"), L, "END Q1", (7, 0), period=1, clock="0:00",
          broadcast="FOX", **_lines("7", "0"), situation=_fb(poss="home")),
        g("NFL", 5, ("GB", "9-4-1"), ("CHI", "10-4"), L, "OT 6:40", (27, 27), period=5, clock="6:40",
          broadcast="ABC", note="NFC North", **_lines("7 10 3 7 0", "14 3 3 7 0"),
          situation=_fb("2nd & 10", "GB 45", "home", to=(2, 1))),
        g("NFL", 6, ("SF", "10-4"), ("SEA", "11-3"), F, "FINAL", (17, 31), period=4,
          broadcast="FOX", start=_at(16, 25, -3), headline="Seattle pulls away with two fourth-quarter scores",
          **_lines("7 3 0 7", "7 7 3 14")),
        g("NFL", 7, ("NO", "4-10"), ("ATL", "6-8"), F, "FINAL/OT", (26, 23), period=5,
          headline="Saints win it on a 48-yard field goal in overtime",
          **_lines("3 7 10 3 3", "7 3 6 7 0")),
        g("NFL", 8, ("LV", "2-12"), ("LAC", "10-4"), P, "", start=_at(16, 25),
          broadcast="CBS", odds="LAC -10.5  O/U 41.5"),
        g("NFL", 9, ("DET", "8-6"), ("MIN", "6-8"), P, "", start=_at(20, 15, 1),
          broadcast="PRIME", odds="DET -3  O/U 47.5"),
        g("NFL", 10, ("CIN", "4-10"), ("CLE", "3-11"), O, "PPD", start=_at(13, 0),
          headline="Game postponed because of weather"),

        g("NHL", 1, ("BOS", "20-13-3"), ("PIT", "16-12-7"), L, "P2 8:41", (2, 2), period=2,
          clock="8:41", broadcast="TNT", **_lines("1 1", "0 2"),
          situation=Situation(power_play="home", last_play="Penalty: Boston, hooking, 2 minutes")),
        g("NHL", 2, ("TOR", "17-14-5"), ("DET", "21-13-3"), L, "P3 0:58", (4, 3), period=3,
          clock="0:58", broadcast="ESPN", **_lines("1 2 1", "2 0 1")),
        g("NHL", 3, ("MTL", "19-12-4"), ("CBJ", "15-15-5"), L, "END P1", (1, 0), period=1,
          clock="0:00", **_lines("1", "0")),
        g("NHL", 4, ("STL", "13-17-7"), ("TB", "22-11-3"), F, "FINAL/SO", (3, 2), period=5,
          headline="St. Louis takes the shootout 2-1", **_lines("1 0 1 0 1", "0 2 0 0 0")),
        g("NHL", 5, ("WPG", "15-17-4"), ("NSH", "16-16-4"), F, "FINAL/OT", (3, 4), period=4,
          headline="Nashville scores 2:14 into overtime", **_lines("2 1 0 0", "0 1 2 1")),
        g("NHL", 6, ("EDM", "19-13-6"), ("COL", "26-4-7"), P, "", start=_at(21, 0),
          broadcast="ESPN2", odds="COL -1.5  O/U 6.5"),
        g("NHL", 7, ("VGK", "17-8-10"), ("SJ", "17-16-3"), P, "", start=_at(22, 30)),

        g("NBA", 1, ("BOS", "18-9"), ("NY", "20-8"), L, "Q4 2:05", (108, 112), period=4,
          clock="2:05", broadcast="ESPN", **_lines("31 24 28 25", "27 33 30 22"),
          situation=Situation(last_play="Pull-up jumper from 17 feet")),
        g("NBA", 2, ("LAL", "19-7"), ("GS", "15-14"), L, "HALF", (61, 58), period=2,
          clock="0.0", broadcast="ABC", **_lines("33 28", "29 29")),
        g("NBA", 3, ("MIL", "11-18"), ("PHI", "16-11"), F, "FINAL/2OT", (131, 138), period=6,
          headline="Philadelphia outlasts Milwaukee in double overtime",
          **_lines("28 30 25 27 11 10", "32 24 29 25 11 17")),
        g("NBA", 4, ("DEN", "21-7"), ("OKC", "26-3"), F, "FINAL", (104, 121), period=4,
          headline="Thunder lead wire to wire", **_lines("22 31 24 27", "35 29 30 27")),
        g("NBA", 5, ("MIA", "15-13"), ("ORL", "16-12"), P, "", start=_at(19, 30),
          broadcast="NBA TV", odds="ORL -4  O/U 228.5"),
        g("NBA", 6, ("BKN", "8-19"), ("SA", "22-7"), L, "Q1 9:14", (7, 11), period=1,
          clock="9:14", **_lines("7", "11")),

        g("WJC", 1, ("SUI", ""), ("CAN", ""), L, "P2", (1, 3), period=2, clock="9:30",
          **_lines("0 1", "2 1")),
        g("WJC", 2, ("SWE", ""), ("FIN", ""), P, "", start=_at(21, 30)),

        g("MLB", 1, ("NYY", "91-64"), ("BOS", "85-70"), L, "BOT 7", (4, 5), period=7,
          broadcast="ESPN", **_lines("0 2 0 0 1 0 1", "1 0 0 3 0 0 1"),
          situation=Situation(balls=3, strikes=2, outs=2, bases=(True, True, True),
                              last_play="Ball four, the bases are loaded")),
        g("MLB", 2, ("LAD", "94-61"), ("SF", "78-77"), L, "TOP 3", (2, 0), period=3,
          **_lines("0 2 0", "0 0"),
          situation=Situation(balls=1, strikes=1, outs=0, bases=(False, True, False))),
        g("MLB", 3, ("CHC", "88-67"), ("STL", "77-78"), F, "FINAL/11", (7, 6), period=11,
          headline="Cubs score in the 11th and hold on",
          **_lines("0 1 0 2 0 0 3 0 0 0 1", "2 0 0 0 1 0 0 3 0 0 0")),
        g("MLB", 4, ("HOU", "84-71"), ("SEA", "87-68"), L, "MID 5", (1, 1), period=5,
          **_lines("0 0 1 0 0", "1 0 0 0")),
        g("MLB", 5, ("PIT", "68-87"), ("SD", "86-69"), F, "FINAL", (0, 12), period=9,
          headline="San Diego hits five home runs",
          **_lines("0 0 0 0 0 0 0 0 0", "3 0 4 0 2 0 3 0 X")),
        g("MLB", 6, ("ATL", "73-82"), ("NYM", "83-72"), P, "", start=_at(19, 10),
          broadcast="TBS"),

        g("NCAAF", 1, ("OSU", "12-1", 2), ("MICH", "9-3", 15), L, "Q2 0:47", (14, 10), period=2,
          clock="0:47", broadcast="FOX", note="Playoff First Round", **_lines("7 7", "3 7"),
          situation=_fb("4th & 1", "OSU 2", "home", True, (1, 3))),
        g("NCAAF", 2, ("UGA", "12-1", 3), ("TEX", "10-3", 11), F, "FINAL", (28, 35), period=4,
          headline="Texas holds off a late Georgia rally", **_lines("0 14 7 7", "14 7 7 7")),
        g("NCAAF", 3, ("IOWA", "8-4"), ("TENN", "9-3", 23), P, "", start=_at(13, 0),
          broadcast="ESPN", note="Citrus Bowl", odds="TENN -6.5  O/U 49.5"),
        g("NCAAF", 4, ("ORE", "12-1", 5), ("WASH", "9-4"), L, "Q3 11:30", (45, 42), period=3,
          clock="11:30", broadcast="ABC", **_lines("14 24 7", "21 14 7"),
          situation=_fb("2nd & 15", "WASH 48", "away", to=(3, 0))),

        g("NCAAM", 1, ("DUKE", "11-1", 4), ("UNC", "10-2", 12), L, "H2 8:41", (58, 55), period=2,
          clock="8:41", broadcast="ESPN", **_lines("34 24", "30 25")),
        g("NCAAM", 2, ("KU", "9-3", 18), ("UK", "8-4"), L, "OT 3:02", (78, 78), period=3,
          clock="3:02", broadcast="ESPN2", **_lines("35 38 5", "41 32 5")),
        g("NCAAM", 3, ("GONZ", "13-1", 7), ("UCLA", "9-3", 25), F, "FINAL", (82, 74), period=2,
          headline="Gonzaga closes on a 14-2 run", **_lines("40 42", "38 36")),
        g("NCAAM", 4, ("PUR", "11-2", 1), ("IU", "9-3"), P, "", start=_at(21, 0),
          broadcast="BTN"),
    )


# ------------------------------------------------------------------ movement
_PERIOD_SECONDS = {"football": 900, "hockey": 1200, "basketball": 720, "baseball": 0}


def _period_name(league: str, period: int) -> str:
    lg = LEAGUES[league]
    if period > lg.periods:
        return "OT"
    if lg.sport == "hockey":
        return f"P{period}"
    if league == "NCAAM":
        return f"H{period}"
    return f"Q{period}"


def _scored(game: Game, side: str, points: int) -> Game:
    line = list(game.away_line if side == "away" else game.home_line) or ["0"]
    line[-1] = str(int(line[-1] or 0) + points) if line[-1].isdigit() else str(points)
    if side == "away":
        return replace(game, away_score=(game.away_score or 0) + points, away_line=tuple(line))
    return replace(game, home_score=(game.home_score or 0) + points, home_line=tuple(line))


def _advance_timed(game: Game, rng: random.Random) -> tuple[Game, ScoreEvent | None]:
    lg = LEAGUES[game.league]
    if ":" not in game.clock or game.clock == "0:00":     # a break: play resumes now and then
        if rng.random() > 0.05:
            return game, None
        period = game.period + 1
        full = _PERIOD_SECONDS[lg.sport] if game.league != "NCAAM" else 1200
        clock = f"{full // 60}:00"
        zero = lambda line: line + ("0",)
        return replace(game, period=period, clock=clock, away_line=zero(game.away_line),
                       home_line=zero(game.home_line),
                       status=f"{_period_name(game.league, period)} {clock}"), None
    minutes, seconds = game.clock.split(":")
    left = max(0, int(minutes) * 60 + int(seconds) - rng.randint(1, 7))
    clock = f"{left // 60}:{left % 60:02d}"
    name = _period_name(game.league, game.period)
    game = replace(game, clock=clock, status=f"{name} {clock}" if left else f"END {name}")
    if not left and game.period >= lg.periods and game.away_score != game.home_score:
        over = "/OT" if game.period > lg.periods else ""
        return replace(game, state=State.FINAL, status=f"FINAL{over}",
                       situation=Situation()), None

    side = rng.choice(("away", "home"))
    event = None
    if lg.sport == "basketball":
        if rng.random() < 0.3:
            game = _scored(game, side, rng.choice((2, 2, 3, 1)))
    elif lg.sport == "hockey":
        if rng.random() < 0.02:
            game = _scored(game, side, 1)
            event = ScoreEvent(game, side, 1, "GOAL")
        elif rng.random() < 0.03:
            game = replace(game, situation=replace(
                game.situation, power_play="" if game.situation.power_play else side))
    else:
        sit = game.situation
        if rng.random() < 0.025:
            points, label = rng.choice(((7, "TOUCHDOWN"), (3, "FIELD GOAL")))
            side = sit.possession or side
            game = _scored(game, side, points)
            event = ScoreEvent(game, side, points, label)
            game = replace(game, situation=replace(sit, down_distance="", ball_on="",
                                                   red_zone=False))
        elif rng.random() < 0.15:
            down = rng.choice(("1st & 10", "2nd & 6", "3rd & 7", "3rd & 2", "4th & 1"))
            yard = rng.randint(4, 48)
            poss = sit.possession or side
            other = game.home if poss == "away" else game.away
            game = replace(game, situation=replace(
                sit, down_distance=down, possession=poss,
                ball_on=f"{other.abbr} {yard}", red_zone=yard <= 20))
    if event:
        event = replace(event, game=game)
    return game, event


def _advance_baseball(game: Game, rng: random.Random) -> tuple[Game, ScoreEvent | None]:
    sit = game.situation
    half, _, number = game.status.partition(" ")
    if half in ("MID", "END"):
        if rng.random() > 0.15:
            return game, None
        top = half == "END"
        inning = int(number) + (1 if top else 0)
        away = game.away_line + ("0",) if top else game.away_line
        home = game.home_line if top else game.home_line + ("0",)
        return replace(game, status=f"{'TOP' if top else 'BOT'} {inning}", period=inning,
                       away_line=away, home_line=home,
                       situation=Situation(balls=0, strikes=0, outs=0)), None
    if rng.random() > 0.4:
        return game, None
    side = "away" if half == "TOP" else "home"
    balls, strikes, outs = sit.balls or 0, sit.strikes or 0, sit.outs or 0
    bases, event, roll = sit.bases, None, rng.random()
    if roll < 0.35 and balls < 3:
        balls += 1
    elif roll < 0.65 and strikes < 2:
        strikes += 1
    elif roll < 0.8:
        outs, balls, strikes = outs + 1, 0, 0
    elif roll < 0.84:
        runs = 1 + sum(bases)
        game = _scored(game, side, runs)
        event = ScoreEvent(game, side, runs, "HOME RUN")
        bases, balls, strikes = (False, False, False), 0, 0
    else:
        runner = bases[2]
        bases, balls, strikes = (True, bases[0], bases[1]), 0, 0
        if runner:
            game = _scored(game, side, 1)
            event = ScoreEvent(game, side, 1, "")
    if outs >= 3:
        label = "MID" if half == "TOP" else "END"
        inning = int(number)
        if inning >= 9 and game.away_score != game.home_score and label == "END":
            return replace(game, state=State.FINAL, status="FINAL", situation=Situation()), event
        game = replace(game, status=f"{label} {inning}", situation=Situation())
    else:
        game = replace(game, situation=replace(sit, balls=balls, strikes=strikes,
                                               outs=outs, bases=bases))
    if event:
        event = replace(event, game=game)
    return game, event


class DemoFeed:
    """Same start/stop/refresh_now/configure surface as ScoreService."""

    def __init__(self, on_snapshot, *, speed: float = 1.0, seed: int = 7):
        self._on_snapshot = on_snapshot
        self._speed = max(speed, 0.01)
        self._seed = seed
        self._rng = random.Random(seed)
        self._games = list(base_games())
        self._leagues = list(LEAGUES)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    def _frame(self, games, events=()) -> Snapshot:
        now = datetime.now(timezone.utc)
        shown = tuple(g for key in self._leagues for g in games if g.league == key)
        return Snapshot(shown, tuple(LeagueStatus(k, updated=now) for k in self._leagues),
                        tuple(e for e in events if e.game.league in self._leagues))

    def snapshot(self) -> Snapshot:
        """The fixed, repeatable opening frame."""
        return self._frame(base_games())

    def advance(self) -> Snapshot:
        """Play one step and return the new frame."""
        with self._lock:
            events = []
            for i, game in enumerate(self._games):
                if game.state is not State.LIVE:
                    continue
                step = _advance_baseball if game.league == "MLB" else _advance_timed
                self._games[i], event = step(game, self._rng)
                if event:
                    events.append(event)
            return self._frame(self._games, events)

    def start(self) -> None:
        if self._thread:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="demo-feed", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        with self._lock:
            first = self._frame(self._games)
        self._on_snapshot(first)
        while not self._stop.is_set():
            woken = self._wake.wait(2.0 / self._speed)
            if self._stop.is_set():
                break
            if woken:
                self._wake.clear()
                with self._lock:
                    frame = self._frame(self._games)
            else:
                frame = self.advance()
            self._on_snapshot(frame)

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def refresh_now(self) -> None:
        self._wake.set()

    catch_up = refresh_now

    def configure(self, *, leagues=None, day=None) -> None:
        if leagues is not None:
            self._leagues = [k for k in leagues if k in LEAGUES]
        self._wake.set()


# -- made-up answers for the My teams card and the drawer -------------------------

def demo_card(key: str, team_id: str = "") -> TeamCard:
    league, _, abbr = key.partition(":")
    if abbr not in _TEAMS.get(league, {}):
        raise ValueError(f"{key} is not in the demo")
    rival = next(a for a in _TEAMS[league] if a != abbr)
    final = "FINAL/OT" if league == "NHL" else "FINAL"
    channel = {"NFL": "CBS", "NHL": "TNT", "MLB": "FOX"}.get(league, "ESPN")
    return TeamCard(key, _team(league, abbr, "20-10"), "20-10",
                    last=_game(league, 901, (rival, ""), (abbr, ""), F, final, (2, 3),
                               start=_at(19, 0, -2)),
                    next=_game(league, 902, (abbr, ""), (rival, ""), P, "", start=_at(19, 30, 3),
                               broadcast=channel))


def demo_details(game: Game) -> Details:
    sport = LEAGUES[game.league].sport
    lines = {
        "football": (("PASS", "A. Sample", "14/21, 186 YDS, TD"), ("RUSH", "B. Sample", "12 CAR, 64 YDS"),
                     ("REC", "C. Sample", "5 REC, 71 YDS, TD")),
        "hockey": (("PTS", "A. Sample", "1 G, 1 A"), ("SV", "D. Sample", "24 of 26")),
        "baseball": (("BAT", "A. Sample", "2-3, HR, 2 RBI"), ("PITCH", "D. Sample", "5.0 IP, 6 K, 2 ER")),
        "basketball": (("PTS", "A. Sample", "27"), ("REB", "B. Sample", "11"), ("AST", "C. Sample", "8")),
    }[sport]
    people = tuple(Leader(*line) for line in lines)
    plays = {
        "football": (("home", "Q2 1:12", "C. Sample 14 yd pass from A. Sample", "7-14"),
                     ("away", "Q2 9:40", "B. Sample 3 yd run", "7-7"),
                     ("home", "Q1 6:03", "E. Sample 1 yd run", "0-7")),
        "hockey": (("away", "P2 11:27", "A. Sample (B. Sample, C. Sample)", "1-1"),
                   ("home", "P1 4:12", "E. Sample (F. Sample)", "0-1")),
        "baseball": (("home", "BOT 4", "A. Sample homered to left (401 feet).", "1-2"),
                     ("away", "TOP 2", "B. Sample singled to center, C. Sample scored.", "1-0")),
    }.get(sport, ())
    return Details(people, people, tuple(ScoringPlay(*play) for play in plays))
