"""Which games go on the bar and in what order (design spec section 5). No Qt."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable, Sequence

from .model import Game, State

COLLEGE = ("NCAAF", "NCAAM")
COLLEGE_CAP = 24
_FAR = datetime.max.replace(tzinfo=timezone.utc)


def is_favourite(game: Game, favourites: Iterable[str]) -> bool:
    wanted = set(favourites)
    return f"{game.league}:{game.away.abbr}" in wanted or f"{game.league}:{game.home.abbr}" in wanted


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
