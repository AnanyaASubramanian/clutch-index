"""Checks against the real Cricsheet IPL build. Skipped until `make data` has been run."""

import duckdb
import pytest

from clutch import config

pytestmark = pytest.mark.skipif(not config.DB_PATH.exists(), reason="run `make data` first")


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect(str(config.DB_PATH), read_only=True)
    yield c
    c.close()


def test_every_match_is_stage_classified(con):
    assert con.execute("select count(*) from report_unclassified_matches").fetchone()[0] == 0


def test_ipl_playoff_counts_per_season(con):
    rows = dict(
        con.execute("""
        select season, count(*) from matches
        where competition = 'IPL' and stage = 'playoff' group by 1
    """).fetchall()
    )
    assert rows[2008] == rows[2009] == rows[2010] == 3  # 2 semi-finals + final
    assert all(rows[s] == 4 for s in range(2011, 2026))  # Q1, Eliminator, Q2, Final


def test_2023_final_chase_uses_revised_target_after_rain(con):
    rows = con.execute("""
        select legal_balls_before, in_wp_scope, runs_needed_before, balls_remaining_before
        from balls where match_id = '1370353' and innings_no = 2 order by ball_seq
    """).fetchall()
    assert [r[1] for r in rows[:4]] == [False, False, False, True]
    assert rows[3] == (3, True, 167, 87)  # 171 off 15 overs, after 4 runs from 3 balls
    assert rows[-1][2:] == (4, 1)  # Jadeja: 4 needed off the last ball


# --- Win-probability model (skipped until `make model` has run) ----------------------

MODEL_PATH = config.DATA_DIR / "models" / "win_probability.joblib"


def _model_outputs_exist() -> bool:
    if not (MODEL_PATH.exists() and config.DB_PATH.exists()):
        return False
    with duckdb.connect(str(config.DB_PATH), read_only=True) as c:
        tables = {r[0] for r in c.execute("select table_name from duckdb_tables()").fetchall()}
    return "ball_wp" in tables


# `make db` rebuilds the database from scratch, which drops ball_wp until `make model` reruns.
needs_model = pytest.mark.skipif(not _model_outputs_exist(), reason="run `make model` first")


@needs_model
def test_every_in_scope_ball_has_a_probability(con):
    n_states, n_wp, bad = con.execute("""
        select (select count(*) from wp_states), count(*),
               count(*) filter (where not (wp_before between 0 and 1 and wp_after between 0 and 1))
        from ball_wp
    """).fetchone()
    assert n_states == n_wp and bad == 0


@needs_model
def test_innings_break_is_seamless(con):
    # Last ball of the first innings and first ball of the chase must agree exactly,
    # or the innings break would show up as a phantom WPA swing.
    gap = con.execute("""
        with ends as (
            select w.match_id,
                   max(w.wp_after) filter (where w.innings_no = 1 and s.is_last_ball) as inn1_end,
                   max(w.wp_before) filter (where w.innings_no = 2 and w.ball_seq = 1) as inn2_start
            from ball_wp w join wp_states s using (match_id, innings_no, ball_seq)
            join matches m using (match_id)
            where not m.overs_reduced
            group by 1
        )
        select max(abs(inn1_end - (1 - inn2_start))) from ends
    """).fetchone()[0]
    assert gap < 1e-9


@needs_model
def test_chase_model_is_monotonic():
    import joblib
    import numpy as np

    from clutch.model.features import chase_frame

    wp = joblib.load(MODEL_PATH)
    R, B, W = np.meshgrid(np.arange(1, 251, 3), np.arange(1, 121), np.arange(1, 11), indexing="ij")
    bowled = 120 - B.ravel()
    states = chase_frame(
        R.ravel(), B.ravel(), W.ravel(), bowled * 8 / 6, bowled, np.full(R.size, 175.0)
    )
    P = wp.chase_wp(states).reshape(R.shape)
    tol = 1e-4
    assert (np.diff(P, axis=0) <= tol).all()  # more runs needed -> never more likely
    assert (np.diff(P, axis=2) >= -tol).all()  # more wickets in hand -> never less likely
    # more balls left -> never less likely (excluding the 'chase not started' state)
    assert (np.diff(P[:, :-1, :], axis=1) >= -tol).all()
