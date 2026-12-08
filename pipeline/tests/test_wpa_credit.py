"""Who gets each ball's win-probability swing (sql/metrics/), on a synthetic match.

ball_wp and ball_leverage normally come from the trained model; here they are faked so
every ball's swing is known: ball n moves the batting side's win probability by
+0.01 x n (final model) and +0.02 x n (out-of-season model).
"""

import pytest

from clutch.build import run_metrics_sql
from tests.conftest import one
from tests.cricsheet_factory import ball, innings, match, overs_of

FIRST_OVER = [
    ball("A1", "B1", "A2", 0, extras={"wides": 1}),  # 1: wide
    ball("A1", "B1", "A2", 4),  # 2: four
    ball("A1", "B1", "A2", 1, wicket={"player_out": "A2", "kind": "run out"}),  # 3
    ball("A1", "B1", "A3", 0, wicket={"player_out": "A1", "kind": "bowled"}),  # 4
    ball("A4", "B1", "A3", 2, extras={"legbyes": 1}),  # 5: 2 off the bat + 1 leg-bye
    ball("A4", "B1", "A3", 0),  # 6
    ball("A4", "B1", "A3", 1, extras={"noballs": 1}),  # 7: no-ball, 1 off the bat
]


@pytest.fixture
def con(build_db):
    first = [FIRST_OVER] + overs_of(19, runs=1, batter="A4", non_striker="A3")
    chase = overs_of(20, runs=1, batter="Z1", bowler="B2", non_striker="Z2")
    m = match(
        [
            innings("Alpha", first),
            innings("Beta", chase, target={"runs": 200, "overs": 20}),
        ],
        outcome={"winner": "Alpha", "by": {"runs": 79}},
    )
    c = build_db({"1": m})
    c.execute("""
        create table ball_wp as
        select match_id, innings_no, ball_seq,
               0.5::double as wp_before, 0.5 + 0.01 * ball_seq::double as wp_after,
               0.5::double as wp_before_oos, 0.5 + 0.02 * ball_seq::double as wp_after_oos,
               0.5::double as wp_before_nv, 0.5 + 0.02 * ball_seq::double as wp_after_nv
        from wp_states
    """)
    c.execute("""
        create table ball_leverage as
        select match_id, innings_no, ball_seq, 1.0::double as expected_swing,
               case when ball_seq = 2 then 2.0 else 1.0 end::double as leverage
        from wp_states
    """)
    run_metrics_sql(c, high_leverage=1.5)
    return c


def _credit(con, ball_seq, role):
    return con.execute(
        """
        select player_id, round(wpa, 6)::double, round(wpa_oos, 6)::double, runs, faced, dismissal
        from player_balls where innings_no = 1 and ball_seq = ? and role = ?
        order by player_id
        """,
        [ball_seq, role],
    ).fetchall()


def test_wide_goes_to_no_batter_but_is_charged_to_the_bowler(con):
    assert _credit(con, 1, "bat") == []
    assert _credit(con, 1, "bowl") == [("id-B1", -0.01, -0.02, 1, False, False)]


def test_striker_gets_the_swing_of_a_ball_they_hit(con):
    assert _credit(con, 2, "bat") == [("id-A1", 0.02, 0.04, 4, True, False)]
    assert _credit(con, 2, "bowl") == [("id-B1", -0.02, -0.04, 4, True, False)]


def test_non_striker_run_out_carries_their_own_dismissal(con):
    # The striker keeps their run and the ball faced, but the swing goes to the
    # batter who was run out.
    assert _credit(con, 3, "bat") == [
        ("id-A1", 0.0, 0.0, 1, True, False),
        ("id-A2", 0.03, 0.06, 0, False, True),
    ]
    # A run-out isn't a bowler's wicket, but the bowler is still charged the swing.
    assert _credit(con, 3, "bowl") == [("id-B1", -0.03, -0.06, 1, True, False)]


def test_bowled_striker_is_charged_and_bowler_gets_the_wicket(con):
    assert _credit(con, 4, "bat") == [("id-A1", 0.04, 0.08, 0, True, True)]
    assert _credit(con, 4, "bowl") == [("id-B1", -0.04, -0.08, 0, True, True)]


def test_runs_conceded_exclude_leg_byes_but_include_no_balls(con):
    assert _credit(con, 5, "bowl")[0][3] == 2
    assert _credit(con, 7, "bowl")[0][3] == 2
    assert _credit(con, 7, "bowl")[0][4] is False  # a no-ball isn't a legal delivery


def test_ledgers_balance(con):
    total, unassigned, bat, bowl = one(
        con,
        """
        select (select sum(wpa) from ball_wpa),
               (select sum(wpa) from ball_wpa where batting_credit_id is null),
               (select sum(wpa) from player_balls where role = 'bat'),
               (select sum(wpa) from player_balls where role = 'bowl')
        """,
    )
    assert bat + unassigned == pytest.approx(total)
    assert bowl == pytest.approx(-total)


def test_player_splits_and_high_leverage_balls(con):
    row = one(
        con,
        """
        select innings, balls, runs, balls_faced, dismissals, hl_balls, hl_runs
        from player_splits where player_id = 'id-A1' and role = 'bat' and split = 'all'
        """,
    )
    # A1: balls 2, 3, 4 (the wide isn't theirs); 4 + 1 runs; out once.
    # Ball 2 is the only high-leverage ball (leverage 2.0 >= 1.5).
    assert row == (1, 3, 5, 3, 1, 1, 4)
    assert one(con, "select count(*) from player_splits where split = 'playoff'")[0] == 0
