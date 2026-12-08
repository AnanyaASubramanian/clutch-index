"""Write the JSON the website reads, into site/data/.

    meta.json              definitions, parameters, data coverage, robustness check
    players.json           every player with a knockout innings: index, quadrant, splits,
                           per pool (ipl: IPL; intl: T20 World Cup + Asia Cup T20)
    cells.json             additive per-season totals the site recomputes the index from
                           when the competitions or seasons are filtered
    players/<id>.json      one Clutch Card: the above plus seasons, knockout log, moments
    moments.json           the biggest knockout swings, with full win-probability curves
    myths.json             results for claims tested against the match data

All win probabilities in exports are rounded to 3-4 decimals. The default view's numbers
come from here; the site recomputes the index from cells.json only for other filters, with
the same formulas (tests/test_engine_parity.py checks the two agree).
"""

from __future__ import annotations

import json
import logging
import math
import re
import shutil
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from clutch import config
from clutch.competitions import TRAINING_COMPETITION, competitions, key_of, pools
from clutch.metrics.clutch_index import (
    DEFAULT_MIN_INNINGS,
    HIGH_LEVERAGE,
    INDEX_CENTER,
    INDEX_SCALE,
    KNOCKOUT_SPLITS,
    QUADRANT_LABELS,
    IndexResult,
)
from clutch.metrics.myths import build_myths

log = logging.getLogger(__name__)

SPLIT_LABELS = {
    "playoff": "All playoffs",
    "elimination": "Knockouts only (loser goes out)",
    "league": "League matches",
}
MIN_HIGH_LEVERAGE_BALLS = 30  # below this, high-leverage rates aren't shown
N_MOMENT_BALLS = 25
N_MOMENT_OVERS = 15
N_PLAYER_MOMENTS = 5


def clean(x, digits: int = 4):
    """JSON-safe scalars: rounded floats, None for missing, plain ints/bools."""
    if x is None:
        return None
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return None if math.isnan(x) else round(float(x), digits)
    if isinstance(x, pd.Timestamp):
        return x.date().isoformat()
    return x if isinstance(x, str) else str(x)


def whole(x) -> int | None:
    """Rounded to a whole number, None for missing."""
    return None if x is None or pd.isna(x) else int(round(float(x)))


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def assign_slugs(players: pd.DataFrame) -> dict[str, str]:
    """URL slug per player id; namesakes get a short id suffix."""
    base = players.player_name.map(slugify)
    dup = base.duplicated(keep=False)
    slugs = np.where(dup, base + "-" + players.player_id.str[:6], base)
    return dict(zip(players.player_id, slugs, strict=True))


# --- Ball descriptions -------------------------------------------------------------


def over_label(legal_balls_before: int) -> str:
    """Cricket notation for the ball being bowled: 17.3 is the 3rd ball of the 18th over."""
    return f"{legal_balls_before // 6}.{legal_balls_before % 6 + 1}"


def outcome_text(b) -> str:
    if b.dismissal_kind is not None and not pd.isna(b.dismissal_kind):
        who = "" if b.player_out_id == b.batter_id else f" ({b.player_out_name})"
        runs = (
            f", {int(b.runs_total)} run{'s' if b.runs_total != 1 else ''}" if b.runs_total else ""
        )
        return f"OUT, {b.dismissal_kind}{who}{runs}"
    if b.wides:
        return f"wide (+{int(b.runs_total)})"
    parts = []
    if b.runs_batter == 6:
        parts.append("SIX")
    elif b.runs_batter == 4:
        parts.append("FOUR")
    elif b.runs_batter:
        parts.append(f"{int(b.runs_batter)} run{'s' if b.runs_batter != 1 else ''}")
    if b.noballs:
        parts.append("no-ball")
    if b.byes:
        parts.append(f"{int(b.byes)} bye{'s' if b.byes != 1 else ''}")
    if b.legbyes:
        parts.append(f"{int(b.legbyes)} leg-bye{'s' if b.legbyes != 1 else ''}")
    return " + ".join(parts) if parts else "dot ball"


