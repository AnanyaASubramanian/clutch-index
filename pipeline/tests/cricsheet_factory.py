"""Build small synthetic matches in Cricsheet's JSON format for tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

Delivery = dict[str, Any]


def ball(
    batter: str = "A1",
    bowler: str = "B1",
    non_striker: str = "A2",
    runs: int = 0,
    extras: dict[str, int] | None = None,
    wicket: dict[str, Any] | None = None,
) -> Delivery:
    extra_runs = sum((extras or {}).values())
    d: Delivery = {
        "batter": batter,
        "bowler": bowler,
        "non_striker": non_striker,
        "runs": {"batter": runs, "extras": extra_runs, "total": runs + extra_runs},
    }
    if extras:
        d["extras"] = extras
    if wicket:
        d["wickets"] = [wicket]
    return d


def overs_of(
    n_overs: int, runs: int = 1, batter: str = "A1", bowler: str = "B1", non_striker: str = "A2"
) -> list[list[Delivery]]:
    """n complete overs of identical legal deliveries."""
    return [[ball(batter, bowler, non_striker, runs) for _ in range(6)] for _ in range(n_overs)]


def innings(
    team: str,
    overs: list[list[Delivery]],
    target: dict | None = None,
    super_over: bool = False,
    **extra: Any,
) -> dict[str, Any]:
    inn: dict[str, Any] = {
        "team": team,
        "overs": [{"over": i, "deliveries": dels} for i, dels in enumerate(overs)],
    }
    if target:
        inn["target"] = target
    if super_over:
        inn["super_over"] = True
    inn.update(extra)
    return inn


def match(
    innings_list: list[dict[str, Any]],
    *,
    event: dict[str, Any] | None = None,
    outcome: dict[str, Any] | None = None,
    date: str = "2024-04-01",
    season: str | int = 2024,
    teams: tuple[str, str] = ("Alpha", "Beta"),
    overs: int = 20,
    match_type: str = "T20",
    venue: str = "Test Ground",
    city: str | None = None,
) -> dict[str, Any]:
    names: dict[str, set[str]] = {t: set() for t in teams}
    for inn in innings_list:
        batting = inn["team"]
        fielding = teams[1] if batting == teams[0] else teams[0]
        for ov in inn["overs"]:
            for d in ov["deliveries"]:
                names[batting].update({d["batter"], d["non_striker"]})
                names[fielding].add(d["bowler"])
    every = sorted(set().union(*names.values()))
    return {
        "meta": {"data_version": "1.1.0", "created": "2024-01-01", "revision": 1},
        "info": {
            "balls_per_over": 6,
            "dates": [date],
            "event": event
            if event is not None
            else {"name": "Indian Premier League", "match_number": 1},
            "gender": "male",
            "match_type": match_type,
            "outcome": outcome if outcome is not None else {"winner": teams[0], "by": {"runs": 1}},
            "overs": overs,
            "players": {t: sorted(n) for t, n in names.items()},
            "registry": {"people": {n: f"id-{n}" for n in every}},
            "season": season,
            "team_type": "club",
            "teams": list(teams),
            "toss": {"winner": teams[0], "decision": "bat"},
            "venue": venue,
            **({"city": city} if city else {}),
        },
        "innings": innings_list,
    }


def two_innings_match(
    inn1_overs: int = 20,
    inn2_overs: int = 20,
    target_overs: float = 20,
    runs1: int = 1,
    runs2: int = 1,
    **kwargs: Any,
) -> dict[str, Any]:
    """A simple completed match: Alpha bats first, Beta chases."""
    first = overs_of(inn1_overs, runs=runs1)
    total = inn1_overs * 6 * runs1
    second = overs_of(inn2_overs, runs=runs2, batter="B1", bowler="A1", non_striker="B2")
    return match(
        [
            innings("Alpha", first),
            innings("Beta", second, target={"runs": total + 1, "overs": target_overs}),
        ],
        **kwargs,
    )


def write_matches(raw_dir: Path, matches: dict[str, dict[str, Any]], source: str = "ipl") -> None:
    dest = raw_dir / source
    dest.mkdir(parents=True, exist_ok=True)
    for match_id, m in matches.items():
        (dest / f"{match_id}.json").write_text(json.dumps(m))
