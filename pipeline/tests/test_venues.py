"""Venue clean-up (sql/07_venues.sql): one id per ground, whatever Cricsheet calls it."""

from tests.cricsheet_factory import two_innings_match


def _venues(build_db, names):
    matches = {
        str(i): two_innings_match(venue=venue, city=city, date=f"20{10 + i}-04-01", season=2010 + i)
        for i, (venue, city) in enumerate(names, start=1)
    }
    return build_db(matches)


def test_city_suffixes_and_renames_collapse_to_one_venue(build_db):
    con = _venues(
        build_db,
        [
            ("Wankhede Stadium", "Mumbai"),
            ("Wankhede Stadium, Mumbai", "Mumbai"),
            ("Feroz Shah Kotla, Delhi", "Delhi"),
            ("Arun Jaitley Stadium", "Delhi"),
            ("M Chinnaswamy Stadium, Bangalore", "Bangalore"),
            ("M Chinnaswamy Stadium, Bengaluru", "Bengaluru"),
        ],
    )
    rows = con.execute(
        "select venue_id, venue, city, matches, raw_names from venues order by venue_id"
    ).fetchall()
    assert rows == [
        ("arun-jaitley-stadium", "Arun Jaitley Stadium", "Delhi", 2, 2),
        ("m-chinnaswamy-stadium", "M Chinnaswamy Stadium", "Bengaluru", 2, 2),
        ("wankhede-stadium", "Wankhede Stadium", "Mumbai", 2, 2),
    ]
    rules = dict(con.execute("select raw_venue, rule from report_venue_mapping").fetchall())
    assert rules["Wankhede Stadium"] == "exact"
    assert rules["Wankhede Stadium, Mumbai"] == "strip_suffix"
    assert rules["Feroz Shah Kotla, Delhi"] == "seed_alias"
    assert con.execute("select count(*) from matches where venue_id is null").fetchone() == (0,)


def test_rebuilt_ground_stays_separate(build_db):
    con = _venues(
        build_db,
        [
            ("Sardar Patel Stadium, Motera, Ahmedabad", "Ahmedabad"),
            ("Narendra Modi Stadium, Ahmedabad", "Ahmedabad"),
        ],
    )
    assert con.execute("select count(*) from venues").fetchone() == (2,)
