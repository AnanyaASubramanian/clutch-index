"""Does the Clutch Index depend on which win-probability model produced the WPA?

The production index uses WPA from the final model, trained on every season, so it has
seen the matches it is scoring. As a check, the whole index is rebuilt from WPA where
every ball's win probability came from a model that never saw that ball's season
(leave-one-season-out). If the two disagree a lot, the index is partly a product of
the model memorising its training data.

A second baseline puts that in context: how much would the rankings move if the
knockouts had gone slightly differently? That is estimated by resampling knockout
matches (a match bootstrap) and rebuilding the index each time.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from clutch.metrics.clutch_index import DEFAULT_MIN_INNINGS, KNOCKOUT_SPLITS, compute_index

TOP_N = 25
N_MOVERS = 10
BOOTSTRAP_RESAMPLES = 200
VIEWS = [(split, role) for split in KNOCKOUT_SPLITS for role in ("bat", "bowl")]


def _rho(a, b) -> float:
    return float(spearmanr(a, b)[0])


@dataclass
class Comparison:
    summary: pd.DataFrame  # one row per (split, role)
    players: pd.DataFrame  # every qualified player with both indexes
    movers: pd.DataFrame  # biggest |change| per split, with the match that drove it


def compare(
    final: pd.DataFrame, oos: pd.DataFrame, player_match: pd.DataFrame, names: dict[str, str]
) -> Comparison:
    m = final.merge(oos, on=["player_id", "role", "split"], suffixes=("", "_oos"))
    m = m[m.qualified].copy()
    m["name"] = m.player_id.map(names)
    m["change"] = m["index"] - m.index_oos
    m["quadrant_changed"] = m.quadrant != m.quadrant_oos

    rows = []
    for split, role in VIEWS:
        q = m[(m.split == split) & (m.role == role)]
        top = q.nlargest(TOP_N, "index")
        top_oos = q.nlargest(TOP_N, "index_oos")
        rows.append(
            {
                "split": split,
                "role": role,
                "qualified_players": len(q),
                "spearman_all": _rho(q["index"], q.index_oos),
                "spearman_top25": _rho(top["index"], top.index_oos),
                "spearman_top10": _rho(top["index"].head(10), top.index_oos.head(10)),
                "top25_shared": len(set(top.player_id) & set(top_oos.player_id)),
                "quadrant_changes": int(q.quadrant_changed.sum()),
                "median_abs_change": float(q.change.abs().median()),
                "max_abs_change": float(q.change.abs().max()),
            }
        )

    movers = []
    pm = player_match[player_match.stage == "playoff"].copy()
    pm["diff"] = pm.wpa - pm.wpa_oos
    for split in KNOCKOUT_SPLITS:
        q = m[m.split == split]
        top = q.reindex(q.change.abs().sort_values(ascending=False).index).head(N_MOVERS)
        for t in top.itertuples():
            games = pm[(pm.player_id == t.player_id) & (pm.role == t.role)]
            if split == "elimination":
                games = games[games.is_elimination]
            games = games.reindex(games["diff"].abs().sort_values(ascending=False).index)
            g = games.iloc[0]
            total = games["diff"].sum()
            first_innings_share = games.loc[games.innings_no == 1, "diff"].abs().sum() / max(
                games["diff"].abs().sum(), 1e-12
            )
            movers.append(
                {
                    "split": split,
                    "name": t.name,
                    "player_id": t.player_id,
                    "role": t.role,
                    "knockout_innings": t.innings,
                    "index": t.index,
                    "index_oos": t.index_oos,
                    "change": t.change,
                    "wpa": t.wpa,
                    "wpa_oos": t.wpa_oos,
                    "rank": int((q[q.role == t.role]["index"] > t.index).sum() + 1),
                    "rank_oos": int((q[q.role == t.role].index_oos > t.index_oos).sum() + 1),
                    "quadrant": t.quadrant,
                    "quadrant_oos": t.quadrant_oos,
                    "biggest_match": g.match_label,
                    "biggest_match_innings": int(g.innings_no),
                    "biggest_match_diff": g["diff"],
                    "biggest_match_share": abs(g["diff"]) / max(games["diff"].abs().sum(), 1e-12),
                    "first_innings_share": first_innings_share,
                    "total_diff": total,
                }
            )
    return Comparison(pd.DataFrame(rows), m, pd.DataFrame(movers))


def bootstrap_rank_stability(
    player_balls: pd.DataFrame,
    player_splits: pd.DataFrame,
    player_match: pd.DataFrame,
    final: pd.DataFrame,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = 0,
    min_innings: int = DEFAULT_MIN_INNINGS,
    talent_pool: str = "all",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """How much the index moves when the knockouts themselves are resampled.

    Each resample draws the knockout matches with replacement (league matches are kept
    as they are). A match drawn twice counts as two innings for everyone in it. Every
    player's knockout totals and the whole index, credibility fit included, are rebuilt.

    Returns (per view: top-25 Spearman between the real index and the resampled ones;
    per player: the 10th-90th percentile range of their resampled index).
    """
    rng = np.random.default_rng(seed)
    ko_balls = player_balls[player_balls.stage == "playoff"]
    rest = player_balls[player_balls.stage != "playoff"]
    ko_games = player_match[player_match.stage == "playoff"]
    keep = player_splits[player_splits.split.isin(["all", "league"])]
    matches = np.sort(ko_games.match_id.unique())
    base = final.set_index(["player_id", "role", "split"])
    out: dict[tuple[str, str], list[float]] = {view: [] for view in VIEWS}
    draws = []
    for _ in range(resamples):
        copies = pd.Series(rng.choice(matches, len(matches), replace=True)).value_counts()
        n_ball = ko_balls.match_id.map(copies).fillna(0).astype(int)
        balls = ko_balls.loc[ko_balls.index.repeat(n_ball)]
        games = ko_games.assign(copies=ko_games.match_id.map(copies).fillna(0).astype(int))
        splits = [keep]
        for split in KNOCKOUT_SPLITS:
            g = games if split == "playoff" else games[games.is_elimination]
            g = g.assign(b=g.balls * g.copies, w=g.wpa * g.copies)
            agg = g.groupby(["player_id", "role"]).agg(
                innings=("copies", "sum"), balls=("b", "sum"), wpa=("w", "sum")
            )
            agg = agg[agg.innings > 0].reset_index()
            splits.append(agg.assign(split=split))
        boot = compute_index(
            pd.concat([rest, balls]),
            pd.concat(splits),
            min_innings=min_innings,
            talent_pool=talent_pool,
        ).table
        boot = boot.set_index(["player_id", "role", "split"])["index"]
        draws.append(boot)
        for split, role in VIEWS:
            q = base.xs((role, split), level=(1, 2))
            top = q[q.qualified].nlargest(TOP_N, "index")
            b = boot.reindex([(pid, role, split) for pid in top.index])
            ok = b.notna().to_numpy()
            out[(split, role)].append(_rho(top["index"].to_numpy()[ok], b.to_numpy()[ok]))
    summary = pd.DataFrame(
        [
            {
                "split": split,
                "role": role,
                "bootstrap_top25_median": float(np.median(v)),
                "bootstrap_top25_p10": float(np.percentile(v, 10)),
                "bootstrap_top25_p90": float(np.percentile(v, 90)),
            }
            for (split, role), v in out.items()
        ]
    )
    # A player whose knockout matches were all left out of a resample has no index in
    # it; their range comes from the resamples where they appear.
    all_draws = pd.concat(draws, axis=1)
    ranges = pd.DataFrame(
        {
            "index_p10": all_draws.quantile(0.1, axis=1),
            "index_p90": all_draws.quantile(0.9, axis=1),
        }
    ).reset_index()
    return summary, ranges


def run(
    player_balls: pd.DataFrame,
    player_splits: pd.DataFrame,
    player_match: pd.DataFrame,
    names: dict[str, str],
) -> tuple[Comparison, pd.DataFrame]:
    final = compute_index(player_balls, player_splits, "wpa").table
    oos = compute_index(player_balls, player_splits, "wpa_oos").table
    comparison = compare(final, oos, player_match, names)
    noise, ranges = bootstrap_rank_stability(player_balls, player_splits, player_match, final)
    comparison.summary = comparison.summary.merge(noise, on=["split", "role"])
    return comparison, ranges
