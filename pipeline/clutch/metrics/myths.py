"""Myth Busters: common cricket claims tested against the IPL and T20 World Cup data.

Each myth gets a verdict from a 95% interval, never by hand:

    TRUE        the interval sits entirely on the side the claim predicts
    FALSE       the interval sits entirely on the other side
    NOT PROVEN  the interval includes "no difference"

Knockouts here are elimination matches (the loser goes out), compared with league games;
the 2010 third-place match and Qualifier 1 are in neither group. The player myth uses the
site's default view instead (all playoffs, at least six innings), so it matches the
dashboard. The IPL-vs-World-Cup myth compares players with at least three knockout
innings in each (the World Cup's qualifying mark).
"""

from __future__ import annotations

import math

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

from clutch import config
from clutch.competitions import TRAINING_COMPETITION
from clutch.metrics.clutch_index import DEFAULT_MIN_INNINGS, MIN_INNINGS

Z95 = stats.norm.ppf(0.975)
BOOTSTRAP_RESAMPLES = 2000
SEED = 20261206
PHASES = {"powerplay": "Overs 1–6", "middle": "Overs 7–15", "death": "Overs 16–20"}


def verdict(lo: float, hi: float, null: float = 0.0) -> str:
    if lo > null:
        return "TRUE"
    if hi < null:
        return "FALSE"
    return "NOT PROVEN"


def difference_interval(k1: int, n1: int, k2: int, n2: int) -> tuple[float, float, float]:
    """Difference of two proportions (k1/n1 - k2/n2) with a 95% Wald interval."""
    p1, p2 = k1 / n1, k2 / n2
    se = math.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
    d = p1 - p2
    return d, d - Z95 * se, d + Z95 * se


def correlation_interval(r: float, n: int) -> tuple[float, float]:
    """95% interval for a Pearson correlation (Fisher z)."""
    z, se = math.atanh(r), 1 / math.sqrt(n - 3)
    return math.tanh(z - Z95 * se), math.tanh(z + Z95 * se)


def split_half(innings: pd.DataFrame) -> pd.DataFrame:
    """Each player's innings alternately into two halves, in date order: mean WPA of each."""
    ordered = innings.sort_values(["player_id", "match_date", "match_id"])
    half = ordered.groupby("player_id").cumcount() % 2
    return ordered.assign(half=half).pivot_table(
        index="player_id", columns="half", values="wpa", aggfunc="mean"
    )


def pct(p: float) -> str:
    return f"{round(p * 100)}%"


def points(d: float) -> str:
    """A difference of proportions as percentage points: 0.056 -> '6 points'."""
    v = round(abs(d) * 100)
    return f"{v} point{'' if v == 1 else 's'}"


# --- The myths --------------------------------------------------------------------


def rate_myth(
    results: pd.DataFrame, column: str, myth_id: str, claim: str, series: str, describe
) -> dict:
    ko = results[results.is_elimination]
    lg = results[~results.is_elimination]
    k1, n1, k2, n2 = int(ko[column].sum()), len(ko), int(lg[column].sum()), len(lg)
    d, lo, hi = difference_interval(k1, n1, k2, n2)
    v = verdict(lo, hi)
    finding, detail = describe(k1, n1, k2, n2, d, v)
    return {
        "id": myth_id,
        "claim": claim,
        "verdict": v,
        "finding": finding,
        "detail": detail,
        "method": (
            f"Completed IPL matches without a rain revision or super over: {n2} league games "
            f"and {n1} knockouts. 95% interval for the knockout-minus-league difference: "
            f"{lo * 100:+.0f} to {hi * 100:+.0f} points."
        ),
        "chart": {
            "format": "share",
            "reference": 0.5,
            "categories": ["League games", "Knockouts"],
            "series": [
                {"name": series, "values": [round(k2 / n2, 4), round(k1 / n1, 4)], "n": [n2, n1]}
            ],
        },
    }


