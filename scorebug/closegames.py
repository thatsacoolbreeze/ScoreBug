"""Notice when a game is close near the end (design spec section 5). No Qt."""
from __future__ import annotations

from .leagues import LEAGUES
from .model import Game, ScoreEvent, Snapshot, State

CLOSE, OVERTIME = "CLOSE GAME", "OVERTIME"
# sport -> (largest margin, seconds left in the last period)
LATE = {"football": (8, 5 * 60), "basketball": (5, 3 * 60), "hockey": (1, 5 * 60)}


def clock_seconds(clock: str) -> float | None:
    """"4:12" or, late in a basketball game, "42.1"."""
    minutes, colon, seconds = clock.strip().rpartition(":")
    try:
        return (int(minutes) if colon else 0) * 60 + float(seconds)
    except ValueError:
        return None


def drama(game: Game) -> str:
    """CLOSE, OVERTIME or "" when there is nothing to call the user over for."""
    league = LEAGUES.get(game.league)
    if league is None or game.state is not State.LIVE \
            or game.away_score is None or game.home_score is None:
        return ""
    margin = abs(game.away_score - game.home_score)
    if league.sport == "baseball":          # no clock: from the ninth, one run apart
        return CLOSE if game.period >= league.periods and margin <= 1 else ""
    if game.period > league.periods:
        return OVERTIME
    if game.period < league.periods:
        return ""
    most, seconds = LATE[league.sport]
    left = clock_seconds(game.clock)
    # no time left with a lead means it is over and only the word FINAL is missing
    if left is None or left > seconds or margin > most or (left == 0 and margin):
        return ""
    return CLOSE


class CloseWatch:
    """Says it once for each game, and once more if that game goes to overtime."""

    def __init__(self) -> None:
        self._said: set[tuple[str, str]] = set()

    def check(self, snapshot: Snapshot) -> tuple[ScoreEvent, ...]:
        doubtful = {s.league for s in snapshot.leagues if s.failing or s.from_cache}
        scored = {e.game.key for e in snapshot.events}      # that alert goes first
        out = []
        for game in snapshot.games:
            label = "" if game.league in doubtful or game.key in scored else drama(game)
            if label and (game.key, label) not in self._said:
                self._said.add((game.key, label))
                out.append(ScoreEvent(game, "", 0, label))
        return tuple(out)
