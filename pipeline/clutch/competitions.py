"""Competitions and pools, read from seeds/competition_info.csv and seeds/pools.csv.

A *competition* is one tournament (the IPL, the men's T20 World Cup, the men's T20 Asia
Cup). A *pool* is a set of competitions whose players are indexed against each other:
the IPL on its own, and International (every international tournament). Adding a
competition means adding rows to the seeds, not changing code.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from clutch import config

# The win-probability model learns from this competition only; every other competition
# is scored by it as an out-of-sample test.
TRAINING_COMPETITION = "IPL"


@dataclass(frozen=True)
class Competition:
    code: str  # value of the `competition` column in the database, e.g. "T20WC"
    key: str  # URL / JSON key, e.g. "t20wc"
    label: str
    short_label: str
    pool: str
    organiser: str
    sort_order: int
    league_games: str  # what its non-knockout games are called


@dataclass(frozen=True)
class Pool:
    key: str
    label: str
    short_label: str
    sort_order: int
    min_innings: int  # knockout innings to count in the index's spread and percentiles
    talent_pool: str  # "all" or "knockout": whose records measure the spread of talent


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


@cache
def competitions(seeds_dir: Path = config.SEEDS_DIR) -> dict[str, Competition]:
    """By database code, in display order."""
    rows = sorted(_rows(seeds_dir / "competition_info.csv"), key=lambda r: int(r["sort_order"]))
    return {
        r["competition"]: Competition(
            code=r["competition"],
            key=r["key"],
            label=r["label"],
            short_label=r["short_label"],
            pool=r["pool"],
            organiser=r["organiser"],
            sort_order=int(r["sort_order"]),
            league_games=r["league_games"],
        )
        for r in rows
    }


@cache
def pools(seeds_dir: Path = config.SEEDS_DIR) -> dict[str, Pool]:
    """By key, in display order."""
    rows = sorted(_rows(seeds_dir / "pools.csv"), key=lambda r: int(r["sort_order"]))
    return {
        r["pool"]: Pool(
            key=r["pool"],
            label=r["label"],
            short_label=r["short_label"],
            sort_order=int(r["sort_order"]),
            min_innings=int(r["min_innings"]),
            talent_pool=r["talent_pool"],
        )
        for r in rows
    }


def key_of(code: str) -> str:
    return competitions()[code].key