def describe_chasing(k1, n1, k2, n2, d, v):
    finding = (
        f"Chasing sides won {pct(k1 / n1)} of knockouts ({k1} of {n1}), "
        f"against {pct(k2 / n2)} of league games."
    )
    if v == "TRUE":
        detail = "Knockout chases succeed more often, by more than chance alone would explain."
    elif v == "FALSE":
        detail = "Knockout chases succeed less often, by more than chance alone would explain."
    else:
        lean = "lower" if d < 0 else "higher"
        detail = (
            f"If anything the knockout rate is {lean}, by {points(d)}. With only {n1} knockouts, "
            "a gap that size is well within what chance produces, so the data can't say "
            "chasing is easier, or harder, when the season is on the line."
        )
    return finding, detail


def describe_toss(k1, n1, k2, n2, d, v):
    finding = (
        f"Toss winners won {pct(k1 / n1)} of knockouts ({k1} of {n1}), "
        f"against {pct(k2 / n2)} of league games."
    )
    if v == "TRUE":
        detail = "The toss winner's edge is bigger in knockouts, by more than chance explains."
    elif v == "FALSE":
        detail = "The toss winner's edge is smaller in knockouts, by more than chance explains."
    else:
        lean = "bigger" if d > 0 else "smaller"
        detail = (
            f"The knockout edge looks {lean}, by {points(d)}, but {n1} matches is too few to "
            "separate that from luck. In league games the toss is close to a coin flip."
        )
    return finding, detail


def death_myth(phase: pd.DataFrame) -> dict:
    """Is a death-over ball worth more, in knockouts, than a ball in any other phase?"""
    rng = np.random.default_rng(SEED)
    table = {}
    for ko, group in phase.groupby("is_elimination"):
        totals = group.groupby("phase")[["swing", "balls"]].sum()
        table[bool(ko)] = (totals.swing / totals.balls).to_dict()

    ko = phase[phase.is_elimination].pivot_table(
        index="match_id", columns="phase", values=["swing", "balls"], fill_value=0
    )
    ids = np.arange(len(ko))
    ratios = []
    for _ in range(BOOTSTRAP_RESAMPLES):
        s = ko.iloc[rng.choice(ids, len(ids))].sum()
        rate = s["swing"] / s["balls"]
        ratios.append(rate["death"] / max(rate["powerplay"], rate["middle"]))
    lo, hi = np.percentile(ratios, [2.5, 97.5])
    rates = table[True]
    ratio = rates["death"] / max(rates["powerplay"], rates["middle"])
    v = verdict(lo, hi, null=1.0)
    league_ratio = table[False]["death"] / max(table[False]["powerplay"], table[False]["middle"])
    n_matches = len(ko)
    finding = (
        f"In knockouts, a death-over ball moves the win probability by "
        f"{rates['death'] * 100:.1f} points on average, against "
        f"{rates['middle'] * 100:.1f} in the middle overs and "
        f"{rates['powerplay'] * 100:.1f} in the powerplay."
    )
    if v == "TRUE":
        detail = (
            f"Each death-over ball is worth about {ratio:.1f} times a ball from the next-busiest "
            f"phase. That's not special to knockouts: in league games the ratio is "
            f"{league_ratio:.1f}. There are fewer death-over balls, though, so the middle overs "
            "still move more win probability in total."
        )
    elif v == "FALSE":
        detail = "Death-over balls are worth less than balls from another phase, beyond chance."
    else:
        detail = (
            f"Death-over balls are the biggest, but only {ratio:.2f} times the next-busiest "
            f"phase, and with {n_matches} knockouts a gap that small could be chance. League "
            f"games show the same pattern (a ratio of {league_ratio:.2f}): knockouts don't "
            "change where the match is decided."
        )
    return {
        "id": "death_overs",
        "claim": "In knockouts, the death overs swing the match more than any other phase.",
        "verdict": v,
        "finding": finding,
        "detail": detail,
        "method": (
            "Average win probability moved per ball (either direction), by phase, in "
            f"{n_matches} IPL knockouts. 95% interval for the death-over ratio against the "
            f"next-busiest phase, from resampling whole matches: {lo:.2f} to {hi:.2f}."
        ),
        "chart": {
            "format": "swing",
            "reference": None,
            "categories": list(PHASES.values()),
            "series": [
                {"name": "Knockouts", "values": [round(rates[p], 6) for p in PHASES]},
                {"name": "League games", "values": [round(table[False][p], 6) for p in PHASES]},
            ],
        },
    }


