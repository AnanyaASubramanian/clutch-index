"""Formatting helpers used in the JSON export."""

from types import SimpleNamespace

import numpy as np
import pandas as pd

from clutch.export import assign_slugs, clean, outcome_text, over_label, slugify, state_text


def _ball(**kw):
    base = dict(
        dismissal_kind=None,
        player_out_id=None,
        player_out_name=None,
        batter_id="a",
        runs_total=0,
        runs_batter=0,
        wides=0,
        noballs=0,
        byes=0,
        legbyes=0,
    )
    return SimpleNamespace(**{**base, **kw})


def test_slugs_are_unique_for_namesakes():
    people = pd.DataFrame(
        {
            "player_id": ["abc12345", "def67890", "x1"],
            "player_name": ["R Sharma", "R Sharma", "MS Dhoni"],
        }
    )
    slugs = assign_slugs(people)
    assert slugs == {"abc12345": "r-sharma-abc123", "def67890": "r-sharma-def678", "x1": "ms-dhoni"}
    assert slugify("Shakib Al Hasan") == "shakib-al-hasan"


def test_clean_makes_json_safe_values():
    assert clean(np.float64(0.123456)) == 0.1235
    assert clean(float("nan")) is None
    assert clean(np.int64(3)) == 3
    assert clean(np.bool_(True)) is True


def test_over_label_uses_cricket_notation():
    assert over_label(0) == "0.1"
    assert over_label(119) == "19.6"


def test_outcome_text():
    assert outcome_text(_ball(runs_batter=6, runs_total=6)) == "SIX"
    assert outcome_text(_ball()) == "dot ball"
    assert outcome_text(_ball(wides=1, runs_total=1)) == "wide (+1)"
    assert outcome_text(_ball(runs_batter=1, runs_total=2, noballs=1)) == "1 run + no-ball"
    assert outcome_text(_ball(legbyes=2, runs_total=2)) == "2 leg-byes"
    assert outcome_text(_ball(dismissal_kind="caught", player_out_id="a")) == "OUT, caught"
    run_out = _ball(dismissal_kind="run out", player_out_id="b", player_out_name="X", runs_total=1)
    assert outcome_text(run_out) == "OUT, run out (X), 1 run"


def test_state_text():
    chase = SimpleNamespace(
        innings_no=2, target_runs=180, score_before=176, scheduled_balls=120, legal_balls_before=119
    )
    assert state_text(chase) == "4 needed off 1 ball"
    first = SimpleNamespace(innings_no=1, score_before=95, wickets_before=2, legal_balls_before=63)
    assert state_text(first) == "95/2 after 10.3 overs"
