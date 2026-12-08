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
    "edition_stages.csv": "report_edition_stages",
    "venue_mapping.csv": "report_venue_mapping",
    "venue_ratings.csv": "report_venue_ratings",
}

SUMMARY_SECTIONS = {
    "Matches by competition and stage": (
        "report_match_counts",
        "`elimination` is a subset of `playoff` (every playoff except Qualifier 1).",
    ),
    "Rain-affected and shortened matches": (
        "report_rain_outcomes",
        "`fully_kept`: every regulation ball is in win-probability scope. `partly_kept`: "
        "some balls dropped (unknown revision point, or bowled before the revision). "
        "`dropped`: no balls usable.",
    ),
    "Players by number of knockout innings": (
        "report_sample_thresholds",
        "An innings counts if the player faced (`bat`) or bowled (`bowl`) at least one ball.",
    ),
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


def run_metrics_sql(
    con: duckdb.DuckDBPyConnection,
    high_leverage: float,
    sql_dir: Path = config.SQL_DIR / "metrics",
) -> None:
    """WPA and player tables. Needs ball_wp and ball_leverage (written after `make model`)."""
    con.execute("set variable high_leverage = ?", [high_leverage])
    for path in sorted(sql_dir.glob("[0-9][0-9]_*.sql")):
        log.info("Running metrics/%s", path.name)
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

    (reports_dir / "data_summary.md").write_text(summary_markdown(con))
    log.info("Wrote reports/data_summary.md")

    log_editions(con)
    log_venues(con)
    log_pitches(con)
    unclassified = con.execute("select count(*) from report_unclassified_matches").fetchone()[0]
    if unclassified:
        log.warning(
            "%d match(es) could not be stage-classified; see unclassified_matches.csv", unclassified
        )


def log_editions(con: duckdb.DuckDBPyConnection) -> None:
    """Log how each edition of the tournaments (everything but the IPL) was staged."""
    rows = con.execute("""
        select competition, season,
               string_agg(matches || ' ' || coalesce(stage_label, stage)
                          || case when is_elimination then ' (elimination)' else '' end
                          || ' [' || coalesce(stage_method, 'none') || ']'
                          || case when excluded > 0 then ', ' || excluded || ' excluded'
                                  else '' end,
                          '; ' order by first_match)
        from report_edition_stages
        where competition <> 'IPL'
        group by all order by 1, 2
    """).fetchall()
    for comp, season, text in rows:
        log.info("%s %s: %s", comp, season, text)


def log_venues(con: duckdb.DuckDBPyConnection) -> None:
    """Log the venue clean-up: every ground that Cricsheet names more than one way."""
    raw, venues = con.execute(
        "select count(*), count(distinct venue_id) from report_venue_mapping"
    ).fetchone()
    log.info(
        "Venues: %d raw venue/city names -> %d venues (reports/venue_mapping.csv)", raw, venues
    )
    rows = con.execute("""
        select venue, string_agg(raw_venue || coalesce(' [' || raw_city || ']', '')
                                 || ' (' || rule || ', ' || matches || ')', '; ')
        from report_venue_mapping
        group by venue having count(*) > 1 order by venue
    """).fetchall()
    for venue, names in rows:
        log.info("  %s <- %s", venue, names)


def log_pitches(con: duckdb.DuckDBPyConnection) -> None:
    """Log the pitch-label cutoffs and how many matches got each label."""
    low, high = con.execute("select * from pitch_cutoffs").fetchone()
    counts = dict(
        con.execute(
            "select pitch, count(*) from match_pitch where not is_excluded group by 1"
        ).fetchall()
    )
    log.info(
        "Pitch labels (venue run rate vs era): bowler-friendly below %+.1f%% (%d matches), "
        "flat above %+.1f%% (%d), balanced between (%d); reports/venue_ratings.csv",
        100 * (low - 1),
        counts.get("bowler_friendly", 0),
        100 * (high - 1),
        counts.get("flat", 0),
        counts.get("balanced", 0),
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


def _markdown_table(con: duckdb.DuckDBPyConnection, view: str) -> str:
    cur = con.execute(f"select * from {view}")
    header = [d[0] for d in cur.description]
    rows = cur.fetchall()
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join("" if v is None else str(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def summary_markdown(con: duckdb.DuckDBPyConnection) -> str:
    """A human-readable coverage summary, regenerated on every build."""
    parts = ["# Data summary", "", "_Generated by `make data`. Do not edit by hand._", ""]
    for title, (view, note) in SUMMARY_SECTIONS.items():
        parts += [f"## {title}", "", note, "", _markdown_table(con, view), ""]
    return "\n".join(parts)
