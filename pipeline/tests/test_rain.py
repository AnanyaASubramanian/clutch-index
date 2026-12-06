"""Rain-affected matches: which balls have a well-defined target and innings length."""

from tests.conftest import one
from tests.cricsheet_factory import two_innings_match

DL = {"winner": "Beta", "by": {"wickets": 5}, "method": "D/L"}


def _scope(con, innings_no):
    return one(
        con,
        """
        select scope_rule, scheduled_balls, target_runs, scope_from_legal_ball
        from innings_scope where innings_no = ?
    """,
        [innings_no],
    )


def test_full_length_match(build_db):
    con = build_db({"1": two_innings_match()})
    assert _scope(con, 1) == ("full_length", 120, None, 0)
    assert _scope(con, 2) == ("full_length", 120, 121, 0)
    assert one(
        con,
        """
        select runs_needed_before, balls_remaining_before
        from balls where innings_no = 2 and ball_seq = 1
    """,
    ) == (121, 120)


def test_match_reduced_before_the_start(build_db):
    m = two_innings_match(inn1_overs=10, inn2_overs=10, target_overs=10)
    con = build_db({"1": m})
    assert one(con, "select overs_reduced, dl_affected from matches") == (True, False)
    assert _scope(con, 1) == ("reduced_before_start", 60, None, 0)
    assert _scope(con, 2) == ("reduced_before_start", 60, 61, 0)
    assert one(con, "select count(*) from balls where in_wp_scope")[0] == 120


def test_dl_chase_with_unknown_revision_point_is_dropped(build_db):
    m = two_innings_match(inn2_overs=12, target_overs=12, outcome=DL)
    con = build_db({"1": m})
    assert _scope(con, 1) == ("first_innings_unaffected", 120, None, 0)
    assert _scope(con, 2) == ("revision_point_unknown", None, None, None)
    assert one(
        con,
        """
        select count(*) filter (where in_wp_scope), count(*) filter (where dl_affected)
        from balls
    """,
    ) == (120, 192)


def test_dl_chase_revision_point_from_seed(build_db):
    m = two_innings_match(inn2_overs=12, target_overs=12, outcome=DL)
    m["innings"][1]["target"]["runs"] = 90
    con = build_db({"1": m}, dl_revisions=[("1", 2, 3)])
    assert _scope(con, 2) == ("revision_point_from_seed", 72, 90, 3)
    rows = con.execute("""
        select legal_balls_before, in_wp_scope, scope_status, runs_needed_before,
               balls_remaining_before
        from balls where innings_no = 2 and ball_seq <= 5 order by ball_seq
    """).fetchall()
    assert [r[1] for r in rows] == [False, False, False, True, True]
    assert rows[2][2] == "before_rain_revision"
    assert rows[3] == (3, True, "in_scope", 87, 69)  # 3 runs scored, 3 legal balls bowled


def test_first_innings_cut_and_chase_matches_it(build_db):
    # First innings stopped at 15 overs; chase set 15 overs before it began.
    m = two_innings_match(inn1_overs=15, inn2_overs=15, target_overs=15, outcome=DL)
    con = build_db({"1": m})
    assert _scope(con, 1) == ("revision_point_unknown", None, None, None)
    assert _scope(con, 2) == ("chase_target_set_before_start", 90, 91, 0)


def test_fractional_target_overs(build_db):
    m = two_innings_match(inn1_overs=10, inn2_overs=10, target_overs=9.2, outcome=DL)
    con = build_db({"1": m})
    assert one(con, "select target_balls from innings where innings_no = 2")[0] == 56
