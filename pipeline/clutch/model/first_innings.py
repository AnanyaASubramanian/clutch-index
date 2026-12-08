"""First-innings win probability.

The first innings has no target yet, so "how likely is the batting side to win?" depends
on two unknowns: what they will finish on, and how hard that total will be to chase.

ProjectedScoreModel answers them in that order:
  1. Forecast the runs still to come: a central estimate plus a spread, from balls
     left, wickets in hand, scoring rate so far and the era. Both are smooth
     scoring-rate models (see RateModel), so a dot ball always lowers the forecast.
  2. Turn that forecast into a range of plausible final totals (41 evenly spaced
     quantiles of the forecast distribution, whose shape changes smoothly with the
     balls left).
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
from sklearn.linear_model import LogisticRegression, PoissonRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from clutch.model.chase import ChaseModel
from clutch.model.features import (
    FIRST_INNINGS,
    FIRST_INNINGS_SPREAD,
    FIRST_INNINGS_VENUE,
    FeatureSpec,
    chase_frame,
    era_scale,
    expand_ties,
    first_innings_states,
    model_matrix,
)

MAX_TOTAL = 400
# Forecast errors are shaped differently early and late in an innings. Their quantiles
# are estimated within these balls-remaining ranges, then interpolated between the
# ranges' average balls remaining, so the shape never jumps from one ball to the next.
BALL_EDGES = np.array([0, 12, 24, 42, 66, 90, 400])


ChasePredictor = Callable[[pd.DataFrame], np.ndarray]


def chase_start_wp(
    predict_states: ChasePredictor,
    finals: np.ndarray,
    era_par: np.ndarray,
    chase_balls: np.ndarray,
    venue_factor: np.ndarray | float = 1.0,
) -> np.ndarray:
    """P(chasing side wins) at the start of a chase of ``final + 1``.

    ``predict_states`` maps chase states to win probabilities: the chase model, or the
    calibrated chase model inside WinProbability.

    ``finals`` has shape (n,) or (n, k): one or several possible first-innings totals per
    row. Evaluates the chase model once on a grid of totals 0..MAX_TOTAL for each
    distinct (era, chase length, venue) and interpolates, instead of calling it n*k times.
    """
    finals = np.asarray(finals, dtype=float)
    squeeze = finals.ndim == 1
    if squeeze:
        finals = finals[:, None]

    era_par = np.asarray(era_par, float)
    venue = np.broadcast_to(np.asarray(venue_factor, float), era_par.shape)
    keys = np.column_stack([era_par, np.asarray(chase_balls, float), venue])
    uniq, inverse = np.unique(keys, axis=0, return_inverse=True)
    totals = np.arange(MAX_TOTAL + 1, dtype=float)
    era_grid = np.repeat(uniq[:, 0], len(totals))
    balls_grid = np.repeat(uniq[:, 1], len(totals))
    venue_grid = np.repeat(uniq[:, 2], len(totals))
    target_grid = np.tile(totals + 1, len(uniq))
    states = chase_frame(
        target_grid,
        balls_grid,
        np.full(len(target_grid), 10.0),
        np.zeros(len(target_grid)),
        np.zeros(len(target_grid)),
        era_grid,
        venue_grid,
    )
    grid = predict_states(states).reshape(len(uniq), len(totals))

    f = np.clip(finals, 0, MAX_TOTAL)
    lo = np.floor(f).astype(int)
    hi = np.minimum(lo + 1, MAX_TOTAL)
    frac = f - lo
    rows = inverse.reshape(-1)[:, None]
    wp = grid[rows, lo] * (1 - frac) + grid[rows, hi] * frac
    return wp[:, 0] if squeeze else wp


def rate_terms(X: pd.DataFrame) -> np.ndarray:
    """Smooth terms in balls left, wickets in hand and (if present) the run rate so far
    and the venue's log par factor."""
    log_balls = np.log(X.balls_remaining.to_numpy(float).clip(min=1))
    wickets = X.wickets_in_hand.to_numpy(float)
    log_wickets = np.log1p(wickets)
    rate = X.current_rate.to_numpy(float) if "current_rate" in X else np.zeros(len(X))
    venue = [X.venue_log.to_numpy(float)] if "venue_log" in X else []
    return np.column_stack(
        [
            *venue,
            log_balls,
            wickets,
            wickets**2,
            log_wickets,
            log_balls * wickets,
            log_balls * log_wickets,
            rate,
            rate * log_balls,
            rate * wickets,
        ]
    )


