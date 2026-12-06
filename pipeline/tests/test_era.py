"""The era feature must only use matches played on earlier dates (no leakage)."""

from tests.conftest import one
from tests.cricsheet_factory import two_innings_match


def test_era_uses_only_earlier_dates(build_db):
    con = build_db(
        {
            "1": two_innings_match(date="2024-04-01", runs1=1),  # 120 first-innings runs
            "2": two_innings_match(date="2024-04-02", runs1=2),  # 240, same day as match 3
            "3": two_innings_match(date="2024-04-02", runs1=1),
            "4": two_innings_match(date="2024-04-03", runs1=1),
        }
    )
    era = dict(con.execute("select match_id, era_matches from match_era").fetchall())
    assert era == {"1": 0, "2": 1, "3": 1, "4": 3}  # same-day games never see each other
    # With fewer than 20 prior games, the average is padded toward a 160-run prior.
    assert one(con, "select era_par from match_era where match_id = '1'")[0] == 160
    assert (
        one(con, "select era_par from match_era where match_id = '2'")[0] == (120 + 160 * 19) / 20
    )


def test_wp_states_cover_only_in_scope_balls(build_db):
    con = build_db({"1": two_innings_match()})
    assert one(con, "select count(*) from wp_states")[0] == 240
    assert one(con, "select count(*) from wp_states where is_last_ball")[0] == 2
