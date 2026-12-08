from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb
import pytest

from clutch import build, config
from tests.cricsheet_factory import write_matches

Builder = Callable[..., duckdb.DuckDBPyConnection]


@pytest.fixture
def build_db(tmp_path: Path) -> Builder:
    """Write synthetic matches to a temp dir, run the SQL pipeline, return a connection.

    ``dl_revisions`` replaces the seed file's rows, so tests never depend on real seeds.
    """
    connections: list[duckdb.DuckDBPyConnection] = []

    def _build(
        matches: dict[str, dict[str, Any]], dl_revisions: list[tuple[str, int, int]] | None = None
    ) -> duckdb.DuckDBPyConnection:
        raw = tmp_path / "raw"
        write_matches(raw, matches)
        seeds = tmp_path / "seeds"
        seeds.mkdir(exist_ok=True)
        for seed in (
            "stage_map.csv",
            "competitions.csv",
            "competition_info.csv",
            "pools.csv",
            "match_stage_overrides.csv",
            "venue_aliases.csv",
            "venue_names.csv",
        ):
            shutil.copy(config.SEEDS_DIR / seed, seeds / seed)
        rows = ["match_id,innings_no,revised_at_legal_ball,note"]
        rows += [f"{m},{i},{b},test" for m, i, b in dl_revisions or []]
        (seeds / "dl_revisions.csv").write_text("\n".join(rows) + "\n")
        con = build.build_database(raw_dir=raw, db_path=tmp_path / "test.duckdb", seeds_dir=seeds)
        connections.append(con)
        return con

    yield _build
    for con in connections:
        con.close()


def one(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> Any:
    """Fetch a single row from a query."""
    return con.execute(sql, params or []).fetchone()