class RateModel:
    """Runs still to come = balls left x expected runs per ball.

    Runs per ball is a Poisson regression (log link) on a handful of smooth terms.
    Compared with gradient-boosted trees, which forecast in steps, this
    changes gradually from ball to ball. With trees, a ball that crossed a step could
    move win probability by more than the ball itself did, and in the first innings
    about 1 dot ball in 7 *raised* the batting side's chances.

    With monotone_wickets=True, the forecast never rises when a wicket falls: the
    prediction for w wickets in hand is the highest prediction at w or fewer. Without
    this the polynomial in wickets bent the wrong way at 10 in hand, so after a fast
    start, losing the first wicket *raised* the forecast (and win probability) slightly.
    """

    def __init__(self, monotone_wickets: bool = False) -> None:
        self.monotone_wickets = monotone_wickets

    def fit(self, X: pd.DataFrame, y: np.ndarray) -> RateModel:
        balls = X.balls_remaining.to_numpy(float).clip(min=1)
        T = rate_terms(X)
        self.center, self.scale = T.mean(axis=0), T.std(axis=0) + 1e-9
        self.model = PoissonRegressor(alpha=1e-6, max_iter=3000)
        self.model.fit((T - self.center) / self.scale, np.asarray(y) / balls, sample_weight=balls)
        return self

    def _predict(self, X: pd.DataFrame) -> np.ndarray:
        balls = X.balls_remaining.to_numpy(float).clip(min=1)
        return self.model.predict((rate_terms(X) - self.center) / self.scale) * balls

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        if not self.monotone_wickets:
            return self._predict(X)
        wickets = X.wickets_in_hand.to_numpy(float)
        best = np.full(len(X), -np.inf)
        for k in range(int(wickets.max(initial=0)) + 1):
            best = np.maximum(best, self._predict(X.assign(wickets_in_hand=np.minimum(wickets, k))))
        return best


@dataclass
class ProjectedScoreModel:
    chase: ChaseModel
    use_era: bool = True
    n_quantiles: int = 41
    use_venue: bool = True

    def __post_init__(self) -> None:
        self.spec = FIRST_INNINGS_VENUE if self.use_venue else FIRST_INNINGS
        self.spread_spec = FIRST_INNINGS_SPREAD
        self.mean_model = RateModel(monotone_wickets=True)
        self.spread_model = RateModel()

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
        balls = X.balls_remaining.to_numpy(float)
        probs = (np.arange(self.n_quantiles) + 0.5) / self.n_quantiles
        ranges = [
            (balls > lo) & (balls <= hi)
            for lo, hi in zip(BALL_EDGES[:-1], BALL_EDGES[1:], strict=True)
        ]
        ranges = [r for r in ranges if r.any()]
        self.z_balls = np.array([balls[r].mean() for r in ranges])
        self.z_quantiles = np.vstack([np.quantile(z[r], probs) for r in ranges])
        return self

    def z_at(self, balls_remaining: np.ndarray) -> np.ndarray:
        """(n, n_quantiles) forecast-error quantiles, interpolated by balls remaining."""
        return np.column_stack(
            [np.interp(balls_remaining, self.z_balls, q) for q in self.z_quantiles.T]
        )

    def projected_totals(self, df: pd.DataFrame, when: str = "before") -> np.ndarray:
        """(n, n_quantiles) array of plausible final totals for each state."""
        X = first_innings_states(df, when)
        mean, scale = self._mean_and_scale(X)
        z = self.z_at(X.balls_remaining.to_numpy(float))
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
            np.asarray(first_innings_states(df, when).venue_factor, float),
        )
        return 1.0 - chase_wp.mean(axis=1)

    def venue_coefficient(self) -> float | None:
        """The forecast's weight on log venue factor, per unit (runs scale as factor^b)."""
        if not self.use_venue:
            return None
        return float(self.mean_model.model.coef_[0] / self.mean_model.scale[0])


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
