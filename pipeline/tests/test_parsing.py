"""Flattening Cricsheet JSON into deliveries, dismissals and pre-ball game state."""

from tests.conftest import one
from tests.cricsheet_factory import ball, innings, match, overs_of, two_innings_match


def test_every_delivery_becomes_a_row(build_db):
    con = build_db({"1": two_innings_match()})
    assert one(con, "select count(*) from deliveries")[0] == 240
    assert one(con, "select count(*) from balls where in_wp_scope")[0] == 240


def test_wides_and_no_balls_are_not_legal_deliveries(build_db):
    first_over = [
        ball(runs=1),
        ball(extras={"wides": 1}),
        ball(runs=4, extras={"noballs": 1}),
        ball(runs=0),
        ball(runs=0),
        ball(runs=0),
        ball(runs=0),
        ball(runs=0),
    ]
    m = match([innings("Alpha", [first_over] + overs_of(19, runs=0))])
    m["info"]["outcome"] = {"result": "no result"}
    con = build_db({"1": m})
    rows = con.execute("""
        select is_legal, legal_balls_before, score_before
        from balls where innings_no = 1 and over_no = 0 order by ball_seq
    """).fetchall()
    assert [r[0] for r in rows] == [True, False, False, True, True, True, True, True]
    # The ball after the wide and no-ball is still only the 2nd legal ball (1 before it)
    assert rows[3][1:] == (1, 7)  # 1 run + 1 wide + 5 (no-ball: 4 off the bat + 1 extra)
    assert one(con, "select legal_balls from innings where innings_no = 1")[0] == 120


def test_running_score_and_wickets_are_pre_ball(build_db):
    over = [
        ball(runs=4),
        ball(wicket={"kind": "bowled", "player_out": "A1"}),
        ball(batter="A3", runs=6),
        ball(batter="A3", wicket={"kind": "retired hurt", "player_out": "A3"}),
        ball(
            batter="A4",
            wicket={"kind": "run out", "player_out": "A2", "fielders": [{"name": "B2"}]},
        ),
        ball(batter="A4", non_striker="A5", runs=1),
    ]
    m = two_innings_match()
    m["innings"][0]["overs"][0]["deliveries"] = over
    con = build_db({"1": m})
    rows = con.execute("""
        select score_before, wickets_before, wickets_on_ball
        from balls where innings_no = 1 and over_no = 0 order by ball_seq
    """).fetchall()
    assert rows == [(0, 0, 0), (4, 0, 1), (4, 1, 0), (10, 1, 0), (10, 1, 1), (10, 2, 0)]


def test_dismissal_attribution(build_db):
    m = two_innings_match()
    m["innings"][0]["overs"][0]["deliveries"][0] = ball(
        wicket={"kind": "run out", "player_out": "A2", "fielders": [{"name": "B2"}]}
    )
    m["innings"][0]["overs"][0]["deliveries"][1] = ball(
        wicket={"kind": "caught", "player_out": "A1", "fielders": [{"name": "B3"}]}
    )
    con = build_db({"1": m})
    rows = con.execute("""
        select kind, player_out_id, credited_to_bowler, counts_as_wicket
        from dismissals order by ball_seq
    """).fetchall()
    assert rows == [("run out", "id-A2", False, True), ("caught", "id-A1", True, True)]


def test_players_are_keyed_by_registry_id(build_db):
    con = build_db({"1": two_innings_match()})
    first = "select batter_id, bowler_id from balls where ball_seq = 1 and innings_no = 1"
    assert one(con, first) == ("id-A1", "id-B1")
    missing = "select count(*) from balls where batter_id is null or bowler_id is null"
    assert one(con, missing)[0] == 0
    assert one(con, "select team from match_players where player_id = 'id-B1'")[0] == "Beta"


def test_season_comes_from_match_date_not_label(build_db):
    con = build_db({"1": two_innings_match(date="2008-04-18", season="2007/08")})
    assert one(con, "select season, season_label from matches") == (2008, "2007/08")


def test_tie_decided_by_super_over(build_db):
    m = two_innings_match()
    m["innings"][1]["overs"][-1]["deliveries"][-1] = ball("B1", "A1", "B2", runs=1)
    m["innings"].append(
        innings("Beta", overs_of(1, batter="B1", bowler="A1", non_striker="B2"), super_over=True)
    )
    m["innings"].append(innings("Alpha", overs_of(1, runs=2), super_over=True))
    m["info"]["outcome"] = {"result": "tie", "eliminator": "Alpha"}
    con = build_db({"1": m})
    assert one(con, "select result_type, winner, decided_by_super_over from matches") == (
        "tie",
        "Alpha",
        True,
    )
    assert (
        one(con, "select distinct batting_team_result from balls where not is_super_over")[0] == 0.5
    )
    assert one(
        con,
        """
        select count(*), bool_and(not in_wp_scope), any_value(scope_status)
        from balls where is_super_over
    """,
    ) == (12, True, "super_over")


def test_no_result_is_excluded(build_db):
    m = match([innings("Alpha", overs_of(5))], outcome={"result": "no result"})
    con = build_db({"1": m})
    assert one(con, "select is_excluded, exclusion_reason from matches") == (True, "no_result")
    assert one(con, "select count(*) from balls where in_wp_scope")[0] == 0


def test_miscounted_over_is_not_mistaken_for_rain(build_db):
    m = two_innings_match()
    m["innings"][0]["overs"][3]["deliveries"].pop()  # a 5-ball over: 119 legal balls
    con = build_db({"1": m})
    assert one(con, "select overs_reduced, dl_affected from matches") == (False, False)
    assert one(con, "select count(*) from balls where not in_wp_scope")[0] == 0
