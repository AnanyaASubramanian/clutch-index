"""Turn game states into model features.

States come in as plain arrays so the same code serves training rows, single balls, and
the grid of 'what if the target were T' states the first-innings model needs.

Era adjustment
--------------
Scoring has risen sharply: the average IPL first-innings total went from about 160 in
the early 2010s to about 195 by 2026. Needing 12 an over was nearly hopeless in 2012
but is routine now. Tree models can't extrapolate to eras they haven't seen, so rather
than passing the era in as its own column, every run-based feature is re-expressed in
*era-adjusted runs*, like adjusting prices for inflation:

    adjusted runs = runs x REFERENCE_PAR / era_par

With par 200, needing 60 off 30 becomes 48 adjusted runs. The features then mean the
same thing in every season. Models built with ``use_era=False`` skip the adjustment.

Venue par
---------
Grounds differ too. ``venue_factor`` (sql/08_pitch.sql) is how freely runs came at the
ground in its recent matches, relative to their era: 1.05 means 5% more runs than an
average ground, from matches before the day being predicted, shrunk toward 1 for grounds
with little history. Models built with ``use_venue=True`` add it as one more input:

* chase: ``venue_runs``, the extra (era-adjusted) runs par expects from the balls left
  at this ground, (factor - 1) x 160 x balls left / 120. It fades to nothing on the last
  ball, and a flatter pitch can only help the chasing side (monotonic +1).
* first innings: ``venue_log`` = log(factor) in the runs-per-ball forecast, so a flatter
  pitch raises the runs still to come (monotonic +1).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

BALLS_PER_OVER = 6
REFERENCE_PAR = 160.0
RUN_COLUMNS = ("runs_needed", "required_rate", "score")
# The run rate so far is blended with par over this many balls, so one early boundary
# (a four off the first ball is "24 an over") doesn't swing it.
RATE_PRIOR_BALLS = 12.0


@dataclass(frozen=True)
class FeatureSpec:
    names: tuple[str, ...]
    monotonic: tuple[int, ...]  # +1 increasing, -1 decreasing, 0 unconstrained


# Chase: P(chasing team wins).
#   more runs needed     -> lower    more balls left       -> higher
#   more wickets in hand -> higher   higher required rate  -> lower
CHASE = FeatureSpec(
    names=("runs_needed", "balls_remaining", "wickets_in_hand", "required_rate", "current_rate"),
    monotonic=(-1, +1, +1, -1, 0),
)

# The same, with the venue's par (see "Venue par" above): a flatter pitch helps the chase.
CHASE_VENUE = FeatureSpec(
    names=(*CHASE.names, "venue_runs"),
    monotonic=(*CHASE.monotonic, +1),
)

# Extra shape terms for the logistic chase model, so a linear model can bend where the
# chase gets nonlinear: the last few balls, big targets, and the tail. Losing the 9th
# wicket hurts far more than losing the 3rd; without the log-wickets term the model was
# 1-3 points too generous to chases with 1-3 wickets left. (Interactions of log wickets
# with runs and balls fit slightly better but made a wicket *raise* the chasing side's
# chances in some easy chases, so they are left out.)
CURVATURE_TERMS = (
    "log_balls",
    "log_runs",
    "resources",
    "log_runs_x_log_balls",
    "log_wickets",
)


def with_curvature(X: pd.DataFrame) -> pd.DataFrame:
    """Add shape terms to an (already era-adjusted) chase feature matrix."""
    X = X.copy()
    X["log_balls"] = np.log(X.balls_remaining)
    X["log_runs"] = np.log1p(X.runs_needed.clip(lower=0))
    # Batting resources left: wickets in hand x share of the innings remaining.
    X["resources"] = X.wickets_in_hand * X.balls_remaining / 120
    X["log_runs_x_log_balls"] = X.log_runs * X.log_balls
    # A live chase always has at least one wicket in hand.
    X["log_wickets"] = np.log(X.wickets_in_hand.clip(lower=1))
    return X


# First innings: (era-adjusted) runs still to come.
FIRST_INNINGS = FeatureSpec(
    names=("balls_remaining", "wickets_in_hand", "current_rate"),
    monotonic=(+1, +1, 0),
)

FIRST_INNINGS_VENUE = FeatureSpec(
    names=(*FIRST_INNINGS.names, "venue_log"),
    monotonic=(*FIRST_INNINGS.monotonic, +1),
)

# Size of the first-innings forecast error (how uncertain the projection is).
FIRST_INNINGS_SPREAD = FeatureSpec(names=("balls_remaining", "wickets_in_hand"), monotonic=(0, 0))


def era_scale(era_par, use_era: bool) -> np.ndarray:
    """Multiplier from real runs to era-adjusted runs (1.0 when the era is ignored)."""
    era_par = np.asarray(era_par, dtype=float)
    return REFERENCE_PAR / era_par if use_era else np.ones_like(era_par)


def model_matrix(states: pd.DataFrame, spec: FeatureSpec, use_era: bool) -> pd.DataFrame:
    """Select a model's columns, era-adjusting the run-based ones."""
    X = states.copy()
    scale = era_scale(X.era_par, use_era)
    for col in RUN_COLUMNS:
        if col in X:
            X[col] = X[col] * scale
    # Smoothed run rate (era-adjusted runs per over): actual scoring blended with par.
    par_per_ball = REFERENCE_PAR / 120.0 if use_era else X.era_par / 120.0
    X["current_rate"] = (
        (X.score + par_per_ball * RATE_PRIOR_BALLS)
        / (X.balls_bowled + RATE_PRIOR_BALLS)
        * BALLS_PER_OVER
    )
    factor = X.venue_factor.to_numpy(float)
    if "venue_runs" in spec.names:
        par = REFERENCE_PAR if use_era else X.era_par.to_numpy(float)
        X["venue_runs"] = (factor - 1.0) * par * X.balls_remaining.to_numpy(float) / 120.0
    if "venue_log" in spec.names:
        X["venue_log"] = np.log(factor)
    return X[list(spec.names)]