def repeat_myth(innings: pd.DataFrame, min_innings: int = DEFAULT_MIN_INNINGS) -> dict:
    """Do players who do well in some knockouts do well in the others?"""
    roles = {"bat": "Batters", "bowl": "Bowlers"}
    ko_r, lg_r, counts, zs = [], [], [], []
    for role in roles:
        r = innings[innings.role == role]
        ko = r[r.stage == "playoff"]
        enough = ko.groupby("player_id").size()
        ids = enough[enough >= min_innings].index
        ko_halves = split_half(ko[ko.player_id.isin(ids)])
        lg_halves = split_half(r[(r.stage == "league") & r.player_id.isin(ids)]).dropna()
        rk = float(np.corrcoef(ko_halves[0], ko_halves[1])[0, 1])
        rl = float(np.corrcoef(lg_halves[0], lg_halves[1])[0, 1])
        ko_r.append(round(rk, 3))
        lg_r.append(round(rl, 3))
        counts.append(len(ko_halves))
        zs.append((math.atanh(rk), len(ko_halves) - 3))
    # Pool the two roles on the Fisher z scale, weighting each by its sample size.
    weight = sum(w for _, w in zs)
    z = sum(v * w for v, w in zs) / weight
    lo, hi = math.tanh(z - Z95 / math.sqrt(weight)), math.tanh(z + Z95 / math.sqrt(weight))
    pooled = math.tanh(z)
    v = verdict(lo, hi)
    finding = (
        f"Split each player's knockout innings in two and the halves barely agree: a "
        f"correlation of {ko_r[0]:+.2f} for batters and {ko_r[1]:+.2f} for bowlers. "
        f"The same players' league innings agree at {lg_r[0]:+.2f} and {lg_r[1]:+.2f}."
    )
    if v == "TRUE":
        detail = "Good knockout records do tend to repeat, by more than chance alone would explain."
    elif v == "FALSE":
        detail = "Good knockout records tend to be followed by poor ones, beyond chance."
    else:
        detail = (
            "League form repeats; knockout form, so far, doesn't, at least not measurably. That "
            "doesn't prove clutch is a myth. Even the busiest players have only a handful of "
            "knockouts, and a handful of innings is mostly luck. It's why every Clutch Index is "
            "pulled toward average until a player has a long knockout record, and why each card "
            "shows a range."
        )
    return {
        "id": "clutch_repeats",
        "claim": "Some players are just clutch: a good knockout record repeats.",
        "verdict": v,
        "finding": finding,
        "detail": detail,
        "method": (
            f"Players with at least {min_innings} playoff innings in a role ({counts[0]} batters, "
            f"{counts[1]} bowlers). Their innings alternate into two halves by date; the "
            "correlation compares players' average WPA in one half with the other. Both roles "
            f"together: {pooled:+.2f}, 95% interval {lo:+.2f} to {hi:+.2f}."
        ),
        "chart": {
            "format": "correlation",
            "reference": 0,
            "categories": list(roles.values()),
            "series": [
                {"name": "Knockout halves", "values": ko_r, "n": counts},
                {"name": "League halves", "values": lg_r, "n": counts},
            ],
        },
    }


def pooled_correlation(parts: list[tuple[float, int]]) -> tuple[float, float, float]:
    """Pool correlations (r, n) on the Fisher z scale, weighting each by n - 3.
    Returns the pooled r and its 95% interval."""
    weight = sum(n - 3 for _, n in parts)
    # A perfect +-1 has no finite z; clamp it just inside.
    z = sum(math.atanh(max(min(r, 0.9999), -0.9999)) * (n - 3) for r, n in parts) / weight
    half = Z95 / math.sqrt(weight)
    return math.tanh(z), math.tanh(z - half), math.tanh(z + half)


