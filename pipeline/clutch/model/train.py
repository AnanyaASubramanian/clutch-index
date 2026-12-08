"""Train, validate and store the win-probability models.

Every split is by season, so all balls of a match always fall on the same side.

  tuning       train <= 2023, validate on 2024 (used to pick GBM settings, see README)
  forward      train <= 2024, test on 2025-26: the headline numbers
  era stress   train <= 2022, test on 2023-26: the model has never seen the Impact
               Player era; compares models with and without era adjustment
  LOSO         leave-one-season-out: each season predicted by a model trained on all
               the others. This gives out-of-sample predictions for every match,
               including all 73 playoffs, which the 2025-26 test set has too few of.

Production model: era-adjusted logistic regression with curvature terms for the chase,
the projected-score model for the first innings, and chase phase calibration (fit on
out-of-season predictions; evaluated with nested leave-one-season-out). The monotonic
gradient-boosting model is kept in every comparison: it was the planned final model, but
it did not beat logistic regression out of sample (see reports/model/README.md).

The final model is refit on every season and its win probabilities are written to the
``ball_wp`` table for Phase 3.

Only IPL matches train the model. T20 World Cup matches are scored by the final IPL
model, which never saw an international game, so their calibration (the "ICC: never
seen" experiment) is a true out-of-sample test. For the same reason their out-of-season
win probabilities are simply the final model's.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import duckdb
import joblib
import numpy as np
import pandas as pd

from clutch import config
from clutch.competitions import TRAINING_COMPETITION
from clutch.model import plots
from clutch.model.calibration import ChasePhaseCalibration
from clutch.model.chase import ChaseModel
from clutch.model.evaluate import brier, brier_difference, ece, reliability, score
from clutch.model.first_innings import DirectFirstInningsModel, ProjectedScoreModel
from clutch.model.wp import WinProbability

log = logging.getLogger(__name__)

TEST_SEASONS = (2025, 2026)
TRAIN_END = 2024
ERA_STRESS_TRAIN_END = 2022

REPORT_DIR = config.REPORTS_DIR / "model"
MODEL_DIR = config.DATA_DIR / "models"

# Close finishes used as sanity checks (see reports/model/wp_curves.png).
FAMOUS_GAMES = {
    "336040": "2008 Final",
    "1082650": "2017 Final",
    "1181768": "2019 Final",
    "1216547": "2020 · tied, super over",
    "1370353": "2023 Final (rain, D/L)",
    "1473511": "2025 Final",
}


ICC_CHECK = "ICC T20 World Cups: never seen in training"
MODEL_PATH = MODEL_DIR / "win_probability.joblib"
# Leave-one-season-out win probabilities for the training balls, kept with the model so
# `make score` can rebuild ball_wp (e.g. after adding a competition) without refitting.
LOSO_PATH = MODEL_DIR / "ipl_loso_wp.parquet"
# The same model without the venue input: the export rebuilds the index from it to show
# what the venue adjustment changed.
NO_VENUE_PATH = MODEL_DIR / "win_probability_no_venue.joblib"


def load_states(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    return con.execute(
        "select * from wp_states order by competition, match_id, innings_no, ball_seq"
    ).df()


CHASE_LABELS = {
    "logistic": "Logistic regression",
    "logistic_curved": "Logistic + curvature",
    "gbm": "Gradient boosting (monotonic)",
}
PRODUCTION = "Logistic + curvature + phase calibration"


def fit(
    train: pd.DataFrame,
    use_era: bool = True,
    chase_kind: str = "logistic_curved",
    use_venue: bool = True,
) -> WinProbability:
    chase = ChaseModel(chase_kind, use_era, use_venue=use_venue).fit(train[train.innings_no == 2])
    first = ProjectedScoreModel(chase, use_era, use_venue=use_venue).fit(
        train[train.innings_no == 1]
    )
    return WinProbability(chase, first)


NO_VENUE = ", no venue"


def close_death_chase(df: pd.DataFrame) -> pd.Series:
    """Last 5 overs of a chase that is still alive: needing 6-15 runs an over."""
    balls = (df.scheduled_balls - df.legal_balls_before).clip(lower=1)
    rate = (df.target_runs - df.score_before) * 6 / balls
    return (df.innings_no == 2) & (balls <= 30) & rate.between(6, 15)


SUBSETS = {
    "all balls": lambda d: pd.Series(True, index=d.index),
    "close chase, overs 16-20": close_death_chase,
    "playoff matches": lambda d: d.stage == "playoff",
    "elimination matches": lambda d: d.is_elimination.fillna(False).astype(bool),
    "2023+ seasons": lambda d: d.season >= 2023,
    "first ball of innings": lambda d: d.ball_seq == 1,
}

INNINGS_NAME = {1: "1st innings", 2: "2nd innings"}


@dataclass
class Results:
    rows: list[dict]
    curves: dict[str, pd.DataFrame]

    def add(
        self,
        experiment: str,
        model: str,
        df: pd.DataFrame,
        p: np.ndarray,
        subset: str = "all balls",
    ) -> None:
        innings = INNINGS_NAME[int(df.innings_no.iloc[0])]
        self.rows.append(
            {
                "experiment": experiment,
                "innings": innings,
                "subset": subset,
                "model": model,
                **score(p, df.label.to_numpy(), df.match_id.to_numpy()),
            }
        )
        self.curves[f"{experiment}|{innings}|{subset}|{model}"] = reliability(p, df.label)


def run_forward(df: pd.DataFrame, res: Results) -> None:
    train, test = df[df.season <= TRAIN_END], df[df.season.isin(TEST_SEASONS)]
    tr1, tr2 = train[train.innings_no == 1], train[train.innings_no == 2]
    t1, t2 = test[test.innings_no == 1], test[test.innings_no == 2]
    exp = "forward: train ≤2024, test 2025–26"
    for kind, label in CHASE_LABELS.items():
        chase = ChaseModel(kind).fit(tr2)
        res.add(exp, label, t2, chase.predict(t2))
        if kind == "logistic_curved":
            first = ProjectedScoreModel(chase).fit(tr1)
            res.add(exp, "Projected score", t1, first.predict(t1))
    no_venue = ChaseModel("logistic_curved", use_venue=False).fit(tr2)
    res.add(exp, CHASE_LABELS["logistic_curved"] + NO_VENUE, t2, no_venue.predict(t2))
    res.add(
        exp,
        "Projected score" + NO_VENUE,
        t1,
        ProjectedScoreModel(no_venue, use_venue=False).fit(tr1).predict(t1),
    )
    no_era = ChaseModel("logistic_curved", use_era=False).fit(tr2)
    res.add(exp, "Logistic + curvature, no era", t2, no_era.predict(t2))
    res.add(
        exp,
        "Projected score, no era",
        t1,
        ProjectedScoreModel(no_era, use_era=False).fit(tr1).predict(t1),
    )
    res.add(exp, "Direct logistic", t1, DirectFirstInningsModel().fit(tr1).predict(t1))


def run_era_stress(df: pd.DataFrame, res: Results) -> None:
    train, test = df[df.season <= ERA_STRESS_TRAIN_END], df[df.season >= 2023]
    exp = "era stress: train ≤2022, test 2023–26"
    for use_era in (True, False):
        wp = fit(train, use_era)
        suffix = "with era adjustment" if use_era else "without era adjustment"
        for inn in (1, 2):
            part = test[test.innings_no == inn]
            res.add(exp, suffix, part, wp.predict(part).wp_before.to_numpy())


def _fit_calibration(raw: np.ndarray, chase_df: pd.DataFrame) -> ChasePhaseCalibration:
    balls_left = (chase_df.scheduled_balls - chase_df.legal_balls_before).clip(lower=1)
    return ChasePhaseCalibration().fit(
        raw,
        balls_left.to_numpy(),
        chase_df.legal_balls_before.to_numpy(),
        chase_df.label.to_numpy(),
    )


def run_loso(
    df: pd.DataFrame, use_venue: bool = True, comparisons: bool = True
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Out-of-season predictions for every ball.

    Pass 1: for each season, fit on all other seasons and predict it (production model
    without phase calibration, plus the comparison chase models).
    Pass 2 (nested): for each season, fit the phase calibration on the pass-1 chase
    predictions of the *other* seasons, and apply it to this season.

    Returns (production predictions, comparison chase predictions). With
    comparisons=False only the production chase model's raw predictions are returned.
    """
    seasons = sorted(df.season.unique())
    chase_rows = df.innings_no == 2
    compare = pd.DataFrame(index=df.index[chase_rows], columns=list(CHASE_LABELS), dtype=float)
    models: dict[int, WinProbability] = {}
    for season in seasons:
        log.info("  LOSO%s: holding out %s", "" if use_venue else NO_VENUE, season)
        train, held = df[df.season != season], df[df.season == season]
        tr2, held2 = train[train.innings_no == 2], held[held.innings_no == 2]
        models[season] = fit(train, use_venue=use_venue)
        production_chase = models[season].chase
        compare.loc[held2.index, CHASE_LABELS["logistic_curved"]] = production_chase.predict(held2)
        if not comparisons:
            continue
        for kind in ("logistic", "gbm"):
            compare.loc[held2.index, CHASE_LABELS[kind]] = (
                ChaseModel(kind, use_venue=use_venue).fit(tr2).predict(held2)
            )

    chase_df = df[chase_rows]
    raw = compare[CHASE_LABELS["logistic_curved"]].to_numpy()
    out = []
    for season in seasons:
        other = (chase_df.season != season).to_numpy()
        models[season].calibration = _fit_calibration(raw[other], chase_df[other])
        out.append(models[season].predict(df[df.season == season]))
    return pd.concat(out).loc[df.index], compare