def chase_frame(
    runs_needed,
    balls_remaining,
    wickets_in_hand,
    score,
    legal_balls_bowled,
    era_par,
    venue_factor=1.0,
) -> pd.DataFrame:
    # A delivery is being bowled, so at least one ball remains (umpires occasionally
    # miscount an over, which would otherwise give zero or negative balls left).
    balls = np.maximum(np.asarray(balls_remaining, dtype=float), 1.0)
    runs = np.asarray(runs_needed, dtype=float)
    return pd.DataFrame(
        {
            "runs_needed": runs,
            "balls_remaining": balls,
            "wickets_in_hand": np.asarray(wickets_in_hand, dtype=float),
            "required_rate": runs * BALLS_PER_OVER / balls,
            "score": np.asarray(score, dtype=float),
            "balls_bowled": np.asarray(legal_balls_bowled, dtype=float),
            "era_par": np.asarray(era_par, dtype=float),
            "venue_factor": np.broadcast_to(np.asarray(venue_factor, dtype=float), runs.shape),
        }
    )


def first_innings_frame(
    balls_remaining, wickets_in_hand, score, legal_balls_bowled, era_par, venue_factor=1.0
) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "balls_remaining": np.maximum(np.asarray(balls_remaining, dtype=float), 0.0),
            "wickets_in_hand": np.asarray(wickets_in_hand, dtype=float),
            "score": np.asarray(score, dtype=float),
            "balls_bowled": np.asarray(legal_balls_bowled, dtype=float),
            "era_par": np.asarray(era_par, dtype=float),
            "venue_factor": np.broadcast_to(
                np.asarray(venue_factor, dtype=float), np.shape(balls_remaining)
            ),
        }
    )


def venue_of(df: pd.DataFrame):
    """The venue factor of each state (1.0, an average ground, if the frame has none)."""
    return df.venue_factor if "venue_factor" in df else 1.0


def chase_states_before(df: pd.DataFrame) -> pd.DataFrame:
    return chase_frame(
        df.target_runs - df.score_before,
        df.scheduled_balls - df.legal_balls_before,
        10 - df.wickets_before,
        df.score_before,
        df.legal_balls_before,
        df.era_par,
        venue_of(df),
    )


def chase_states_after(df: pd.DataFrame) -> pd.DataFrame:
    return chase_frame(
        df.target_runs - df.score_after,
        df.scheduled_balls - df.legal_balls_after,
        10 - df.wickets_after,
        df.score_after,
        df.legal_balls_after,
        df.era_par,
        venue_of(df),
    )


def first_innings_states(df: pd.DataFrame, when: str = "before") -> pd.DataFrame:
    return first_innings_frame(
        df.scheduled_balls - df[f"legal_balls_{when}"],
        10 - df[f"wickets_{when}"],
        df[f"score_{when}"],
        df[f"legal_balls_{when}"],
        df.era_par,
        venue_of(df),
    )


def expand_ties(X: pd.DataFrame, y: np.ndarray) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Classifiers need 0/1 labels. A tied match (label 0.5) becomes two half-weight rows,
    one win and one loss, which gives the same expected loss as a 0.5 label."""
    y = np.asarray(y, dtype=float)
    tie = y == 0.5
    if not tie.any():
        return X, y.astype(int), np.ones(len(y))
    X2 = pd.concat([X[~tie], X[tie], X[tie]], ignore_index=True)
    y2 = np.concatenate([y[~tie], np.ones(tie.sum()), np.zeros(tie.sum())]).astype(int)
    w2 = np.concatenate([np.ones((~tie).sum()), np.full(2 * tie.sum(), 0.5)])
    return X2, y2, w2
