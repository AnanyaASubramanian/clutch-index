"""Win probability before and after every ball, with finished states handled exactly."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from clutch.model.calibration import ChasePhaseCalibration
from clutch.model.chase import ChaseModel
from clutch.model.features import chase_states_after, chase_states_before
from clutch.model.first_innings import ProjectedScoreModel, chase_start_wp


@dataclass
class WinProbability:
    chase: ChaseModel
    first: ProjectedScoreModel
    calibration: ChasePhaseCalibration | None = None

    def chase_wp(self, states: pd.DataFrame) -> np.ndarray:
        """Chase win probability, phase-calibrated when a calibration is attached.

        Both innings go through this, so the last ball of the first innings and the first
        ball of the chase always agree."""
        p = self.chase.predict_states(states)
        if self.calibration is not None:
            p = self.calibration.apply(
                p, states.balls_remaining.to_numpy(), states.balls_bowled.to_numpy()
            )
        # With scores level the chasing side can do no worse than a tie (0.5). The model
        # only breaks this on the last ball with one wicket left (it said 31%), which
        # handed a dot ball a fake +19-point swing up to the tie.
        level = states.runs_needed.to_numpy() <= 1
        return np.where(level, np.maximum(p, 0.5), p)

    def first_innings_after(self, df: pd.DataFrame) -> np.ndarray:
        after = self.first.predict(df, "after", self.chase_wp)
        # After the last ball the total is known: the batting side's chance is exactly
        # 1 minus the chasing side's chance at the start of the chase.
        last = df.is_last_ball.to_numpy()
        if last.any():
            end = df[last]
            after[last] = 1.0 - chase_start_wp(
                self.chase_wp,
                end.score_after.to_numpy(),
                end.era_par.to_numpy(),
                end.scheduled_balls.to_numpy(),
                end.venue_factor.to_numpy() if "venue_factor" in end else 1.0,
            )
        return after

    def second_innings_after(self, df: pd.DataFrame) -> np.ndarray:
        after = self.chase_wp(chase_states_after(df))
        # After the last ball of a chase the result is known (1 win, 0 loss, 0.5 tie),
        # unless rain ended the chase early: then the result came from a rain-rule
        # calculation, not from that ball, so its model value is kept.
        unfinished = (
            (df.target_runs - df.score_after > 0)
            & (df.scheduled_balls - df.legal_balls_after > 0)
            & (df.wickets_after < 10)
        )
        decided = (df.is_last_ball & ~(df.dl_affected & unfinished)).to_numpy()
        after[decided] = df.label.to_numpy()[decided]
        return after

    def first_innings(self, df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        return self.first.predict(df, "before", self.chase_wp), self.first_innings_after(df)

    def second_innings(self, df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        return self.chase_wp(chase_states_before(df)), self.second_innings_after(df)

    def after(self, df: pd.DataFrame) -> np.ndarray:
        """Win probability after each row's ball only (used for hypothetical outcomes)."""
        out = np.empty(len(df))
        for innings_no, fn in ((1, self.first_innings_after), (2, self.second_innings_after)):
            mask = (df.innings_no == innings_no).to_numpy()
            if mask.any():
                out[mask] = fn(df[mask])
        return out

    def predict(self, df: pd.DataFrame) -> pd.DataFrame:
        """wp_before / wp_after for the batting team, aligned with ``df``'s index."""
        out = pd.DataFrame(index=df.index, columns=["wp_before", "wp_after"], dtype=float)
        for innings_no, fn in ((1, self.first_innings), (2, self.second_innings)):
            mask = df.innings_no == innings_no
            if mask.any():
                b, a = fn(df[mask])
                out.loc[mask, "wp_before"] = b
                out.loc[mask, "wp_after"] = a
        return out