def score_loso(
    df: pd.DataFrame,
    oos: pd.DataFrame,
    compare: pd.DataFrame,
    res: Results,
    oos_no_venue: pd.DataFrame | None = None,
) -> None:
    exp = "leave-one-season-out"
    for name, select in SUBSETS.items():
        mask = select(df)
        for inn in (1, 2):
            part = df[mask & (df.innings_no == inn)]
            if part.empty:
                continue
            model = PRODUCTION if inn == 2 else "Projected score"
            res.add(exp, model, part, oos.loc[part.index, "wp_before"].to_numpy(), subset=name)
            if oos_no_venue is not None:
                p = oos_no_venue.loc[part.index, "wp_before"].to_numpy()
                res.add(exp, model + NO_VENUE, part, p, subset=name)
            if inn == 2:
                for label in CHASE_LABELS.values():
                    res.add(
                        exp, label, part, compare.loc[part.index, label].to_numpy(), subset=name
                    )


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def famous_game_curves(
    df: pd.DataFrame, oos: pd.DataFrame, con: duckdb.DuckDBPyConnection
) -> list[dict]:
    meta = (
        con.execute(
            """
        select match_id, team_batting_first, team_batting_second, winner, result_type,
               win_by_runs, win_by_wickets, match_date
        from matches where match_id in (select unnest(?))
    """,
            [list(FAMOUS_GAMES)],
        )
        .df()
        .set_index("match_id")
    )
    games = []
    for match_id, title in FAMOUS_GAMES.items():
        g = df[df.match_id == match_id]
        p = oos.loc[g.index]
        if g.empty:
            continue
        m = meta.loc[match_id]
        # x = overs elapsed after the ball; 2nd innings offset by 20 overs.
        overs = g.legal_balls_after / 6 + np.where(g.innings_no == 2, 20, 0)
        wp_first = np.where(g.innings_no == 1, p.wp_after, 1 - p.wp_after)
        start = 1 - p.wp_before.iloc[0] if g.innings_no.iloc[0] == 2 else p.wp_before.iloc[0]
        x = np.concatenate([[0], overs.to_numpy()])
        y = np.concatenate([[start], wp_first])
        if m.result_type == "tie":
            margin = f"tied; {m.winner} won the super over"
        elif pd.notna(m.win_by_runs):
            margin = f"{m.winner} won by {_plural(int(m.win_by_runs), 'run')}"
        else:
            margin = f"{m.winner} won by {_plural(int(m.win_by_wickets), 'wicket')}"
        games.append(
            {
                "title": title,
                "subtitle": margin,
                "team_first": m.team_batting_first,
                "team_second": m.team_batting_second,
                "x": x,
                "wp": y,
                "innings_break": 20,
            }
        )
    return games


