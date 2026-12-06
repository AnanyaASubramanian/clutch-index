"""Chase phase calibration.

A single logistic curve has to fit both the start of a chase and its final balls, and
out of season it is slightly off at both ends:

* start of the chase: about 3 points too generous to the chasing side, and every
  first-innings probability inherits this, because the first-innings model asks "how
  likely is a chase of this target to succeed?"
* last two overs: too confident. When it says 89%, chasing sides win about 80%. Wides,
  no-balls, free hits and all-out hitting make the end more chaotic than the score,
  balls and wickets suggest.

This layer corrects both ends on the logit scale:

    logit(p') = (1 + c_end*e + c_start*s) * logit(p) + a_end*e + a_start*s

    s = ramp from 1 (first ball of the chase) to 0 (after START_RAMP_BALLS)
    e = ramp from 0 (END_RAMP_BALLS left) to 1 (last ball)

In the middle of a chase both ramps are 0 and the model is unchanged. Because the ramps
change gradually rather than switching on at one ball, the correction never creates a
jump in win probability, which would otherwise show up as a fake WPA swing. It is fit
on out-of-season predictions, so it learns how the model errs on matches it hasn't seen.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logit

from clutch.model.evaluate import log_loss

START_RAMP_BALLS = 36
END_RAMP_BALLS = 12


@dataclass
class ChasePhaseCalibration:
    a_start: float = 0.0
    c_start: float = 0.0
    a_end: float = 0.0
    c_end: float = 0.0

    @staticmethod
    def ramps(balls_remaining: np.ndarray, balls_bowled: np.ndarray) -> tuple[np.ndarray, ...]:
        b_left = np.asarray(balls_remaining, dtype=float)
        b_done = np.asarray(balls_bowled, dtype=float)
        start = np.clip(1 - b_done / START_RAMP_BALLS, 0.0, 1.0)
        end = np.clip((END_RAMP_BALLS - b_left) / END_RAMP_BALLS, 0.0, 1.0)
        return start, end

    def apply(
        self, p: np.ndarray, balls_remaining: np.ndarray, balls_bowled: np.ndarray
    ) -> np.ndarray:
        s, e = self.ramps(balls_remaining, balls_bowled)
        z = logit(np.clip(np.asarray(p, dtype=float), 1e-6, 1 - 1e-6))
        slope = 1 + self.c_start * s + self.c_end * e
        return expit(slope * z + self.a_start * s + self.a_end * e)

    def fit(
        self, p: np.ndarray, balls_remaining: np.ndarray, balls_bowled: np.ndarray, y: np.ndarray
    ) -> ChasePhaseCalibration:
        def loss(theta):
            candidate = ChasePhaseCalibration(*theta)
            return log_loss(candidate.apply(p, balls_remaining, balls_bowled), y)

        theta = minimize(
            loss,
            np.zeros(4),
            method="Nelder-Mead",
            options={"xatol": 1e-4, "fatol": 1e-7, "maxiter": 4000},
        ).x
        self.a_start, self.c_start, self.a_end, self.c_end = (float(t) for t in theta)
        return self
