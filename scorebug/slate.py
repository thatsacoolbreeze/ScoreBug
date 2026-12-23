"""Which games go on the bar and in what order (design spec section 5). No Qt."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Iterable, Sequence

from .model import Game, State

COLLEGE = ("NCAAF", "NCAAM")
COLLEGE_CAP = 24
PIN_MOST = 3
PIN_BEFORE, PIN_AFTER = timedelta(hours=18), timedelta(hours=12)    # around the start
_FAR = datetime.max.replace(tzinfo=timezone.utc)


def is_favourite(game: Game, favourites: Iterable[str]) -> bool:
    """One of its teams is a favourite, or the game itself is in the list by key."""
    wanted = set(favourites)
    return game.key in wanted or f"{game.league}:{game.away.abbr}" in wanted or f"{game.league}:{game.home.abbr}" in wanted


def _order_key(game: Game, favourites: set[str]):
    fav = is_favourite(game, favourites)
    if game.state is State.LIVE:
        group = 0 if fav else 1
    elif fav:
        group = 2
    else:
        group = {State.PRE: 3, State.FINAL: 4, State.OFF: 5}[game.state]
    return group, game.start or _FAR, game.id


def order_games(games: Iterable[Game], favourites: Iterable[str]) -> list[Game]:
    """Live favourites, live, favourites, starting soon, finals."""
    favs = set(favourites)
    return sorted(games, key=lambda g: _order_key(g, favs))


def pin_games(games: Iterable[Game], favourites: Iterable[str], followed: Iterable[str],
              room: int, held: Sequence[str] = (), now: datetime | None = None) -> list[str]:
    """Keys of the games that stay on screen at the front of the bar, at most ``room``.

    Followed games come before favourite teams, and live before the rest. Those in
    ``held`` keep their places, so nothing swaps about while it is being read.
    """
    moment, favs, mine = now or datetime.now(timezone.utc), set(favourites), set(followed)

    def belongs(game: Game) -> bool:
        if not is_favourite(game, favs | mine):
            return False
        if game.state is State.LIVE:
            return True
        if game.state is State.PRE and game.key in mine:
            return True
        return game.start is not None and game.state is not State.OFF \
            and moment - PIN_AFTER <= game.start <= moment + PIN_BEFORE

    state = {State.LIVE: 0, State.PRE: 1, State.FINAL: 2}
    ranked = sorted((g for g in games if belongs(g)),
                    key=lambda g: (state[g.state], g.key not in mine, g.start or _FAR, g.id))
    keys = [g.key for g in ranked[:max(0, room)]]
    kept = [k for k in held if k in keys]
    return kept + [k for k in keys if k not in kept]


def _interest(game: Game, favourites: set[str], keep: set[str], now: datetime):
    """Smaller is more worth a place on a crowded college slate."""
    ranks = [r for r in (game.away.rank, game.home.rank) if r]
    live = game.state is State.LIVE
    margin = 99 if game.away_score is None or game.home_score is None \
        else abs(game.away_score - game.home_score)
    if is_favourite(game, favourites):
        tier = 0
    elif ranks:
        tier = 1 if live else 2
    elif live:
        tier = 3
    else:
        tier = 4
    if live or game.state is State.FINAL:
        # coarse steps, so one basket does not swap games in and out
        weight = margin // 5
    else:
        weight = abs((game.start - now).total_seconds()) // 3600 if game.start else 999
    return tier, min(ranks, default=99), weight, game.key not in keep, game.start or _FAR, game.id


def select_games(league: str, games: Sequence[Game], favourites: Iterable[str],
                 keep: Iterable[str] = (), now: datetime | None = None,
                 cap: int = COLLEGE_CAP) -> list[Game]:
    """The games to show for one league, in bar order.

    A college league with more than ``cap`` games is trimmed to the ones that
    matter: favourites, ranked teams, live games, close scores and near starts.
    ``keep`` (keys already on screen) breaks ties so the choice stays steady.
    """
    favs = set(favourites)
    chosen = list(games)
    if league in COLLEGE and len(chosen) > cap:
        moment = now or datetime.now(timezone.utc)
        held = set(keep)
        chosen = sorted(chosen, key=lambda g: _interest(g, favs, held, moment))[:cap]
    return order_games(chosen, favs)
