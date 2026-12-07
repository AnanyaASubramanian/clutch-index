"""Statistics behind the Myth Busters verdicts."""

import pandas as pd
import pytest

from clutch.metrics.myths import (
    correlation_interval,
    difference_interval,
    pooled_correlation,
    rate_myth,
    repeat_myth,
    split_half,
    transfer_myth,
    verdict,
)


def test_verdict_follows_the_interval():
    assert verdict(0.01, 0.2) == "TRUE"
    assert verdict(-0.2, -0.01) == "FALSE"
    assert verdict(-0.1, 0.1) == "NOT PROVEN"
    assert verdict(1.05, 1.3, null=1.0) == "TRUE"


def test_difference_interval_matches_hand_calculation():
    d, lo, hi = difference_interval(30, 50, 500, 1000)
    assert d == pytest.approx(0.1)
    se = (0.6 * 0.4 / 50 + 0.5 * 0.5 / 1000) ** 0.5
    assert lo == pytest.approx(0.1 - 1.959964 * se, abs=1e-6)
    assert hi == pytest.approx(0.1 + 1.959964 * se, abs=1e-6)


def test_correlation_interval_contains_estimate_and_narrows_with_n():
    lo, hi = correlation_interval(0.3, 20)
    assert lo < 0.3 < hi
    lo2, hi2 = correlation_interval(0.3, 200)
    assert hi2 - lo2 < hi - lo


def test_split_half_alternates_innings_in_date_order():
    innings = pd.DataFrame(
        {
            "player_id": ["a"] * 4,
            "match_id": ["m4", "m1", "m3", "m2"],
            "match_date": pd.to_datetime(["2020-04-04", "2020-04-01", "2020-04-03", "2020-04-02"]),
            "wpa": [0.4, 0.1, 0.3, 0.2],
        }
    )
    halves = split_half(innings)
    assert halves.loc["a", 0] == pytest.approx(0.2)  # 1st and 3rd innings: 0.1, 0.3
    assert halves.loc["a", 1] == pytest.approx(0.3)  # 2nd and 4th innings: 0.2, 0.4


def test_rate_myth_reports_counts_and_verdict():
    results = pd.DataFrame(
        {
            "is_elimination": [True] * 10 + [False] * 100,
            "chase_won": [True] * 9 + [False] + [True] * 50 + [False] * 50,
        }
    )
    myth = rate_myth(
        results,
        "chase_won",
        "chasing",
        "claim",
        "Chasing side won",
        lambda *a: ("finding", "detail"),
    )
    assert myth["verdict"] == "TRUE"
    assert myth["chart"]["series"][0]["values"] == [0.5, 0.9]
    assert myth["chart"]["series"][0]["n"] == [100, 10]


def test_repeat_myth_only_counts_players_with_enough_knockouts():
    rows = []
    for p, n_ko, skill in [("good", 6, 0.05), ("bad", 6, -0.05), ("mid", 8, 0.0), ("few", 2, 0.1)]:
        for i in range(n_ko):
            for role in ("bat", "bowl"):
                rows.append(
                    (
                        p,
                        role,
                        f"k{p}{i}",
                        pd.Timestamp(2020, 5, 1 + i),
                        "playoff",
                        skill + 0.01 * (i % 3),
                    )
                )
        for i in range(10):
            for role in ("bat", "bowl"):
                rows.append(
                    (p, role, f"l{p}{i}", pd.Timestamp(2020, 4, 1 + i), "league", skill + 0.002 * i)
                )
    innings = pd.DataFrame(
        rows, columns=["player_id", "role", "match_id", "match_date", "stage", "wpa"]
    )
    innings = pd.concat(
        [innings, innings.assign(player_id=innings.player_id + "2", wpa=-innings.wpa)]
    )
    myth = repeat_myth(innings, min_innings=6)
    assert myth["chart"]["series"][0]["n"] == [6, 6]
    assert myth["chart"]["series"][0]["values"][0] > 0.9


def test_pooled_correlation_weights_by_sample_size():
    r, lo, hi = pooled_correlation([(0.5, 103), (0.0, 3 + 1)])
    assert 0.49 < r < 0.5  # the 4-player sample barely counts
    assert lo < r < hi
    same, *_ = pooled_correlation([(0.3, 20), (0.3, 50)])
    assert same == pytest.approx(0.3)


def test_transfer_myth_pairs_each_players_ipl_and_world_cup_knockouts():
    rows = []
    # IPL and World Cup knockout form agree perfectly for the four players with 3+ of each;
    # "short" has too few World Cup knockouts and would break the pattern.
    players = [("a", 0.1), ("b", 0.0), ("c", -0.1), ("d", 0.05), ("short", 0.3)]
    for p, skill in players:
        for comp in ("IPL", "ICC"):
            n_ko = 2 if (p == "short" and comp == "ICC") else 3
            ko_skill = -skill if p == "short" else skill
            for role in ("bat", "bowl"):
                rows += [(p, role, comp, "playoff", ko_skill)] * n_ko
                rows += [(p, role, comp, "league", skill / 2), (p, role, comp, "league", skill)]
    innings = pd.DataFrame(rows, columns=["player_id", "role", "competition", "stage", "wpa"])
    myth = transfer_myth(innings, min_innings=3)
    assert myth["chart"]["series"][0]["n"] == [4, 4]
    assert myth["chart"]["series"][0]["values"] == [1.0, 1.0]
    assert myth["chart"]["series"][1]["values"] == [1.0, 1.0]
    assert myth["verdict"] in {"TRUE", "NOT PROVEN", "FALSE"}