def write_reports(res: Results, games: list[dict]) -> None:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    metrics = pd.DataFrame(res.rows)
    metrics.to_csv(REPORT_DIR / "metrics.csv", index=False, float_format="%.4f")

    def curve(exp, inn, subset, model):
        return res.curves[f"{exp}|{inn}|{subset}|{model}"]

    fwd = "forward: train ≤2024, test 2025–26"
    plots.reliability_panels(
        [
            (
                "Chase (2nd innings)",
                {
                    m: curve(fwd, "2nd innings", "all balls", m)
                    for m in ("Gradient boosting (monotonic)", "Logistic + curvature")
                },
            ),
            (
                "1st innings",
                {
                    m: curve(fwd, "1st innings", "all balls", m)
                    for m in ("Direct logistic", "Projected score")
                },
            ),
        ],
        REPORT_DIR / "reliability_test_2025_26.png",
        "Calibration on held-out 2025–26 seasons (trained on 2008–2024)",
    )

    era = "era stress: train ≤2022, test 2023–26"
    plots.reliability_panels(
        [
            (
                INNINGS_NAME[i],
                {
                    m: curve(era, INNINGS_NAME[i], "all balls", m)
                    for m in ("without era adjustment", "with era adjustment")
                },
            )
            for i in (2, 1)
        ],
        REPORT_DIR / "reliability_era_stress.png",
        "Impact Player era (2023–26) predicted by models trained only on 2008–2022",
    )

    loso = "leave-one-season-out"
    chase_models = ("Gradient boosting (monotonic)", PRODUCTION)
    plots.reliability_panels(
        [
            (
                "Close chases, overs 16–20",
                {
                    m: curve(loso, "2nd innings", "close chase, overs 16-20", m)
                    for m in chase_models
                },
            ),
            (
                "Playoff matches · chase",
                {m: curve(loso, "2nd innings", "playoff matches", m) for m in chase_models},
            ),
            (
                "Playoff matches · 1st innings",
                {
                    "Projected score": curve(
                        loso, "1st innings", "playoff matches", "Projected score"
                    )
                },
            ),
        ],
        REPORT_DIR / "reliability_high_leverage.png",
        "Calibration where the Clutch Index needs it most (out-of-season predictions)",
    )

    if any(key.startswith(ICC_CHECK) for key in res.curves):
        plots.reliability_panels(
            [
                (
                    "Chase (2nd innings)",
                    {
                        "IPL, out of season": curve(loso, "2nd innings", "all balls", PRODUCTION),
                        "World Cups, never seen": curve(
                            ICC_CHECK, "2nd innings", "all balls", PRODUCTION
                        ),
                    },
                ),
                (
                    "1st innings",
                    {
                        "IPL, out of season": curve(
                            loso, "1st innings", "all balls", "Projected score"
                        ),
                        "World Cups, never seen": curve(
                            ICC_CHECK, "1st innings", "all balls", "Projected score"
                        ),
                    },
                ),
            ],
            REPORT_DIR / "reliability_world_cups.png",
            "T20 World Cups, scored by the IPL-trained model",
        )

    plots.wp_curves(
        games,
        REPORT_DIR / "wp_curves.png",
        "Sanity check: win probability through famous close finishes",
    )


