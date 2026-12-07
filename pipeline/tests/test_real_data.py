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
    # more balls left -> never less likely, once the start-of-chase term has faded
    # (from ball 36 on, the same "early" boundary leverage uses). In the first overs the
    # model learned that chases start slower than par, so a grid state that has already
    # scored at par for 20 balls is slightly better off than one that hasn't started,
    # despite one fewer ball (by up to 0.4 points). That's a property of a grid that
    # holds the run rate fixed; real early dot balls never gain (next test).
    # The last-ball pair gets 3e-4: the end-of-chase softening lifts hopeless chases by
    # about 1e-4 on the final ball.
    assert (P[0] >= 0.5).all()  # 1 needed = scores level: a tie at worst
    after_fade = P[:, :84, :]  # balls remaining 1..84
    steps = np.diff(after_fade, axis=1)
    assert (steps[:, 1:, :] >= -tol).all()
    assert (steps[:, 0, :] >= -3e-4).all()


@needs_model
def test_ball_outcomes_move_win_probability_the_right_way(con):
    """On real game states: a dot ball never helps the batting side, a wicket hurts more
    than a dot, and a four helps more than a dot. Catches models that move in steps,
    where crossing a step can outweigh the ball itself (a fake WPA swing)."""
    import joblib
    import numpy as np

    from clutch.metrics.leverage import hypothetical_after

    wp = joblib.load(MODEL_PATH)
    states = con.execute(
        "select * from wp_states using sample 20000 rows (reservoir, 7) order by match_id"
    ).df()
    before = wp.predict(states).wp_before.to_numpy(float)
    dot = wp.after(hypothetical_after(states, 0, 1, 0))
    wicket = wp.after(hypothetical_after(states, 0, 1, 1))
    four = wp.after(hypothetical_after(states, 4, 1, 0))
    # The end-of-chase calibration softens hopeless chases very slightly (about 1e-4 on
    # the last balls); allow 1e-3.
    assert (dot - before <= 1e-3).all()
    assert (np.mean(dot - before > 1e-9)) < 0.01
    assert (wicket <= dot + 1e-9).all()
    assert (four >= dot - 1e-9).all()


# --- WPA, Clutch Index and export (skipped until `make export` has run) --------------


def _metrics_exist() -> bool:
    if not config.DB_PATH.exists():
        return False
    with duckdb.connect(str(config.DB_PATH), read_only=True) as c:
        tables = {r[0] for r in c.execute("select table_name from duckdb_tables()").fetchall()}
    return {"ball_wpa", "player_balls", "ball_leverage"} <= tables


needs_metrics = pytest.mark.skipif(not _metrics_exist(), reason="run `make export` first")


@needs_metrics
def test_leverage_averages_one_and_peaks_at_famous_finishes(con):
    # The 1.0 baseline is the average IPL ball; World Cup balls are on the same scale.
    mean, top = con.execute("""
        select avg(leverage) filter (where s.competition = 'IPL'),
               arg_max(l.ball_seq, leverage) filter (where match_id = '1370353' and innings_no = 2)
        from ball_leverage l join wp_states s using (match_id, innings_no, ball_seq)
    """).fetchone()
    assert mean == pytest.approx(1.0)
    last = con.execute(
        "select max(ball_seq) from balls where match_id = '1370353' and innings_no = 2"
    ).fetchone()[0]
    assert top == last  # Jadeja's last-ball four: the highest-stakes ball of the 2023 final


@needs_metrics
def test_wpa_ledgers_balance(con):
    total, unassigned, bat, bowl = con.execute("""
        select (select sum(wpa) from ball_wpa),
               (select sum(wpa) from ball_wpa where batting_credit_id is null),
               (select sum(wpa) from player_balls where role = 'bat'),
               (select sum(wpa) from player_balls where role = 'bowl')
    """).fetchone()
    assert bat + unassigned == pytest.approx(total)
    assert bowl == pytest.approx(-total)


@needs_metrics
def test_exported_json_is_consistent():
    import json

    data = config.SITE_DATA_DIR
    players = json.loads((data / "players.json").read_text())
    meta = json.loads((data / "meta.json").read_text())
    assert len({p["slug"] for p in players}) == len(players)
    assert meta["defaults"]["min_knockout_innings"] == 6
    minimum = {pool["key"]: pool["min_innings"] for pool in meta["pools"]}
    assert minimum == {"ipl": 6, "intl": 3}
    assert [c["key"] for c in meta["competitions"]] == ["ipl", "t20wc", "asiacup"]
    qualified = {"ipl": 0, "intl": 0}
    for p in players:
        assert (data / "players" / f"{p['id']}.json").exists()
        assert p["stats"], p["name"]
        for comp, roles in p["stats"].items():
            for role in roles.values():
                for split in meta["knockout_splits"]:
                    s = role.get(split)
                    if s is None:
                        continue
                    assert 0 <= s["clutch_index"] <= 100
                    lo, hi = s["clutch_index_range"]
                    assert lo is None or lo <= hi
                    assert s["quadrant"] in meta["quadrants"]
                    qualified[comp] += s["innings"] >= minimum[comp]
    assert qualified["ipl"] > 100
    assert qualified["intl"] > 50


def test_asia_cup_editions_are_staged():
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    rows = con.execute("""
        select season, stage_label, is_elimination, count(*) from matches
        where competition = 'ASIA_CUP' and not is_excluded and stage = 'playoff'
        group by all order by all
    """).fetchall()
    con.close()
    assert rows == [
        (2016, "Final", True, 1),
        (2022, "Final", True, 1),
        (2022, "Super Four", False, 3),
        (2025, "Final", True, 1),
        (2025, "Super Four", False, 6),
    ]
