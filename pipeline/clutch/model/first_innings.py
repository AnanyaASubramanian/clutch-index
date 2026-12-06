"""First-innings win probability.

The first innings has no target yet, so "how likely is the batting side to win?" depends
on two unknowns: what they will finish on, and how hard that total will be to chase.

ProjectedScoreModel answers them in that order:
  1. Forecast the runs still to come: a central estimate plus a spread, from balls
     left, wickets in hand, scoring rate so far and the era.
  2. Turn that forecast into a range of plausible final totals (41 evenly spaced
     quantiles of the forecast distribution).
  3. For each total, ask the chase model how often a side starting a chase of
     total + 1 wins, and average.

Because step 3 reuses the chase model, the two innings fit together exactly. On the
last ball of the first innings the forecast collapses to the actual total, and the
batting side's win probability equals 1 minus the chasing side's win probability on
the first ball of the chase.

DirectFirstInningsModel is a simpler logistic regression on the same state, kept as a
baseline to measure the projected-score model against.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from clutch.model.chase import ChaseModel
from clutch.model.features import (
    FIRST_INNINGS,
    FIRST_INNINGS_SPREAD,
    FeatureSpec,
    chase_frame,
    era_scale,
    expand_ties,
    first_innings_states,
    model_matrix,
)

MAX_TOTAL = 400
# Forecast errors are shaped differently early and late in an innings, so their
# quantiles are estimated separately for these balls-remaining ranges.
BALL_BUCKETS = np.array([30, 80])

REGRESSOR_PARAMS = {
    "learning_rate": 0.05,
    "max_iter": 300,
    "max_leaf_nodes": 31,
    "min_samples_leaf": 200,
    "l2_regularization": 1.0,
    "early_stopping": False,
    "random_state": 0,
}


ChasePredictor = Callable[[pd.DataFrame], np.ndarray]


def chase_start_wp(
    predict_states: ChasePredictor, finals: np.ndarray, era_par: np.ndarray, chase_balls: np.ndarray
) -> np.ndarray:
    """P(chasing side wins) at the start of a chase of ``final + 1``.

    ``predict_states`` maps chase states to win probabilities: the chase model, or the
    calibrated chase model inside WinProbability.

    ``finals`` has shape (n,) or (n, k): one or several possible first-innings totals per
    row. Evaluates the chase model once on a grid of totals 0..MAX_TOTAL for each
    distinct (era, chase length) and interpolates, instead of calling it n*k times.
    """
    finals = np.asarray(finals, dtype=float)
    squeeze = finals.ndim == 1
    if squeeze:
        finals = finals[:, None]

    keys = np.column_stack([np.asarray(era_par, float), np.asarray(chase_balls, float)])
    uniq, inverse = np.unique(keys, axis=0, return_inverse=True)
    totals = np.arange(MAX_TOTAL + 1, dtype=float)
    era_grid = np.repeat(uniq[:, 0], len(totals))
    balls_grid = np.repeat(uniq[:, 1], len(totals))
    target_grid = np.tile(totals + 1, len(uniq))
    states = chase_frame(
        target_grid,
        balls_grid,
        np.full(len(target_grid), 10.0),
        np.zeros(len(target_grid)),
        np.zeros(len(target_grid)),
        era_grid,
    )
    grid = predict_states(states).reshape(len(uniq), len(totals))

    f = np.clip(finals, 0, MAX_TOTAL)
    lo = np.floor(f).astype(int)
    hi = np.minimum(lo + 1, MAX_TOTAL)
    frac = f - lo
    rows = inverse.reshape(-1)[:, None]
    wp = grid[rows, lo] * (1 - frac) + grid[rows, hi] * frac
    return wp[:, 0] if squeeze else wp


@dataclass
class ProjectedScoreModel:
    chase: ChaseModel
    use_era: bool = True
    n_quantiles: int = 41

    def __post_init__(self) -> None:
        self.spec = FIRST_INNINGS
        self.spread_spec = FIRST_INNINGS_SPREAD
        self.mean_model = HistGradientBoostingRegressor(
            **REGRESSOR_PARAMS, monotonic_cst=list(self.spec.monotonic)
        )
        self.spread_model = HistGradientBoostingRegressor(
            **REGRESSOR_PARAMS, monotonic_cst=list(self.spread_spec.monotonic)
        )

    # Both models work in era-adjusted runs (see features.py).
    def _mean_and_scale(self, X: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        mean = np.maximum(self.mean_model.predict(model_matrix(X, self.spec, self.use_era)), 0.0)
        scale = np.maximum(
            self.spread_model.predict(model_matrix(X, self.spread_spec, self.use_era)), 1.0
        )
        return mean, scale

    def fit(self, df: pd.DataFrame) -> ProjectedScoreModel:
        X = first_innings_states(df, "before")
        to_adjusted = era_scale(X.era_par, self.use_era)
        remaining = (df.inn1_runs - df.score_before).to_numpy(dtype=float) * to_adjusted
        self.mean_model.fit(model_matrix(X, self.spec, self.use_era), remaining)
        resid = remaining - self.mean_model.predict(model_matrix(X, self.spec, self.use_era))
        self.spread_model.fit(model_matrix(X, self.spread_spec, self.use_era), np.abs(resid))
        _, scale = self._mean_and_scale(X)
        z = resid / scale
        bucket = np.searchsorted(BALL_BUCKETS, X.balls_remaining.to_numpy(), side="left")
        probs = (np.arange(self.n_quantiles) + 0.5) / self.n_quantiles
        self.z_quantiles = np.vstack(
            [np.quantile(z[bucket == b], probs) for b in range(len(BALL_BUCKETS) + 1)]
        )
        return self

    def projected_totals(self, df: pd.DataFrame, when: str = "before") -> np.ndarray:
        """(n, n_quantiles) array of plausible final totals for each state."""
        X = first_innings_states(df, when)
        mean, scale = self._mean_and_scale(X)
        bucket = np.searchsorted(BALL_BUCKETS, X.balls_remaining.to_numpy(), side="left")
        z = self.z_quantiles[bucket]
        to_real = 1.0 / era_scale(X.era_par, self.use_era)
        still_to_come = np.maximum(mean[:, None] + scale[:, None] * z, 0.0) * to_real[:, None]
        return df[f"score_{when}"].to_numpy(dtype=float)[:, None] + still_to_come

    def predict(
        self, df: pd.DataFrame, when: str = "before", predict_states: ChasePredictor | None = None
    ) -> np.ndarray:
        totals = self.projected_totals(df, when)
        chase_wp = chase_start_wp(
            predict_states or self.chase.predict_states,
            totals,
            df.era_par.to_numpy(),
            df.scheduled_balls.to_numpy(),
        )
        return 1.0 - chase_wp.mean(axis=1)


@dataclass
class DirectFirstInningsModel:
    """Baseline: logistic regression straight from first-innings state to the result."""

    use_era: bool = True

    SPEC = FeatureSpec(
        ("score", "balls_remaining", "wickets_in_hand", "current_rate"), (0, 0, 0, 0)
    )

    def _x(self, df: pd.DataFrame, when: str = "before") -> pd.DataFrame:
        return model_matrix(first_innings_states(df, when), self.SPEC, self.use_era)

    def fit(self, df: pd.DataFrame) -> DirectFirstInningsModel:
        X, y, w = expand_ties(self._x(df), df.label.to_numpy())
        self.model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
        self.model.fit(X, y, logisticregression__sample_weight=w)
        return self

    def predict(self, df: pd.DataFrame, when: str = "before") -> np.ndarray:
        return self.model.predict_proba(self._x(df, when))[:, 1]
