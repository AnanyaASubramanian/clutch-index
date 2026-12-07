"""Leverage: how much a ball *could* swing the match, before it is bowled.

WPA measures what actually happened on a ball. Leverage measures the stakes going in:

    expected swing = sum over outcomes k of  P(k) x |WP after k - WP before|

where the outcomes are every kind of delivery seen in the data (dot, single, four, six,
wicket, wide, no-ball, ...). P(k) is how often each one happens in that innings at that
stage (early / middle / death, by balls remaining). A leverage of 1.0 is an average
ball; 3.0 means three times the usual stakes.

The swing for each outcome comes from the same win-probability model as WPA, applied
to the hypothetical state after that outcome, with finished states (target reached,
all out, overs up) handled exactly as for real balls.

The outcome mix and the 1.0 baseline both come from IPL balls, like the model, so a
World Cup or Asia Cup ball's leverage is on the same scale as an IPL ball's.
"""

from __future__ import annotations

import logging

import duckdb
import numpy as np
import pandas as pd

from clutch.competitions import TRAINING_COMPETITION
from clutch.model.wp import WinProbability

log = logging.getLogger(__name__)

# Stages of an innings by legal balls remaining, so shortened matches line up by how
# much of the innings is left rather than by over number.
PHASE_SQL = """
    case when balls_remaining_before > 84 then 'early'
         when balls_remaining_before > 30 then 'middle'
         else 'death' end
"""
CHUNK = 150_000
REFERENCE_COMPETITION = TRAINING_COMPETITION


def outcome_distribution(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """P(outcome) per innings and phase: runs (6+ capped at 6), legal or not, wicket or not."""
    return con.execute(f"""
        with o as (
            select innings_no, {PHASE_SQL} as phase,
                   least(runs_total, 6)  as runs,
                   is_legal,
                   wickets_on_ball > 0   as wicket,
                   count(*)              as n
            from balls
            where in_wp_scope and competition = '{REFERENCE_COMPETITION}'
            group by all
        )
        select *, n / sum(n) over (partition by innings_no, phase) as p
        from o
        order by innings_no, phase, n desc
    """).df()


def load_states(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    return con.execute(f"""
        select s.*, w.wp_before, {PHASE_SQL} as phase
        from wp_states s
        join ball_wp w using (match_id, innings_no, ball_seq)
        join balls b using (match_id, innings_no, ball_seq)
        order by s.match_id, s.innings_no, s.ball_seq
    """).df()


def hypothetical_after(states: pd.DataFrame, runs, legal, wicket) -> pd.DataFrame:
    """The state after one hypothetical delivery, in the shape WinProbability expects."""
    h = states.copy()
    h["score_after"] = h.score_before + runs
    h["wickets_after"] = np.minimum(h.wickets_before + wicket, 10)
    h["legal_balls_after"] = h.legal_balls_before + legal
    overs_up = h.legal_balls_after >= h.scheduled_balls
    all_out = h.wickets_after >= 10
    chase = h.innings_no == 2
    won = chase & (h.score_after >= h.target_runs)
    h["is_last_ball"] = overs_up | all_out | won
    tie = chase & ~won & h.is_last_ball & (h.score_after == h.target_runs - 1)
    h["label"] = np.where(won, 1.0, np.where(tie, 0.5, 0.0))
    h["dl_affected"] = False  # a hypothetical ball never ends a match by rain
    return h


def expected_swing(model: WinProbability, states: pd.DataFrame, dist: pd.DataFrame) -> np.ndarray:
    """Probability-weighted average |WP after - WP before| for each state."""
    out = np.zeros(len(states))
    for (innings_no, phase), outcomes in dist.groupby(["innings_no", "phase"]):
        rows = np.flatnonzero(
            (states.innings_no.to_numpy() == innings_no) & (states.phase.to_numpy() == phase)
        )
        if not len(rows):
            continue
        for start in range(0, len(rows), CHUNK):
            idx = rows[start : start + CHUNK]
            block = states.iloc[idx]
            before = block.wp_before.to_numpy()
            acc = np.zeros(len(idx))
            for o in outcomes.itertuples():
                after = model.after(
                    hypothetical_after(block, o.runs, int(o.is_legal), int(o.wicket))
                )
                acc += o.p * np.abs(after - before)
            out[idx] = acc
        log.info("  leverage: innings %d, %s (%d balls)", innings_no, phase, len(rows))
    return out


def build_leverage(con: duckdb.DuckDBPyConnection, model: WinProbability) -> pd.DataFrame:
    """Write ball_leverage (match_id, innings_no, ball_seq, expected_swing, leverage)."""
    states = load_states(con)
    dist = outcome_distribution(con)
    swing = expected_swing(model, states, dist)
    baseline = swing[(states.competition == REFERENCE_COMPETITION).to_numpy()].mean()
    out = pd.DataFrame(
        {
            "match_id": states.match_id,
            "innings_no": states.innings_no,
            "ball_seq": states.ball_seq,
            "expected_swing": swing,
            "leverage": swing / baseline,
        }
    )
    con.register("ball_leverage_df", out)
    con.execute("create or replace table ball_leverage as select * from ball_leverage_df")
    con.unregister("ball_leverage_df")
    return out
