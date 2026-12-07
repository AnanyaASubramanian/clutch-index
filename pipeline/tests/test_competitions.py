"""Competitions: which events are kept, tournament stage tagging (World Cup, Asia Cup
Super Four), era windows, and chase targets missing from older files."""

import pytest

from tests.conftest import one
from tests.cricsheet_factory import two_innings_match

WORLD_CUP = "ICC Men's T20 World Cup"


def world_cup(stage=None, **kwargs):
    """A World Cup match: a numbered group game, or a named stage."""
    event = {"name": WORLD_CUP, **({"stage": stage} if stage else {"match_number": 1})}
    return two_innings_match(event=event, **kwargs)


def test_only_listed_events_are_kept(build_db):
    con = build_db(
        {
            "1": two_innings_match(),
            "2": world_cup(),
            "3": two_innings_match(event={"name": "ICC World Twenty20", "match_number": 2}),
            "4": two_innings_match(event={"name": "World T20", "match_number": 3}),
            "5": two_innings_match(event={"name": "Bilateral T20I Series", "match_number": 1}),
            "6": two_innings_match(event={"name": "ICC Men's T20 World Cup Qualifier"}),
        }
    )
    rows = dict(con.execute("select match_id, competition from matches").fetchall())
    assert rows == {"1": "IPL", "2": "T20WC", "3": "T20WC", "4": "T20WC"}


ASIA_CUP = "Men's T20 Asia Cup"


def asia_cup(date, match_number=None, group=None, stage=None, **kwargs):
    event = {"name": ASIA_CUP}
    event |= {"match_number": match_number} if match_number else {}
    event |= {"group": group} if group else {}
    event |= {"stage": stage} if stage else {}
    return two_innings_match(event=event, date=date, **kwargs)


def test_asia_cup_super_four_follows_the_group_stage(build_db):
    con = build_db(
        {
            "1": asia_cup("2025-09-10", 1, group="A"),
            "2": asia_cup("2025-09-12", 2, group="B"),
            "3": asia_cup("2025-09-20", 3),  # numbered, no group, after the groups
            "4": asia_cup("2025-09-21", 4),
            "5": asia_cup("2025-09-28", stage="Final"),
        }
    )
    rows = {
        r[0]: r[1:]
        for r in con.execute(
            "select match_id, stage, stage_label, is_elimination, stage_method from matches"
        ).fetchall()
    }
    assert rows["1"][:3] == ("league", "Group stage", False)
    assert rows["3"] == ("playoff", "Super Four", False, "super_round_after_groups")
    assert rows["4"][:3] == ("playoff", "Super Four", False)
    assert rows["5"][:3] == ("playoff", "Final", True)


def test_asia_cup_without_groups_is_a_round_robin(build_db):
    # 2016: every team played every other team, then a final. No Super Four.
    con = build_db(
        {
            "1": asia_cup("2016-02-24", 1),
            "2": asia_cup("2016-03-04", 10),
            "3": asia_cup("2016-03-06", stage="Final"),
        }
    )
    stages = dict(con.execute("select match_id, stage from matches").fetchall())
    assert stages == {"1": "league", "2": "league", "3": "playoff"}


def test_qualifiers_filed_under_the_main_event_are_excluded(build_db):
    # seeds/match_stage_overrides.csv marks the 2016 qualifying round by match id.
    con = build_db({"966735": asia_cup("2016-02-19", 2), "966745": asia_cup("2016-02-24", 1)})
    rows = dict(con.execute("select match_id, exclusion_reason from matches").fetchall())
    assert rows == {"966735": "qualifier", "966745": None}


def test_fifty_over_asia_cups_are_left_out(build_db):
    odi = asia_cup("2023-09-02", 1, match_type="ODI")
    con = build_db({"1": odi, "2": asia_cup("2022-08-28", 1)})
    assert dict(con.execute("select match_id, competition from matches").fetchall()) == {
        "2": "ASIA_CUP"
    }


def test_asia_cup_era_reads_world_cup_and_asia_cup_games(build_db):
    games = {str(100 + i): world_cup(date=f"2024-05-{i + 1:02d}") for i in range(5)}
    games |= {"200": asia_cup("2024-06-01", 1, runs1=2)}
    games |= {"201": asia_cup("2024-06-02", 2)}
    con = build_db(games)
    era = dict(con.execute("select match_id, era_matches from match_era").fetchall())
    assert era["201"] == 6  # five World Cup games and one Asia Cup game
    assert era["104"] == 4  # World Cup eras never read Asia Cup games


@pytest.mark.parametrize(
    ("stage", "expected"),
    [
        ("Semi Final", ("playoff", "Semi-final", True, False)),
        ("Final", ("playoff", "Final", True, True)),
        ("First Round", ("league", "First round", False, False)),
        ("Super 8", ("league", "Super 8", False, False)),
        ("Super 10", ("league", "Super 10", False, False)),
        ("Super 12", ("league", "Super 12", False, False)),
        (None, ("league", "Group stage", False, False)),
    ],
)
def test_world_cup_stages(build_db, stage, expected):
    con = build_db({"1": world_cup(stage)})
    assert one(con, "select stage, stage_label, is_elimination, is_final from matches") == expected


def test_world_cup_era_uses_a_short_window_of_world_cup_games(build_db):
    days = [f"2024-05-{d:02d}" for d in range(1, 26)]
    games = {str(100 + i): world_cup(date=day) for i, day in enumerate(days)}
    games["999"] = two_innings_match(date="2024-04-01", runs1=2)  # IPL, 240: must not count
    con = build_db(games)
    era = dict(con.execute("select match_id, era_matches from match_era").fetchall())
    assert era["124"] == 20  # the 20 most recent World Cup games, not all 24
    assert era["105"] == 5  # the IPL game is never in a World Cup game's history
    assert one(con, "select era_par from match_era where match_id = '124'")[0] == 120


def test_missing_chase_target_is_first_innings_total_plus_one(build_db):
    m = two_innings_match(runs1=1)
    del m["innings"][1]["target"]
    con = build_db({"1": m})
    assert one(con, "select target_runs, target_balls from innings where innings_no = 2") == (
        121,
        120,
    )


def test_missing_target_is_not_guessed_in_a_rain_rule_match(build_db):
    m = two_innings_match(outcome={"winner": "Alpha", "by": {"runs": 5}, "method": "D/L"})
    del m["innings"][1]["target"]
    con = build_db({"1": m})
    assert one(con, "select target_runs from innings where innings_no = 2") == (None,)
