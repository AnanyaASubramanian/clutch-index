"""Second-innings (chase) win probability."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from clutch.model.features import (
    CHASE,
    CHASE_VENUE,
    RATE_PRIOR_BALLS,
    chase_states_before,
    expand_ties,
    model_matrix,
    with_curvature,
)

GBM_PARAMS = {
    "learning_rate": 0.05,
    "max_iter": 400,
    "max_leaf_nodes": 31,
    "min_samples_leaf": 200,
    "l2_regularization": 1.0,
}


@dataclass
class ChaseModel:
    """P(chasing team wins | state before a ball).

    kind='logistic'         baseline: logistic regression on the five state features
    kind='logistic_curved'  production: adds shape terms (log balls, log runs,
                            resources, and their interaction) so the model can bend
    kind='gbm'              gradient-boosted trees with monotonic constraints, so they
                            can learn curves without ever claiming, say, that needing
                            more runs makes a chase easier

    All three use era-adjusted runs unless use_era=False, and the venue's par unless
    use_venue=False (see features.py).
    """

    kind: str = "logistic_curved"
    use_era: bool = True
    params: dict = field(default_factory=dict)
    use_venue: bool = True

    def __post_init__(self) -> None:
        self.spec = CHASE_VENUE if self.use_venue else CHASE
        if self.kind in ("logistic", "logistic_curved"):
            self.model = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000))
        elif self.kind == "gbm":
            self.model = HistGradientBoostingClassifier(
                **{**GBM_PARAMS, **self.params},
                monotonic_cst=list(self.spec.monotonic),
                early_stopping=False,
                random_state=0,
            )
        else:
            raise ValueError(f"unknown kind {self.kind!r}")

    def _x(self, states: pd.DataFrame) -> pd.DataFrame:
        X = model_matrix(states, self.spec, self.use_era)
        if self.kind != "logistic_curved":
            return X
        X = with_curvature(X)
        # Early in a chase the run rate is mostly its par prior, and real chases usually
        # start slower than par. Without a term for this the first ball of a chase is about
        # 3.4 points too kind to the chasing side, and since every first-innings
        # probability is anchored to it, the error spreads to the first innings.
        # The term fades smoothly as the prior does. (An on/off "not started" switch
        # fixed the bias but flipped after ball one, handing every chase's first ball
        # a fake WPA gain even when it was a dot.)
        X["chase_early"] = np.exp(-states.balls_bowled.to_numpy() / RATE_PRIOR_BALLS)
        return X

    def fit(self, df: pd.DataFrame) -> ChaseModel:
        X, y, w = expand_ties(chase_states_before(df), df.label.to_numpy())
        if self.kind != "gbm":
            self.model.fit(self._x(X), y, logisticregression__sample_weight=w)
        else:
            self.model.fit(self._x(X), y, sample_weight=w)
        return self

    def venue_coefficient(self) -> float | None:
        """The logistic model's weight on venue_runs, per era-adjusted run, or None.

        Must be positive: a flatter pitch can only help the chasing side."""
        if self.kind == "gbm" or not self.use_venue:
            return None
        scaler, lr = self.model[0], self.model[-1]
        i = self.spec.names.index("venue_runs")  # spec columns come first in _x
        return float(lr.coef_[0][i] / scaler.scale_[i])

    def predict_states(self, X: pd.DataFrame) -> np.ndarray:
        """P(win) for live states. Callers handle finished chases (see wp.py)."""
        return self.model.predict_proba(self._x(X))[:, 1]

    def predict(self, df: pd.DataFrame) -> np.ndarray:
        return self.predict_states(chase_states_before(df))