def transfer_myth(
    innings: pd.DataFrame, min_innings: int = MIN_INNINGS["intl"], a: str = "ipl", b: str = "intl"
) -> dict:
    """Do IPL playoff performers also perform in international knockouts (pool a v pool b)?"""
    roles = {"bat": "Batters", "bowl": "Bowlers"}
    ko_r, lg_r, counts = [], [], []
    for role in roles:
        r = innings[innings.role == role]
        ko = r[r.stage == "playoff"].groupby(["player_id", "pool"]).wpa
        size, mean = ko.size().unstack(), ko.mean().unstack()
        both = size.index[(size.get(a, 0) >= min_innings) & (size.get(b, 0) >= min_innings)]
        ko_pair = mean.loc[both, [a, b]]
        league = r[(r.stage == "league") & r.player_id.isin(both)]
        lg_pair = league.groupby(["player_id", "pool"]).wpa.mean().unstack().dropna()
        ko_r.append(round(float(np.corrcoef(ko_pair[a], ko_pair[b])[0, 1]), 3))
        lg_r.append(round(float(np.corrcoef(lg_pair[a], lg_pair[b])[0, 1]), 3))
        counts.append(len(ko_pair))
    pooled, lo, hi = pooled_correlation(list(zip(ko_r, counts, strict=True)))
    league_pooled, league_lo, league_hi = pooled_correlation(list(zip(lg_r, counts, strict=True)))
    v = verdict(lo, hi)
    finding = (
        f"For players with knockouts in both, IPL playoff form and international knockout form "
        f"barely line up: a correlation of {ko_r[0]:+.2f} for batters and {ko_r[1]:+.2f} for "
        f"bowlers. Their league form does carry over to international group games "
        f"({lg_r[0]:+.2f} and {lg_r[1]:+.2f})."
    )
    if v == "TRUE":
        detail = "Players who shine in IPL playoffs tend to shine in international knockouts too."
    elif v == "FALSE":
        detail = "IPL playoff stars tend to struggle in international knockouts, beyond chance."
    else:
        detail = (
            "Good players are good in both competitions: their everyday form transfers. A big-"
            "game record in one doesn't predict one in the other, at least not measurably. With "
            "a handful of international knockouts each, that may be mostly luck, the same reason a "
            "player's own knockout record barely repeats."
        )
    return {
        "id": "big_stage",
        "claim": "IPL playoff stars are international knockout stars.",
        "verdict": v,
        "finding": finding,
        "detail": detail,
        "method": (
            f"Players with at least {min_innings} knockout innings in a role in both the IPL "
            f"and international tournaments, the men's T20 World Cup and T20 Asia Cup ({counts[0]} "
            f"batters, {counts[1]} bowlers). The "
            "correlation compares each player's average WPA per IPL playoff innings with their "
            "average per international knockout innings (World Cup semi-finals and finals, "
            "Asia Cup Super Four games and finals). Both roles together: "
            f"{pooled:+.2f}, 95% interval {lo:+.2f} to {hi:+.2f}. For comparison, IPL league "
            f"games against international group games: {league_pooled:+.2f} "
            f"({league_lo:+.2f} to {league_hi:+.2f})."
        ),
        "chart": {
            "format": "correlation",
            "reference": 0,
            "categories": list(roles.values()),
            "series": [
                {"name": "Knockouts: IPL v international", "values": ko_r, "n": counts},
                {"name": "League v group games", "values": lg_r, "n": counts},
            ],
        },
    }


def build_myths(con: duckdb.DuckDBPyConnection) -> list[dict]:
    sql = config.SQL_DIR / "myths"
    results = con.execute((sql / "results.sql").read_text()).df()
    if results.empty:
        return []
    phase = con.execute((sql / "phase_swing.sql").read_text()).df()
    innings = con.execute(
        "select player_id, role, competition, pool, match_id, match_date, stage, wpa "
        "from player_match"
    ).df()
    return [
        rate_myth(
            results,
            "chase_won",
            "chasing",
            "Chasing is easier in knockouts.",
            "Chasing side won",
            describe_chasing,
        ),
        rate_myth(
            results,
            "toss_won",
            "toss",
            "The toss matters more in knockouts.",
            "Toss winner won",
            describe_toss,
        ),
        death_myth(phase),
        repeat_myth(innings[innings.competition == TRAINING_COMPETITION]),
        transfer_myth(innings),
    ]