def score_unseen(df: pd.DataFrame, pred: pd.DataFrame, res: Results, suffix: str = "") -> None:
    """Calibration on competitions the model never trained on."""
    for name in ("all balls", "close chase, overs 16-20", "playoff matches"):
        mask = SUBSETS[name](df)
        for inn in (1, 2):
            part = df[mask & (df.innings_no == inn)]
            if part.empty:
                continue
            model = (PRODUCTION if inn == 2 else "Projected score") + suffix
            res.add(ICC_CHECK, model, part, pred.loc[part.index, "wp_before"].to_numpy(), name)


# The with/without venue table: where the Clutch Index needs the model most.
VENUE_SUBSETS = {
    "all balls": SUBSETS["all balls"],
    "2023+ seasons": SUBSETS["2023+ seasons"],
    "high leverage: close chase, overs 16-20": close_death_chase,
    "playoff matches": SUBSETS["playoff matches"],
}


def venue_comparison(
    df: pd.DataFrame,
    with_venue: pd.DataFrame,
    without: pd.DataFrame,
    label: str,
) -> list[dict]:
    """Brier and calibration error with and without the venue input, on the same balls,
    with a paired match-bootstrap interval on the Brier difference."""
    rows = []
    for name, select in VENUE_SUBSETS.items():
        mask = select(df)
        for inn in (1, 2):
            part = df[mask & (df.innings_no == inn)]
            if part.empty:
                continue
            y = part.label.to_numpy()
            a = with_venue.loc[part.index, "wp_before"].to_numpy(float)
            b = without.loc[part.index, "wp_before"].to_numpy(float)
            diff, lo, hi = brier_difference(a, b, y, part.match_id.to_numpy())
            rows.append(
                {
                    "test": label,
                    "innings": INNINGS_NAME[inn],
                    "subset": name,
                    "matches": int(part.match_id.nunique()),
                    "balls": int(len(part)),
                    "brier_without": brier(b, y),
                    "brier_with": brier(a, y),
                    "brier_change": diff,
                    "brier_change_lo": lo,
                    "brier_change_hi": hi,
                    "ece_without": ece(b, y),
                    "ece_with": ece(a, y),
                }
            )
    return rows


