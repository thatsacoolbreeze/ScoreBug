"""Which program module fetches, reads and paces each league."""
from __future__ import annotations

from datetime import date

from . import apisports, espn
from .leagues import League
from .model import Game


def fetch(league: League, day: date | None) -> dict:
    return (apisports if league.source == "apisports" else espn).fetch(league, day)


def parse(data: dict, league: League) -> list[Game]:
    if league.source == "apisports":
        return apisports.parse(data, league)
    return espn.parse_scoreboard(data, league)
