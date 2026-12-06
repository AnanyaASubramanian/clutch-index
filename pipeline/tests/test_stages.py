"""Stage tagging: league / playoff / third place, elimination flags and the IPL fallback."""

import pytest

from tests.conftest import one
from tests.cricsheet_factory import two_innings_match


@pytest.mark.parametrize(
    ("raw_stage", "stage", "label", "is_elimination", "is_final"),
    [
        ("Final", "playoff", "Final", True, True),
        ("Qualifier 1", "playoff", "Qualifier 1", False, False),
        ("Qualifier 2", "playoff", "Qualifier 2", True, False),
        ("Eliminator", "playoff", "Eliminator", True, False),
        ("Elimination Final", "playoff", "Eliminator", True, False),
        ("Semi Final", "playoff", "Semi-final", True, False),
        ("3rd Place Play-Off", "third_place", "3rd-place play-off", False, False),
    ],
)
def test_event_stage_mapping(build_db, raw_stage, stage, label, is_elimination, is_final):
    m = two_innings_match(event={"name": "Indian Premier League", "stage": raw_stage})
    con = build_db({"1": m})
    assert one(
        con,
        """
        select stage, stage_label, is_elimination, is_final, stage_method from matches
    """,
    ) == (stage, label, is_elimination, is_final, "event.stage")


def test_numbered_matches_are_league(build_db):
    con = build_db({"1": two_innings_match()})
    assert one(con, "select stage, is_elimination, is_final from matches") == (
        "league",
        False,
        False,
    )


def _season(n_league: int, n_unlabelled: int) -> dict:
    matches = {}
    for i in range(n_league):
        matches[str(100 + i)] = two_innings_match(
            date=f"2015-04-{i + 1:02d}",
            event={"name": "Indian Premier League", "match_number": i + 1},
        )
    for i in range(n_unlabelled):
        matches[str(200 + i)] = two_innings_match(
            date=f"2015-05-{i + 20:02d}", event={"name": "Indian Premier League"}
        )
    return matches


def test_ipl_playoff_fallback_four_match_format(build_db):
    con = build_db(_season(n_league=6, n_unlabelled=4))
    rows = con.execute("""
        select stage_label, is_elimination, stage_method from matches
        where match_number is null order by match_date
    """).fetchall()
    assert rows == [
        ("Qualifier 1", False, "ipl_playoff_fallback"),
        ("Eliminator", True, "ipl_playoff_fallback"),
        ("Qualifier 2", True, "ipl_playoff_fallback"),
        ("Final", True, "ipl_playoff_fallback"),
    ]


def test_ipl_playoff_fallback_semi_final_format(build_db):
    con = build_db(_season(n_league=6, n_unlabelled=3))
    labels = [
        r[0]
        for r in con.execute(
            "select stage_label from matches where match_number is null order by match_date"
        ).fetchall()
    ]
    assert labels == ["Semi-final", "Semi-final", "Final"]


def test_unrecognised_matches_are_logged_not_guessed(build_db):
    matches = _season(n_league=3, n_unlabelled=2)  # 2 unlabelled matches fits no format
    matches["300"] = two_innings_match(event={"name": "Indian Premier League", "stage": "Super 6"})
    con = build_db(matches)
    unclassified = {
        r[0] for r in con.execute("select match_id from report_unclassified_matches").fetchall()
    }
    assert unclassified == {"200", "201", "300"}
    assert (
        one(
            con,
            "select count(*) from matches where match_id in ('200','201','300') "
            "and stage is null and is_elimination is null",
        )[0]
        == 3
    )