def unseen_summary(res: Results) -> dict | None:
    """Calibration error on World Cup balls next to the IPL's out-of-season figure."""
    rows = pd.DataFrame(res.rows)
    rows = rows[(rows.subset == "all balls") & rows.model.isin([PRODUCTION, "Projected score"])]
    if not (rows.experiment == ICC_CHECK).any():
        return None
    pick = lambda exp, inn: rows[(rows.experiment == exp) & (rows.innings == inn)].iloc[0]  # noqa: E731
    wc = {inn: pick(ICC_CHECK, inn) for inn in INNINGS_NAME.values()}
    ipl = {inn: pick("leave-one-season-out", inn) for inn in INNINGS_NAME.values()}
    return {
        "matches": int(wc["1st innings"].matches),
        "balls": int(sum(r.balls for r in wc.values())),
        # Average gap between predicted and observed win rates (expected calibration error)
        "calibration_error": {
            key: {"world_cups": round(float(wc[inn].ece), 4), "ipl": round(float(ipl[inn].ece), 4)}
            for key, inn in (("chase", "2nd innings"), ("first_innings", "1st innings"))
        },
    }


def write_ball_wp(
    con: duckdb.DuckDBPyConnection,
    df: pd.DataFrame,
    final: pd.DataFrame,
    oos: pd.DataFrame,
    no_venue: pd.DataFrame,
) -> None:
    out = pd.DataFrame(
        {
            "match_id": df.match_id,
            "innings_no": df.innings_no,
            "ball_seq": df.ball_seq,
            "wp_before": final.wp_before.astype(float),
            "wp_after": final.wp_after.astype(float),
            "wp_before_oos": oos.wp_before.astype(float),
            "wp_after_oos": oos.wp_after.astype(float),
            "wp_before_nv": no_venue.wp_before.astype(float),
            "wp_after_nv": no_venue.wp_after.astype(float),
        }
    )
    con.register("ball_wp_df", out)
    con.execute("create or replace table ball_wp as select * from ball_wp_df")
    con.unregister("ball_wp_df")


