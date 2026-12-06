"""Credibility weighting, the 0-100 scale and quadrants (no data or model needed)."""

import numpy as np
import pandas as pd
import pytest

from clutch.metrics.clutch_index import (
    INDEX_CENTER,
    Credibility,
    between_variance,
    compute_index,
    quadrant,
    to_index,
    within_variance,
)


def test_credibility_weight_is_balls_over_balls_plus_k():
    c = Credibility(mu=0.0, sigma2=1.0, tau2=0.01)  # K = 100 balls
    assert c.k == pytest.approx(100)
    np.testing.assert_allclose(c.weight([0, 100, 300]), [0, 0.5, 0.75])


def test_shrinkage_pulls_small_samples_to_the_average():
    c = Credibility(mu=0.001, sigma2=1.0, tau2=0.01)
    assert c.shrink(0.05, 0)[()] == pytest.approx(0.001)  # no balls: just the average
    assert c.shrink(0.05, 100)[()] == pytest.approx(0.0255)  # halfway
    assert c.shrink(0.05, 1e9)[()] == pytest.approx(0.05)  # huge sample: their own rate


def test_within_variance_pools_around_each_players_mean():
    values = np.array([1.0, 3.0, 10.0, 14.0])
    groups = np.array(["a", "a", "b", "b"])
    # deviations: -1, 1, -2, 2 -> 10 / (4 values - 2 players)
    assert within_variance(values, groups) == pytest.approx(5.0)


def test_between_variance_recovers_the_true_spread_of_players():
    rng = np.random.default_rng(1)
    n_players, tau, sigma = 400, 0.01, 0.2
    true_rates = rng.normal(0, tau, n_players)
    balls = rng.integers(50, 1500, n_players)
    observed = true_rates + rng.normal(0, sigma / np.sqrt(balls))
    est = between_variance(observed, balls, sigma**2)
    assert est == pytest.approx(tau**2, rel=0.25)


def test_between_variance_never_goes_negative():
    assert between_variance(np.zeros(10), np.full(10, 100), sigma2=1.0) > 0


def test_index_scale_and_clipping():
    np.testing.assert_allclose(
        to_index([0.0, 0.01, -0.01, 1.0, -1.0], spread=0.01), [50, 65, 35, 100, 0]
    )


def test_quadrants_split_at_zero():
    assert list(quadrant([1, -1, 1, -1], [1, 1, -1, -1])) == [
        "big_game_hunter",
        "rise_to_the_occasion",
        "flat_track_bully",
        "quiet_in_big_games",
    ]


def _synthetic(seed=0, n_players=60):
    """Players with a true knockout rate; balls drawn with noise; one role (bat)."""
    rng = np.random.default_rng(seed)
    balls_rows, split_rows = [], []
    for i in range(n_players):
        pid = f"p{i}"
        talent = rng.normal(0, 0.003)
        for stage, n_inn, per in (("league", 60, 20), ("playoff", 2 + i % 12, 20)):
            for m in range(n_inn):
                w = rng.normal(talent, 0.03, per)
                elim = stage == "playoff" and m % 4 != 0
                balls_rows.append(
                    pd.DataFrame(
                        {
                            "player_id": pid,
                            "role": "bat",
                            "stage": stage,
                            "is_elimination": elim,
                            "match": f"{stage}{m}",
                            "wpa": w,
                        }
                    )
                )
    pb = pd.concat(balls_rows, ignore_index=True)
    pb["wpa_oos"] = pb.wpa
    for split, mask in (
        ("all", pb.stage.notna()),
        ("league", pb.stage == "league"),
        ("playoff", pb.stage == "playoff"),
        ("elimination", pb.is_elimination),
    ):
        g = pb[mask].groupby(["player_id", "role"])
        agg = g.agg(innings=("match", "nunique"), balls=("wpa", "size"), wpa=("wpa", "sum"))
        split_rows.append(agg.reset_index().assign(split=split))
    ps = pd.concat(split_rows, ignore_index=True)
    ps["wpa_oos"] = ps.wpa
    # Synthetic data has no bowlers; give the bowling side a copy so both roles run.
    return (
        pd.concat([pb, pb.assign(role="bowl")], ignore_index=True),
        pd.concat([ps, ps.assign(role="bowl")], ignore_index=True),
    )


def test_compute_index_end_to_end():
    pb, ps = _synthetic()
    result = compute_index(pb, ps, min_innings=6)
    t = result.table[(result.table.role == "bat") & (result.table.split == "playoff")]
    assert len(t) == 60
    # Every adjusted rate lies between the player's raw rate and the role average.
    mu = result.params["bat/playoff"]["mu_per_ball"]
    lo = np.minimum(t.raw_per_ball, mu) - 1e-12
    hi = np.maximum(t.raw_per_ball, mu) + 1e-12
    assert ((t.adj_per_ball >= lo) & (t.adj_per_ball <= hi)).all()
    # More balls, more weight on the player's own record.
    assert t.sort_values("balls").weight.is_monotonic_increasing
    assert t["index"].between(0, 100).all()
    assert t.qualified.sum() == (t.innings >= 6).sum()
    assert t.loc[t.qualified, "percentile"].notna().all()
    assert t.loc[~t.qualified, "percentile"].isna().all()
    # Positive adjusted WPA <-> above 50 <-> a top quadrant.
    above = t.adj_per_innings > 0
    assert ((t["index"] > INDEX_CENTER) == above).all()
    assert (t.quadrant.isin(["big_game_hunter", "rise_to_the_occasion"]) == above).all()