def state_text(b) -> str:
    if b.innings_no == 2:
        need = int(b.target_runs - b.score_before)
        left = int(b.scheduled_balls - b.legal_balls_before)
        return f"{need} needed off {left} ball{'s' if left != 1 else ''}"
    overs = f"{b.legal_balls_before // 6}.{b.legal_balls_before % 6}"
    return f"{int(b.score_before)}/{int(b.wickets_before)} after {overs} overs"


# --- Queries ----------------------------------------------------------------------


def _match_table(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    return con.execute("""
        select m.match_id, m.match_date, m.season, m.competition, m.stage, m.stage_label,
               m.is_elimination, m.team_batting_first, m.team_batting_second, m.winner,
               m.result_type, m.outcome_method, m.win_by_runs, m.win_by_wickets,
               m.decided_by_super_over, m.venue, m.city, l.match_label
        from matches m join match_labels l using (match_id)
        where not m.is_excluded
    """).df()


def _balls(con: duckdb.DuckDBPyConnection, where: str) -> pd.DataFrame:
    return con.execute(f"""
        select w.*, pb.player_name as batter_name, pw.player_name as bowler_name,
               po.player_name as player_out_name
        from ball_wpa w
        left join players pb on pb.player_id = w.batter_id
        left join players pw on pw.player_id = w.bowler_id
        left join players po on po.player_id = w.player_out_id
        where {where}
    """).df()


def result_text(m) -> str:
    if m.result_type == "tie":
        extra = f", {m.winner} won the super over" if m.decided_by_super_over and m.winner else ""
        return f"Match tied{extra}"
    if m.win_by_runs is not None and not pd.isna(m.win_by_runs):
        n, unit = int(m.win_by_runs), "run"
    else:
        n, unit = int(m.win_by_wickets), "wicket"
    margin = f"{n} {unit}{'s' if n != 1 else ''}"
    method = f" ({m.outcome_method})" if isinstance(m.outcome_method, str) else ""
    return f"{m.winner} won by {margin}{method}"


def wp_series(con: duckdb.DuckDBPyConnection, match_ids: list[str]) -> dict[str, list]:
    """Per match: [innings, legal balls bowled, win probability of the side batting first]
    at the start of each innings and after every ball."""
    rows = con.execute(
        """
        select match_id, innings_no, ball_seq, legal_balls_before, is_legal, wp_before, wp_after
        from ball_wpa where match_id in (select unnest(?::varchar[]))
        order by match_id, innings_no, ball_seq
        """,
        [match_ids],
    ).df()
    out = {}
    for mid, g in rows.groupby("match_id"):
        flip = np.where(g.innings_no == 1, 1.0, -1.0)
        first = np.where(flip > 0, g.wp_after, 1 - g.wp_after)
        start = np.where(flip > 0, g.wp_before, 1 - g.wp_before)
        series = []
        for inn in (1, 2):
            sel = (g.innings_no == inn).to_numpy()
            if not sel.any():
                continue
            i0 = np.flatnonzero(sel)[0]
            series.append([inn, int(g.legal_balls_before.iloc[i0]), round(float(start[i0]), 4)])
            balls_after = (g.legal_balls_before + g.is_legal.astype(int)).to_numpy()
            series += [
                [inn, int(b), round(float(p), 4)]
                for b, p in zip(balls_after[sel], first[sel], strict=True)
            ]
        out[mid] = series
    return out


# --- Player stats -----------------------------------------------------------------


def rate_stats(row, role: str) -> dict:
    """Strike rate (batters) or economy (bowlers), overall and on high-leverage balls.

    Pressure gap: how much better (+) or worse (-) the player scores / concedes on
    high-leverage balls than on the rest. Shown only with MIN_HIGH_LEVERAGE_BALLS+.
    """
    if row is None:
        return {}
    balls, hl, ll = row.balls_faced, row.hl_balls_faced, row.ll_balls_faced
    if role == "bat":
        overall = 100 * row.runs / balls if balls else None
        hl_rate = 100 * row.hl_runs / hl if hl >= MIN_HIGH_LEVERAGE_BALLS else None
        ll_rate = 100 * row.ll_runs / ll if ll >= MIN_HIGH_LEVERAGE_BALLS else None
        gap = hl_rate / ll_rate - 1 if hl_rate and ll_rate else None
        return {
            "strike_rate": clean(overall, 1),
            "high_leverage_strike_rate": clean(hl_rate, 1),
            "high_leverage_balls": int(hl),
            "pressure_gap": clean(gap, 3),
        }
    overall = 6 * row.runs / balls if balls else None
    hl_rate = 6 * row.hl_runs / hl if hl >= MIN_HIGH_LEVERAGE_BALLS else None
    ll_rate = 6 * row.ll_runs / ll if ll >= MIN_HIGH_LEVERAGE_BALLS else None
    gap = 1 - hl_rate / ll_rate if hl_rate and ll_rate else None
    return {
        "economy": clean(overall, 2),
        "high_leverage_economy": clean(hl_rate, 2),
        "high_leverage_balls": int(hl),
        "pressure_gap": clean(gap, 3),
    }


def split_stats(index_row, splits_row, role: str) -> dict:
    out = {
        "innings": int(index_row.innings),
        "balls": int(index_row.balls),
        "runs": int(splits_row.runs),
        "dismissals": int(splits_row.dismissals),
        "wpa": clean(index_row.wpa),
        "wpa_per_innings": clean(index_row.raw_per_innings),
        "adj_wpa_per_innings": clean(index_row.adj_per_innings),
        "credibility_weight": clean(index_row.weight, 3),
        "clutch_index": int(round(index_row["index"])),
        # 10th-90th percentile of the index when the knockout matches are resampled
        "clutch_index_range": [whole(index_row.index_p10), whole(index_row.index_p90)],
        "percentile": whole(index_row.percentile),
        "quadrant": index_row.quadrant,
        "league_adj_wpa_per_innings": clean(index_row.league_per_innings),
    }
    out.update(rate_stats(splits_row, role))
    return out


def league_stats(splits_row, role: str) -> dict | None:
    if splits_row is None:
        return None
    return {
        "innings": int(splits_row.innings),
        "balls": int(splits_row.balls),
        "runs": int(splits_row.runs),
        "wpa": clean(splits_row.wpa),
        "wpa_per_innings": clean(splits_row.wpa / splits_row.innings),
        **rate_stats(splits_row, role),
    }


def build_player_stats(index: IndexResult, splits: pd.DataFrame) -> dict[str, dict]:
    """{player_id: {pool: {role: {split: stats}}}} for players with knockout innings."""
    sp = splits.set_index(["player_id", "pool", "role", "split"])
    out: dict[str, dict] = {}
    for r in index.table.itertuples(index=False):
        row = r._asdict()
        row["index"] = row.pop("index")
        ir = pd.Series(row)
        pool_stats = out.setdefault(ir.player_id, {}).setdefault(ir.pool, {})
        role_stats = pool_stats.setdefault(ir.role, {})
        here = (ir.player_id, ir.pool, ir.role)
        role_stats[ir.split] = split_stats(ir, sp.loc[(*here, ir.split)], ir.role)
        if "league" not in role_stats:
            for split in ("league", "all"):
                key = (*here, split)
                role_stats[split] = league_stats(sp.loc[key] if key in sp.index else None, ir.role)
    return out


# --- Moments ----------------------------------------------------------------------


def ball_moment(b, matches: pd.DataFrame) -> dict:
    m = matches.loc[b.match_id]
    return {
        "match_id": b.match_id,
        "competition": key_of(m.competition),
        "pool": competitions()[m.competition].pool,
        "match": m.match_label,
        "season": int(b.season),
        "stage_label": m.stage_label,
        "innings": int(b.innings_no),
        "over": over_label(int(b.legal_balls_before)),
        "batting_team": b.batting_team,
        "batter": b.batter_name,
        "batter_id": b.batter_id,
        "bowler": b.bowler_name,
        "bowler_id": b.bowler_id,
        "situation": state_text(b),
        "outcome": outcome_text(b),
        "wp_before": clean(b.wp_before, 3),
        "wp_after": clean(b.wp_after, 3),
        "wpa": clean(b.wpa, 3),
        "leverage": clean(b.leverage, 1),
    }


def over_moments(balls: pd.DataFrame) -> pd.DataFrame:
    """Win probability the batting side gained over a whole over (by over number)."""
    g = balls.groupby(["match_id", "innings_no", "over_no"], sort=False)
    overs = g.agg(
        season=("season", "first"),
        batting_team=("batting_team", "first"),
        bowler=("bowler_name", lambda s: ", ".join(dict.fromkeys(s.dropna()))),
        batters=("batter_name", lambda s: ", ".join(dict.fromkeys(s.dropna()))),
        wp_before=("wp_before", "first"),
        wp_after=("wp_after", "last"),
        runs=("runs_total", "sum"),
        wickets=("player_out_id", "count"),
        start_score=("score_before", "first"),
        start_wickets=("wickets_before", "first"),
        target=("target_runs", "first"),
        start_legal=("legal_balls_before", "first"),
        scheduled=("scheduled_balls", "first"),
    ).reset_index()
    overs["wpa"] = overs.wp_after - overs.wp_before
    return overs


def over_record(o, matches: pd.DataFrame) -> dict:
    m = matches.loc[o.match_id]
    competition = key_of(m.competition)
    if o.innings_no == 2:
        need, left = int(o.target - o.start_score), int(o.scheduled - o.start_legal)
        situation = f"{need} needed off {left} balls"
    else:
        situation = f"{int(o.start_score)}/{int(o.start_wickets)} after {o.over_no} overs"
    return {
        "match_id": o.match_id,
        "competition": competition,
        "pool": competitions()[m.competition].pool,
        "match": m.match_label,
        "season": int(o.season),
        "stage_label": m.stage_label,
        "innings": int(o.innings_no),
        "over": int(o.over_no) + 1,
        "batting_team": o.batting_team,
        "batters": o.batters,
        "bowler": o.bowler,
        "situation": situation,
        "runs": int(o.runs),
        "wickets": int(o.wickets),
        "wp_before": clean(o.wp_before, 3),
        "wp_after": clean(o.wp_after, 3),
        "wpa": clean(o.wpa, 3),
    }


def match_record(m, series: list | None = None) -> dict:
    out = {
        "match_id": m.Index,
        "competition": key_of(m.competition),
        "pool": competitions()[m.competition].pool,
        "label": m.match_label,
        "date": clean(m.match_date),
        "season": int(m.season),
        "stage": m.stage,
        "stage_label": m.stage_label,
        "is_elimination": bool(m.is_elimination),
        "batting_first": m.team_batting_first,
        "batting_second": m.team_batting_second,
        "winner": m.winner,
        "result": result_text(m),
        "venue": m.venue,
    }
    if series is not None:
        out["series"] = series
    return out


def build_moments(con: duckdb.DuckDBPyConnection, matches: pd.DataFrame) -> dict:
    ko = _balls(con, "w.stage = 'playoff'")
    top_balls = ko.reindex(ko.wpa.abs().sort_values(ascending=False).index).head(N_MOMENT_BALLS)
    overs = over_moments(ko)
    top_overs = overs.reindex(overs.wpa.abs().sort_values(ascending=False).index).head(
        N_MOMENT_OVERS
    )
    # Season by season: IPL seasons (tournaments are every year or two, a handful of games).
    every_over = over_moments(_balls(con, f"w.competition = '{TRAINING_COMPETITION}'"))
    season_best = every_over.loc[every_over.groupby("season").wpa.apply(lambda s: s.abs().idxmax())]
    ids = sorted(set(top_balls.match_id) | set(top_overs.match_id) | set(season_best.match_id))
    series = wp_series(con, ids)
    return {
        "balls": [ball_moment(b, matches) for b in top_balls.itertuples()],
        "overs": [over_record(o, matches) for o in top_overs.itertuples()],
        "season_swings": [
            over_record(o, matches) for o in season_best.sort_values("season").itertuples()
        ],
        "matches": {
            mid: match_record(m, series.get(mid))
            for m in matches.loc[ids].itertuples()
            for mid in [m.Index]
        },
    }


# --- Per-player pages -------------------------------------------------------------


def player_pages(
    con: duckdb.DuckDBPyConnection,
    ids: list[str],
    matches: pd.DataFrame,
) -> dict[str, dict]:
    pm = con.execute(
        """
        select * from player_match
        where player_id in (select unnest(?::varchar[]))
        order by match_date, match_id, innings_no, role
        """,
        [ids],
    ).df()
    best = _balls(con, "w.stage = 'playoff'")
    bat = best.assign(player_id=best.batting_credit_id, credit=best.wpa, role="bat")
    bowl = best.assign(player_id=best.bowler_id, credit=-best.wpa, role="bowl")
    credits = pd.concat([bat, bowl])
    credits = credits[credits.player_id.isin(ids)]

    pages: dict[str, dict] = {}
    for pid, games in pm.groupby("player_id"):
        seasons = (
            games.assign(ko=games.stage == "playoff")
            .groupby(["competition", "season", "role", "ko"])
            .agg(innings=("match_id", "size"), wpa=("wpa", "sum"))
            .reset_index()
        )
        season_rows: dict[tuple[str, int, str], dict] = {}
        for s in seasons.itertuples():
            comp = key_of(s.competition)
            row = season_rows.setdefault(
                (comp, int(s.season), s.role),
                {
                    "competition": comp,
                    "season": int(s.season),
                    "role": s.role,
                    "league": None,
                    "playoff": None,
                },
            )
            row["playoff" if s.ko else "league"] = {
                "innings": int(s.innings),
                "wpa": clean(s.wpa),
            }
        ko_games = games[games.stage == "playoff"]
        log_rows = []
        for g in ko_games.itertuples():
            m = matches.loc[g.match_id]
            log_rows.append(
                {
                    "match_id": g.match_id,
                    "competition": key_of(g.competition),
                    "date": clean(g.match_date),
                    "season": int(g.season),
                    "stage_label": m.stage_label,
                    "is_elimination": bool(g.is_elimination),
                    "team": g.team,
                    "opponent": g.opponent,
                    "role": g.role,
                    "innings": int(g.innings_no),
                    "runs": int(g.runs),
                    "balls": int(g.balls_faced),
                    "dismissals": int(g.dismissals),
                    "wpa": clean(g.wpa),
                    "result": "tie"
                    if m.result_type == "tie" and not m.decided_by_super_over
                    else ("won" if m.winner == g.team else "lost"),
                }
            )
        mine = credits[credits.player_id == pid]
        mine = mine.sort_values("credit", ascending=False).head(N_PLAYER_MOMENTS)
        moments = [
            {**ball_moment(b, matches), "role": b.role, "credit": clean(b.credit, 3)}
            for b in mine.itertuples()
            if b.credit > 0
        ]
        recent = games.sort_values("match_date", ascending=False)
        pages[pid] = {
            "seasons": sorted(
                season_rows.values(), key=lambda r: (r["season"], r["competition"], r["role"])
            ),
            "knockout_matches": log_rows,
            "best_moments": moments,
            # Per competition, most recent first: IPL franchises, countries.
            "teams": {
                key_of(comp): list(dict.fromkeys(g.team))
                for comp, g in recent.groupby("competition", sort=True)
            },
        }
    return pages


# --- Top level --------------------------------------------------------------------


def export_all(
    con: duckdb.DuckDBPyConnection,
    index: IndexResult,
    splits: pd.DataFrame,
    meta_extra: dict,
    out_dir: Path = config.SITE_DATA_DIR,
) -> None:
    matches = _match_table(con).set_index("match_id")
    stats = build_player_stats(index, splits)
    ids = sorted(stats)
    people = con.execute(
        "select player_id, player_name, first_match, last_match from players "
        "where player_id in (select unnest(?::varchar[]))",
        [ids],
    ).df()
    slugs = assign_slugs(people.sort_values("player_id"))
    pages = player_pages(con, ids, matches)

    summaries = []
    for p in people.sort_values("player_name").itertuples():
        page = pages.get(p.player_id, {})
        summary = {
            "id": p.player_id,
            "slug": slugs[p.player_id],
            "name": p.player_name,
            "first_season": int(p.first_match.year),
            "last_season": int(p.last_match.year),
            "teams": page.get("teams", {}),
            "stats": stats[p.player_id],
        }
        summaries.append(summary)

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    write_json(out_dir / "players.json", summaries)
    for s in summaries:
        detail = {**s, **{k: v for k, v in pages.get(s["id"], {}).items() if k != "teams"}}
        write_json(out_dir / "players" / f"{s['id']}.json", detail)
    write_json(out_dir / "moments.json", build_moments(con, matches))
    write_json(out_dir / "meta.json", build_meta(con, index, meta_extra))
    write_json(out_dir / "myths.json", build_myths(con))
    write_json(out_dir / "cells.json", build_cells(con, ids))
    log.info("Wrote %d player files to %s", len(summaries), out_dir)


PITCHES = ("flat", "balanced", "bowler_friendly")
PITCH_LABELS = {"flat": "Flat", "balanced": "Balanced", "bowler_friendly": "Bowler-friendly"}


def build_venues(con: duckdb.DuckDBPyConnection) -> dict:
    """Every rated ground as it stands today, and the cutoffs behind the pitch labels."""
    low, high = con.execute("select * from pitch_cutoffs").fetchone()
    rows = con.execute("""
        select venue_id, venue, short_name, city, pitch, competitions, first_season,
               last_season, matches, rated_matches, venue_factor, era_adjusted_par,
               venue_wicket_factor, avg_inn1_runs, era_adjusted_avg_inn1
        from venue_ratings
        order by era_adjusted_par desc, venue
    """).df()
    key_of_code = {c.code: c.key for c in competitions().values()}
    return {
        "labels": PITCH_LABELS,
        "cutoffs": {"bowler_friendly_below": clean(low, 4), "flat_above": clean(high, 4)},
        "reference_par": 160,
        "window": 40,
        "shrinkage_matches": 15,
        "venues": [
            {
                "key": r.venue_id,
                "name": r.venue,
                "short_name": r.short_name,
                "city": None if pd.isna(r.city) else r.city,
                "pitch": r.pitch,
                "competitions": [key_of_code[c] for c in r.competitions.split()],
                "seasons": [int(r.first_season), int(r.last_season)],
                "matches": int(r.matches),
                "rated_matches": int(r.rated_matches),
                "vs_average": clean(r.venue_factor - 1, 4),
                "era_adjusted_par": clean(r.era_adjusted_par, 1),
                "wickets_vs_average": clean(r.venue_wicket_factor - 1, 4),
                "avg_first_innings": clean(r.avg_inn1_runs, 1),
                "era_adjusted_avg_first_innings": clean(r.era_adjusted_avg_inn1, 1),
            }
            for r in rows.itertuples()
        ],
    }


CELL_FIELDS = [
    "innings", "balls", "wpa", "wpa_sq", "runs", "balls_faced", "dismissals",
    "hl_balls", "hl_balls_faced", "hl_runs", "ll_balls_faced", "ll_runs",
]  # fmt: skip


def build_cells(con: duckdb.DuckDBPyConnection, ids: list[str]) -> dict:
    """Columnar per-season totals for the site's index engine (site/js/engine.js).

    rows: [player, role, competition, season, team, bucket, venue, pitch, *CELL_FIELDS],
    where player, competition, team, venue and pitch index into the lists alongside.
    Players without a knockout innings appear too: they shape the league baseline and the
    spread of talent.
    Card-only fields are zeroed for them, which the engine never reads.
    """
    cells = con.execute(
        "select * from player_cells"
        " order by season, competition, player_id, role, team, bucket, venue_id, pitch"
    ).df()
    match_cells = con.execute(
        "select * from player_match_cells"
        " order by season, competition, player_id, team, bucket, venue_id, pitch"
    ).df()
    venues = sorted(set(cells.venue_id) | set(match_cells.venue_id))
    v_idx = {v: i for i, v in enumerate(venues)}
    s_idx = {p: i for i, p in enumerate(PITCHES)}
    players = sorted(set(cells.player_id))
    teams = sorted(set(cells.team) | set(match_cells.team))
    comps = [c.key for c in competitions().values()]
    p_idx = {p: i for i, p in enumerate(players)}
    t_idx = {t: i for i, t in enumerate(teams)}
    c_idx = {c.code: comps.index(c.key) for c in competitions().values()}
    known = set(ids)
    rows = []
    for r in cells.itertuples(index=False):
        full = r.player_id in known
        values = [
            int(r.innings),
            int(r.balls),
            round(float(r.wpa), 6),
            float(f"{r.wpa_sq:.7g}"),
            *(int(getattr(r, f)) if full else 0 for f in CELL_FIELDS[4:]),
        ]
        rows.append(
            [p_idx[r.player_id], r.role, c_idx[r.competition], int(r.season),
             t_idx[r.team], r.bucket, v_idx[r.venue_id], s_idx[r.pitch], *values]
        )  # fmt: skip
    matches = [
        [p_idx[r.player_id], c_idx[r.competition], int(r.season), t_idx[r.team], r.bucket,
         v_idx[r.venue_id], s_idx[r.pitch], int(r.matches)]
        for r in match_cells.itertuples(index=False)
        if r.player_id in known
    ]  # fmt: skip
    return {
        "players": players,
        "competitions": comps,
        "teams": teams,
        "venues": venues,
        "pitches": list(PITCHES),
        "fields": [
            "player",
            "role",
            "competition",
            "season",
            "team",
            "bucket",
            "venue",
            "pitch",
            *CELL_FIELDS,
        ],  # fmt: skip
        "rows": rows,
        "match_fields": [
            "player",
            "competition",
            "season",
            "team",
            "bucket",
            "venue",
            "pitch",
            "matches",
        ],  # fmt: skip
        "matches": matches,
    }


def build_meta(con: duckdb.DuckDBPyConnection, index: IndexResult, extra: dict) -> dict:
    coverage = (
        con.execute("""
        select competition,
               count(*) filter (where not is_excluded)                         as matches,
               count(*) filter (where not is_excluded and stage = 'playoff')   as playoff,
               count(*) filter (where not is_excluded and is_elimination)      as elimination,
               min(season) as first_season, max(season) as last_season
        from matches group by 1
    """)
        .df()
        .set_index("competition")
    )
    balls = con.execute("select count(*) from ball_wpa").fetchone()[0]
    manifests = [config.RAW_DIR / key / "_manifest.json" for key in config.SOURCES]
    dates = [json.loads(m.read_text())["downloaded_at"] for m in manifests if m.exists()]
    downloaded = min(dates) if dates else None
    return {
        "source": {
            "name": "Cricsheet",
            "url": "https://cricsheet.org",
            "license": "Open Data Commons Attribution License",
            "downloaded_at": downloaded,
        },
        # Display order. Everything on the site that lists competitions or pools reads these.
        "competitions": [
            {
                "key": c.key,
                "label": c.label,
                "short_label": c.short_label,
                "pool": c.pool,
                "organiser": c.organiser,
                "league_games": c.league_games,
            }
            for c in competitions().values()
            if c.code in coverage.index
        ],
        "pools": [
            {
                "key": p.key,
                "label": p.label,
                "short_label": p.short_label,
                "min_innings": p.min_innings,
                "talent_pool": p.talent_pool,
                "competitions": [
                    c.key
                    for c in competitions().values()
                    if c.pool == p.key and c.code in coverage.index
                ],
            }
            for p in pools().values()
        ],
        "coverage": {
            c.key: {
                "matches": int(r.matches),
                "playoff_matches": int(r.playoff),
                "elimination_matches": int(r.elimination),
                "seasons": [int(r.first_season), int(r.last_season)],
            }
            for c in competitions().values()
            if c.code in coverage.index
            for r in [coverage.loc[c.code]]
        },
        "balls_with_wpa": int(balls),
        "defaults": {
            # The site's minimum-innings filter.
            "min_knockout_innings": DEFAULT_MIN_INNINGS,
            "split": "playoff",
        },
        "splits": SPLIT_LABELS,
        "knockout_splits": list(KNOCKOUT_SPLITS),
        "quadrants": QUADRANT_LABELS,
        "pitch": build_venues(con),
        "index": {
            "center": INDEX_CENTER,
            "scale": INDEX_SCALE,
            "high_leverage_threshold": HIGH_LEVERAGE,
            "min_high_leverage_balls": MIN_HIGH_LEVERAGE_BALLS,
            # Per pool. Its spread and percentiles use players with MIN_INNINGS knockout
            # innings in that pool (pools[].min_innings).
            "parameters": {
                pool: {k: {kk: clean(vv, 8) for kk, vv in v.items()} for k, v in params.items()}
                for pool, params in index.params.items()
            },
        },
        **extra,
    }
