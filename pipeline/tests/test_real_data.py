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
