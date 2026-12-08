"""Scoring rules, calibration tables and match-level bootstrap intervals."""

from __future__ import annotations

import numpy as np
import pandas as pd

EPS = 1e-6


def brier(p: np.ndarray, y: np.ndarray) -> float:
    """Mean squared error of the probability: 0 is perfect, 0.25 is a coin flip."""
    return float(np.mean((np.asarray(p) - np.asarray(y)) ** 2))


def log_loss(p: np.ndarray, y: np.ndarray) -> float:
    p = np.clip(np.asarray(p, dtype=float), EPS, 1 - EPS)
    y = np.asarray(y, dtype=float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def reliability(p: np.ndarray, y: np.ndarray, bins: int = 10) -> pd.DataFrame:
    """Predicted vs observed win rate in equal-width probability bins."""
    p = np.asarray(p, dtype=float)
    idx = np.minimum((p * bins).astype(int), bins - 1)
    df = pd.DataFrame({"bin": idx, "p": p, "y": np.asarray(y, dtype=float)})
    out = df.groupby("bin").agg(predicted=("p", "mean"), observed=("y", "mean"), n=("y", "size"))
    return out.reset_index()


def ece(p: np.ndarray, y: np.ndarray, bins: int = 10) -> float:
    """Expected calibration error: the average gap between predicted and observed win
    rates, weighted by how many balls fall in each probability bin."""
    r = reliability(p, y, bins)
    return float(np.sum(r.n * np.abs(r.predicted - r.observed)) / r.n.sum())


def brier_interval(
    p: np.ndarray, y: np.ndarray, match_ids: np.ndarray, n_boot: int = 300, seed: int = 0
) -> tuple[float, float]:
    """95% interval for the Brier score, resampling whole matches.

    Balls within a match share one outcome, so resampling individual balls would
    pretend there is far more independent evidence than there is.
    """
    codes, uniq = pd.factorize(np.asarray(match_ids))
    se = (np.asarray(p) - np.asarray(y)) ** 2
    se_sum = np.bincount(codes, weights=se, minlength=len(uniq))
    count = np.bincount(codes, minlength=len(uniq)).astype(float)
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, len(uniq), size=(n_boot, len(uniq)))
    w = np.stack([np.bincount(d, minlength=len(uniq)) for d in draws])
    scores = (w @ se_sum) / (w @ count)
    lo, hi = np.quantile(scores, [0.025, 0.975])
    return float(lo), float(hi)


def brier_difference(
    p_a: np.ndarray,
    p_b: np.ndarray,
    y: np.ndarray,
    match_ids: np.ndarray,
    n_boot: int = 1000,
    seed: int = 0,
) -> tuple[float, float, float]:
    """Brier(a) - Brier(b) with a 95% interval, resampling whole matches (paired: both
    models are scored on the same resampled matches)."""
    codes, uniq = pd.factorize(np.asarray(match_ids))
    y = np.asarray(y, dtype=float)
    d = (np.asarray(p_a) - y) ** 2 - (np.asarray(p_b) - y) ** 2
    d_sum = np.bincount(codes, weights=d, minlength=len(uniq))
    count = np.bincount(codes, minlength=len(uniq)).astype(float)
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, len(uniq), size=(n_boot, len(uniq)))
    w = np.stack([np.bincount(r, minlength=len(uniq)) for r in draws])
    boot = (w @ d_sum) / (w @ count)
    lo, hi = np.quantile(boot, [0.025, 0.975])
    return float(d.mean()), float(lo), float(hi)


def score(p: np.ndarray, y: np.ndarray, match_ids: np.ndarray) -> dict:
    lo, hi = brier_interval(p, y, match_ids)
    return {
        "balls": int(len(p)),
        "matches": int(pd.Series(match_ids).nunique()),
        "brier": brier(p, y),
        "brier_lo": lo,
        "brier_hi": hi,
        "log_loss": log_loss(p, y),
        "ece": ece(p, y),
    }
