"""Build the DuckDB database by running the numbered SQL files in ``sql/`` in order."""

from __future__ import annotations

import logging
from pathlib import Path

import duckdb

from clutch import config

log = logging.getLogger(__name__)

REPORT_VIEWS = {
    "unclassified_matches.csv": "report_unclassified_matches",
    "rain_affected_innings.csv": "report_rain_affected_innings",
    "knockout_sample_sizes.csv": "report_knockout_sample_sizes",
}


def run_sql_files(
    con: duckdb.DuckDBPyConnection,
    raw_glob: str,
    seeds_dir: Path = config.SEEDS_DIR,
    sql_dir: Path = config.SQL_DIR,
) -> None:
    con.execute("set variable raw_glob = ?", [raw_glob])
    con.execute("set variable seeds_dir = ?", [str(seeds_dir)])
    for path in sorted(sql_dir.glob("[0-9][0-9]_*.sql")):
        log.info("Running %s", path.name)
        con.execute(path.read_text())


def build_database(
    raw_dir: Path = config.RAW_DIR,
    db_path: Path = config.DB_PATH,
    seeds_dir: Path = config.SEEDS_DIR,
) -> duckdb.DuckDBPyConnection:
    """(Re)build the database from scratch and return an open connection to it."""
    if not any(raw_dir.glob("*/[0-9]*.json")):
        raise FileNotFoundError(f"No match files under {raw_dir}. Run `make data` first.")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.unlink(missing_ok=True)
    con = duckdb.connect(str(db_path))
    run_sql_files(con, str(raw_dir / "*" / "[0-9]*.json"), seeds_dir)
    return con


def write_reports(con: duckdb.DuckDBPyConnection, reports_dir: Path = config.REPORTS_DIR) -> None:
    reports_dir.mkdir(parents=True, exist_ok=True)
    for filename, view in REPORT_VIEWS.items():
        path = reports_dir / filename
        con.execute(f"copy (select * from {view}) to '{path}' (header, delimiter ',')")
        log.info("Wrote %s", path.relative_to(config.PIPELINE_DIR))

    unclassified = con.execute("select count(*) from report_unclassified_matches").fetchone()[0]
    if unclassified:
        log.warning(
            "%d match(es) could not be stage-classified; see unclassified_matches.csv", unclassified
        )


def summarize(con: duckdb.DuckDBPyConnection) -> str:
    rows = con.execute("""
        select
            competition,
            count(*)                                                  as matches,
            count(*) filter (where is_excluded)                       as excluded,
            count(*) filter (where stage = 'playoff')                 as playoffs,
            count(*) filter (where is_elimination)                    as elimination,
            count(*) filter (where dl_affected and not is_excluded)   as dl_affected,
            min(match_date)                                           as first_match,
            max(match_date)                                           as last_match
        from matches group by all order by 1
    """).fetchall()
    scope = con.execute("""
        select count(*) filter (where in_wp_scope), count(*) from balls
    """).fetchone()
    lines = ["competition  matches  excluded  playoffs  elimination  dl_affected  range"]
    for comp, n, exc, po, el, dl, first, last in rows:
        lines.append(f"{comp:<12} {n:>7}  {exc:>8}  {po:>8}  {el:>11}  {dl:>11}  {first} → {last}")
    lines.append(f"balls in win-probability scope: {scope[0]:,} of {scope[1]:,}")
    return "\n".join(lines)
