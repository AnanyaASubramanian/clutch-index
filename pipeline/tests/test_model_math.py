"""Unit tests for win-probability building blocks (no trained model needed)."""

import numpy as np
import pandas as pd
import pytest
from scipy.special import expit

from clutch.model.calibration import END_RAMP_BALLS, START_RAMP_BALLS, ChasePhaseCalibration
from clutch.model.evaluate import brier, brier_interval, ece, log_loss
from clutch.model.features import (
    CHASE,
    REFERENCE_PAR,
    chase_frame,
    expand_ties,
    model_matrix,
)
from clutch.model.first_innings import chase_start_wp


def _chase(runs, balls, wkts=10, score=0, bowled=0, era=REFERENCE_PAR):
    n = np.size(runs)
    return chase_frame(
        np.atleast_1d(runs),
        np.full(n, balls),
        np.full(n, wkts),
        np.full(n, score),
        np.full(n, bowled),
        np.full(n, era),
    )


def test_era_adjustment_rescales_runs_to_reference_par():
    states = _chase(runs=60, balls=30, era=200.0)
    adjusted = model_matrix(states, CHASE, use_era=True)
    raw = model_matrix(states, CHASE, use_era=False)
    assert adjusted.runs_needed.iloc[0] == pytest.approx(60 * REFERENCE_PAR / 200)
    assert adjusted.required_rate.iloc[0] == pytest.approx(12 * REFERENCE_PAR / 200)
    assert raw.runs_needed.iloc[0] == 60


def test_run_rate_before_first_ball_is_par_and_is_smoothed_early():
    before = model_matrix(_chase(runs=150, balls=120, bowled=0), CHASE, use_era=True)
    assert before.current_rate.iloc[0] == pytest.approx(REFERENCE_PAR / 20)
    # A four off the first ball moves the smoothed rate a little, not to 24 an over.
    after_four = model_matrix(_chase(runs=146, balls=119, score=4, bowled=1), CHASE, True)
    assert 8 < after_four.current_rate.iloc[0] < 10


def test_balls_remaining_is_floored_at_one():
    assert _chase(runs=5, balls=0).balls_remaining.iloc[0] == 1


def test_ties_become_two_half_weight_rows():
    X = pd.DataFrame({"a": [1.0, 2.0, 3.0]})
    X2, y2, w2 = expand_ties(X, np.array([1.0, 0.5, 0.0]))
    assert len(X2) == 4
    assert sorted(zip(X2.a, y2, w2, strict=True)) == [
        (1.0, 1, 1.0),
        (2.0, 0, 0.5),
        (2.0, 1, 0.5),
        (3.0, 0, 1.0),
    ]


def test_chase_start_wp_interpolates_a_grid_of_targets():
    def predictor(states):  # a toy chase model: harder as the target rises
        return expit(-(states.runs_needed.to_numpy() - 160) / 20)

    era = np.array([160.0, 160.0])
    balls = np.array([120.0, 120.0])
    exact = chase_start_wp(predictor, np.array([150.0, 151.0]), era, balls)
    assert exact == pytest.approx(expit(-(np.array([151.0, 152.0]) - 160) / 20))
    halfway = chase_start_wp(predictor, np.array([150.5, 150.5]), era, balls)
    assert halfway == pytest.approx(exact.mean())
    matrix = chase_start_wp(predictor, np.array([[150.0, 151.0], [150.0, 151.0]]), era, balls)
    assert matrix.shape == (2, 2)


class TestPhaseCalibration:
    cal = ChasePhaseCalibration(a_start=0.2, c_start=-0.1, a_end=-0.1, c_end=-0.4)

    def test_mid_chase_is_unchanged(self):
        p = np.array([0.1, 0.5, 0.9])
        out = self.cal.apply(p, balls_remaining=np.full(3, 60), balls_bowled=np.full(3, 60))
        assert out == pytest.approx(p)

    def test_end_of_chase_is_softened(self):
        p = np.array([0.95])
        assert self.cal.apply(p, np.array([1]), np.array([119]))[0] < 0.95

    def test_correction_phases_in_without_jumps(self):
        # Walk a chase ball by ball at a constant model probability: the calibrated
        # value must change smoothly, so it can never create a fake WPA swing.
        bowled = np.arange(0, 120)
        out = self.cal.apply(np.full(120, 0.7), 120 - bowled, bowled)
        assert np.abs(np.diff(out)).max() < 0.01
        assert START_RAMP_BALLS < 120 - END_RAMP_BALLS  # the ramps never overlap

    def test_fit_recovers_overconfidence(self):
        rng = np.random.default_rng(0)
        n = 20000
        balls_left = rng.integers(1, END_RAMP_BALLS, n)
        true_p = rng.uniform(0.05, 0.95, n)
        y = rng.uniform(size=n) < true_p
        overconfident = expit(2.0 * np.log(true_p / (1 - true_p)))
        fitted = ChasePhaseCalibration().fit(overconfident, balls_left, 120 - balls_left, y)
        assert fitted.c_end < -0.3


def test_scoring_rules():
    y = np.array([1, 0, 1, 0])
    assert brier(np.full(4, 0.5), y) == pytest.approx(0.25)
    assert log_loss(np.full(4, 0.5), y) == pytest.approx(np.log(2))
    assert ece(np.array([0.9, 0.9, 0.1, 0.1]), np.array([1, 1, 0, 0])) == pytest.approx(0.1)


def test_bootstrap_interval_brackets_the_estimate():
    rng = np.random.default_rng(1)
    matches = np.repeat(np.arange(100), 20)
    p = rng.uniform(size=2000)
    y = (rng.uniform(size=100) < 0.5).astype(float)[matches]
    lo, hi = brier_interval(p, y, matches)
    assert lo < brier(p, y) < hi