def train_all(db_path: Path = config.DB_PATH) -> None:
    con = duckdb.connect(str(db_path))
    states = load_states(con)
    train_mask = states.competition == TRAINING_COMPETITION
    df = states[train_mask].reset_index(drop=True)
    unseen = states[~train_mask].reset_index(drop=True)
    log.info("Loaded %d in-scope balls from %d matches", len(df), df.match_id.nunique())

    res = Results([], {})
    log.info("Forward test (train ≤%d, test %s)", TRAIN_END, TEST_SEASONS)
    run_forward(df, res)
    log.info("Era stress test (train ≤%d, test 2023+)", ERA_STRESS_TRAIN_END)
    run_era_stress(df, res)
    log.info("Leave-one-season-out")
    oos, compare = run_loso(df)
    oos_nv, compare_nv = run_loso(df, use_venue=False, comparisons=False)
    score_loso(df, oos, compare, res, oos_no_venue=oos_nv)

    log.info("Fitting final model on all seasons")
    final_model = fit(df)
    final_model.calibration = _fit_calibration(
        compare[CHASE_LABELS["logistic_curved"]].to_numpy(), df[df.innings_no == 2]
    )
    final = final_model.predict(df)
    no_venue_model = fit(df, use_venue=False)
    no_venue_model.calibration = _fit_calibration(
        compare_nv[CHASE_LABELS["logistic_curved"]].to_numpy(), df[df.innings_no == 2]
    )
    coefficients = {
        "chase_per_venue_run": final_model.chase.venue_coefficient(),
        "first_innings_exponent": final_model.first.venue_coefficient(),
    }
    log.info(
        "Venue: chase logit +%.4f per extra par run to come; first-innings runs scale "
        "as factor^%.2f",
        coefficients["chase_per_venue_run"],
        coefficients["first_innings_exponent"],
    )
    if min(coefficients.values()) <= 0:
        raise RuntimeError(f"Venue effect has the wrong sign: {coefficients}")

    log.info("Forward test with and without venue")
    train, test = df[df.season <= TRAIN_END], df[df.season.isin(TEST_SEASONS)]
    fwd = {v: fit(train, use_venue=v).predict(test) for v in (True, False)}
    comparison = venue_comparison(test, fwd[True], fwd[False], "forward: train ≤2024, test 2025–26")
    comparison += venue_comparison(df, oos, oos_nv, "leave-one-season-out")
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(final_model, MODEL_PATH)
    joblib.dump(no_venue_model, NO_VENUE_PATH)
    loso = pd.DataFrame(
        {
            "match_id": df.match_id,
            "innings_no": df.innings_no,
            "ball_seq": df.ball_seq,
            "wp_before_oos": oos.wp_before.astype(float),
            "wp_after_oos": oos.wp_after.astype(float),
        }
    )
    con.register("loso_df", loso)
    con.execute(f"copy loso_df to '{LOSO_PATH}' (format parquet)")
    con.unregister("loso_df")

    unseen_wp = final_model.predict(unseen)
    if len(unseen):
        log.info("Scoring %d World Cup matches the model never saw", unseen.match_id.nunique())
        score_unseen(unseen, unseen_wp, res)
        unseen_nv = no_venue_model.predict(unseen)
        score_unseen(unseen, unseen_nv, res, NO_VENUE)
        comparison += venue_comparison(unseen, unseen_wp, unseen_nv, ICC_CHECK)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(comparison).to_csv(
        REPORT_DIR / "venue_comparison.csv", index=False, float_format="%.5f"
    )
    everything = pd.concat([df, unseen], ignore_index=True)
    write_ball_wp(
        con,
        everything,
        pd.concat([final, unseen_wp], ignore_index=True),
        pd.concat([oos, unseen_wp], ignore_index=True),
        no_venue_model.predict(everything),
    )

    write_reports(res, famous_game_curves(df, oos, con))
    (REPORT_DIR / "model_card.json").write_text(
        json.dumps(
            {
                "trained_on": TRAINING_COMPETITION,
                "trained_on_seasons": [int(df.season.min()), int(df.season.max())],
                "balls": int(len(df)),
                "matches": int(df.match_id.nunique()),
                "chase_model": "era-adjusted logistic regression with curvature terms",
                "phase_calibration": vars(final_model.calibration),
                "first_innings_model": "projected score through the chase model",
                "venue_input": {
                    "chase": "venue_runs = (venue factor - 1) x 160 x balls left / 120",
                    "first_innings": "log(venue factor) in the runs-per-ball forecast",
                    **{k: round(v, 4) for k, v in coefficients.items()},
                },
                "world_cup_check": unseen_summary(res),
            },
            indent=2,
        )
    )
    con.close()
    log.info("Wrote %s", REPORT_DIR.relative_to(config.PIPELINE_DIR))


def score_all(db_path: Path = config.DB_PATH) -> None:
    """Score every in-scope ball with the saved model, without refitting anything.

    Used after the database is rebuilt with new matches from a competition the model
    never trains on (a new tournament or edition): those balls get the final model's
    win probabilities, as World Cup balls always have. Training-competition balls get
    the same final and out-of-season values `make model` wrote; if any of them is new
    (a new IPL season), the model has to be retrained instead.
    """
    if not (MODEL_PATH.exists() and LOSO_PATH.exists() and NO_VENUE_PATH.exists()):
        raise FileNotFoundError("No saved model: run `make model` first.")
    con = duckdb.connect(str(db_path))
    states = load_states(con)
    model = joblib.load(MODEL_PATH)
    pred = model.predict(states)
    key = ["match_id", "innings_no", "ball_seq"]
    saved = con.execute(
        "select match_id, innings_no, ball_seq, wp_before_oos, wp_after_oos from read_parquet(?)",
        [str(LOSO_PATH)],
    ).df()
    loso = states[key].merge(saved, on=key, how="left")
    trained = (states.competition == TRAINING_COMPETITION).to_numpy()
    missing = trained & loso.wp_before_oos.isna().to_numpy()
    if missing.any():
        raise RuntimeError(
            f"{int(missing.sum())} {TRAINING_COMPETITION} balls have no out-of-season win "
            "probability: new training data. Run `make model` to retrain."
        )
    oos = pd.DataFrame(
        {
            "wp_before": np.where(trained, loso.wp_before_oos, pred.wp_before),
            "wp_after": np.where(trained, loso.wp_after_oos, pred.wp_after),
        }
    )
    for comp, part in states[~trained].groupby("competition"):
        log.info("Scored %d %s matches the model never saw", part.match_id.nunique(), comp)
    write_ball_wp(con, states, pred, oos, joblib.load(NO_VENUE_PATH).predict(states))
    con.close()
