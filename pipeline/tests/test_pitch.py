"""Venue par and pitch labels (sql/08_pitch.sql): earlier matches only, shrunk, terciles."""

import pytest

from tests.cricsheet_factory import two_innings_match


@pytest.fixture
def con(build_db):
    # Ground A scores 2 an over in the first innings, ground B 1 an over. Two matches share
    # a date, so neither may read the other.
    games = [
        ("A", "2024-04-01", 2),
        ("A", "2024-04-02", 2),
        ("B", "2024-04-02", 1),
        ("A", "2024-04-05", 2),
        ("A", "2024-04-05", 2),
        ("B", "2024-04-06", 1),
        ("A", "2024-04-07", 2),
    ]
    return build_db(
        {
            str(i): two_innings_match(venue=f"Ground {v}", date=d, runs1=r, runs2=r)
            for i, (v, d, r) in enumerate(games, start=1)
        }
    )


def test_par_reads_only_earlier_dates_at_the_same_ground(con):
    prior = dict(con.execute("select match_id, venue_prior_matches from match_pitch").fetchall())
    assert prior == {"1": 0, "2": 1, "3": 0, "4": 2, "5": 2, "6": 1, "7": 4}


def test_new_ground_sits_at_the_competition_average(con):
    row = con.execute(
        "select venue_factor, par_score, era_par from match_pitch where match_id = '1'"
    ).fetchone()
    assert row[0] == 1.0
    assert row[1] == pytest.approx(row[2])


def test_factor_is_shrunk_toward_one(con):
    got, expected = con.execute("""
        select p.venue_factor,
               1 + count(*) / (count(*) + 15.0) * (avg(h.run_ratio) - 1)
        from match_pitch p
        join matches m using (match_id)
        join pitch_history h on h.venue_id = m.venue_id and h.match_date < m.match_date
        where p.match_id = '7'
        group by p.venue_factor
    """).fetchone()
    assert got == pytest.approx(expected)


def test_labels_follow_the_terciles(con):
    rows = con.execute("""
        select p.pitch, p.venue_factor, c.bowler_friendly_below, c.flat_above
        from match_pitch p, pitch_cutoffs c
    """).fetchall()
    for pitch, factor, low, high in rows:
        expected = "flat" if factor > high else "bowler_friendly" if factor < low else "balanced"
        assert pitch == expected
    # the high-scoring ground's last match rates flatter than the low-scoring one's
    flat = dict(con.execute("select match_id, venue_factor from match_pitch").fetchall())
    assert flat["7"] > 1 > flat["6"]
