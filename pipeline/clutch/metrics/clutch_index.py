"""Clutch Index: knockout WPA, adjusted for sample size and put on a 0-100 scale.

Step 1. Knockout WPA per ball (raw)
    Total win probability a player added in knockout matches, divided by the knockout
    balls they faced (batters) or bowled (bowlers).

Step 2. Credibility weighting (sample-size adjustment)
    A batter who faced 40 knockout balls could look brilliant or awful by luck alone.
    So each player's rate is blended with the average for their role:

        adjusted rate = Z x player's rate + (1 - Z) x role average
        Z             = balls / (balls + K)

    K is the number of balls at which a player's own record and the average get equal
    weight. It comes from the data (Buhlmann credibility): K = (ball-to-ball noise) /
    (real differences between players). The noise is measured on knockout balls, the
    real spread between players on every ball they've played, where samples are big
    enough to see it.

    For international cricket that spread is measured only among players who have played
    an international knockout. Group games include Associate nations, and the gap between
    their players and the Test nations' would otherwise make knockout players look far
    more different from each other than they are, and shrink their records too little.

Step 3. Per innings
    adjusted rate x the player's knockout balls per innings, i.e. the win probability
    they typically add in a knockout. An opener facing 25 balls a game gets more chances
    to swing a match than a No. 8, and that counts.

Step 4. The 0-100 index
    index = 50 + 15 x (adjusted WPA per knockout innings / spread among qualified players)
    clipped to 0-100. 50 means exactly average: no win probability added. The spread is
    the standard deviation among qualified players (MIN_INNINGS knockout innings), so
    about two-thirds of them land between 35 and 65.

Each pool of competitions (seeds/pools.csv) is indexed on its own: IPL players against
IPL players, international players (T20 World Cup and Asia Cup T20 together) against
international players. International tournaments have only a few knockouts each, so
their spread and percentiles use players with 3 knockout innings rather than the IPL's 6.

Quadrants put knockout WPA per innings (y) against league WPA per innings (x), both
adjusted the same way, split at zero (average).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from clutch.competitions import pools

DEFAULT_MIN_INNINGS = 6
# Per pool, from seeds/pools.csv. TALENT_POOL: whose records measure the real spread
# between players, everyone or only players with a knockout innings (see Step 2).
MIN_INNINGS = {k: p.min_innings for k, p in pools().items()}
TALENT_POOL = {k: p.talent_pool for k, p in pools().items()}
HIGH_LEVERAGE = 1.5
INDEX_CENTER = 50.0
INDEX_SCALE = 15.0
KNOCKOUT_SPLITS = ("playoff", "elimination")

QUADRANTS = {
    (True, True): "big_game_hunter",
    (False, True): "rise_to_the_occasion",
    (True, False): "flat_track_bully",
    (False, False): "quiet_in_big_games",
}
QUADRANT_LABELS = {
    "big_game_hunter": "Big-Game Hunter",
    "rise_to_the_occasion": "Rises to the Occasion",
    "flat_track_bully": "Flat-Track Bully",
    "quiet_in_big_games": "Quiet in Big Games",
}


@dataclass(frozen=True)
class Credibility:
    """Blend each player's per-ball rate with the role average, weighted by balls."""

    mu: float  # role average WPA per ball (what small samples are pulled toward)
    sigma2: float  # ball-to-ball variance within a player
    tau2: float  # variance of true per-ball rates between players

    @property
    def k(self) -> float:
        return self.sigma2 / self.tau2

    def weight(self, balls) -> np.ndarray:
        balls = np.asarray(balls, dtype=float)
        return balls / (balls + self.k)

    def shrink(self, rate, balls) -> np.ndarray:
        rate = np.nan_to_num(np.asarray(rate, dtype=float))
        return self.mu + self.weight(balls) * (rate - self.mu)


def within_variance(values: np.ndarray, groups: np.ndarray) -> float:
    """Pooled variance of values around their own group's mean."""
    df = pd.DataFrame({"v": values, "g": groups})
    dev = df.v - df.groupby("g").v.transform("mean")
    return float((dev**2).sum() / (len(df) - df.g.nunique()))


def between_variance(rates: np.ndarray, balls: np.ndarray, sigma2: float) -> float:
    """Buhlmann-Straub estimate of the variance of true per-ball rates between players.

    The spread of observed rates overstates the real spread, because small samples
    scatter by chance; the (P - 1) x sigma2 term removes that chance part.
    """
    rates = np.asarray(rates, dtype=float)
    n = np.asarray(balls, dtype=float)
    total = n.sum()
    mu = (n * rates).sum() / total
    excess = (n * (rates - mu) ** 2).sum() - (len(n) - 1) * sigma2
    tau2 = excess / (total - (n**2).sum() / total)
    # A spread of zero would mean "everyone is identical": fall back to a tiny positive
    # value so the formula still works (and shrinks almost completely).
    return float(max(tau2, 1e-12))


def fit_credibility(
    split_balls: pd.DataFrame, all_rates: pd.DataFrame, wpa_col: str = "wpa"
) -> Credibility:
    """split_balls: one row per player-ball in the split (player_id, wpa_col).
    all_rates: one row per player over all matches (balls, wpa_col) for the talent spread.
    """
    sigma2_split = within_variance(split_balls[wpa_col].to_numpy(), split_balls.player_id)
    mu = float(split_balls[wpa_col].mean())
    # The spread between players is measured on all matches, where samples are large;
    # its noise term uses all-match ball variance (passed in as all_rates.attrs).
    tau2 = between_variance(
        (all_rates[wpa_col] / all_rates.balls).to_numpy(),
        all_rates.balls.to_numpy(),
        all_rates.attrs["sigma2"],
    )
    return Credibility(mu=mu, sigma2=sigma2_split, tau2=tau2)


def adjusted_per_innings(
    splits: pd.DataFrame, cred: Credibility, wpa_col: str = "wpa"
) -> pd.DataFrame:
    """Adds raw/adjusted rates for one split's rows (player_id, innings, balls, wpa_col)."""
    out = splits.copy()
    out["raw_per_ball"] = out[wpa_col] / out.balls
    out["raw_per_innings"] = out[wpa_col] / out.innings
    out["weight"] = cred.weight(out.balls)
    out["adj_per_ball"] = cred.shrink(out.raw_per_ball, out.balls)
    out["adj_per_innings"] = out.adj_per_ball * out.balls / out.innings
    return out


def to_index(values, spread: float) -> np.ndarray:
    return np.clip(INDEX_CENTER + INDEX_SCALE * np.asarray(values, float) / spread, 0, 100)


def quadrant(league_per_innings, knockout_per_innings) -> np.ndarray:
    good_league = np.asarray(league_per_innings, float) > 0
    good_knockout = np.asarray(knockout_per_innings, float) > 0
    return np.array([QUADRANTS[(a, b)] for a, b in zip(good_league, good_knockout, strict=True)])


@dataclass
class IndexResult:
    table: pd.DataFrame  # one row per player x role x split
    params: dict  # per role x split: mu, sigma2, tau2, k, spread


def compute_index(
    player_balls: pd.DataFrame,
    player_splits: pd.DataFrame,
    wpa_col: str = "wpa",
    min_innings: int = DEFAULT_MIN_INNINGS,
    talent_pool: str = "all",
) -> IndexResult:
    """Clutch Index for every player with knockout innings, per role and knockout split.

    player_balls:  player_id, role, stage, is_elimination, wpa_col  (one row per credit)
    player_splits: player_id, role, split, innings, balls, wpa_col  (one competition)
    """
    rows, params = [], {}
    for role in ("bat", "bowl"):
        pb = player_balls[player_balls.role == role]
        ps = player_splits[player_splits.role == role]
        all_rates = ps[ps.split == "all"].copy()
        if talent_pool == "knockout":
            knockout_players = ps.player_id[ps.split.isin(KNOCKOUT_SPLITS)].unique()
            all_rates = all_rates[all_rates.player_id.isin(knockout_players)].copy()
        all_rates.attrs["sigma2"] = within_variance(pb[wpa_col].to_numpy(), pb.player_id)

        league = ps[ps.split == "league"]
        league_cred = fit_credibility(pb[pb.stage == "league"], all_rates, wpa_col)
        league = adjusted_per_innings(league, league_cred, wpa_col).set_index("player_id")

        for split in KNOCKOUT_SPLITS:
            in_split = pb.stage == "playoff" if split == "playoff" else pb.is_elimination
            cred = fit_credibility(pb[in_split], all_rates, wpa_col)
            ko = adjusted_per_innings(ps[ps.split == split], cred, wpa_col)
            qualified = ko.innings >= min_innings
            spread = float(ko.adj_per_innings[qualified].std(ddof=1))
            ko["index"] = to_index(ko.adj_per_innings, spread)
            ko["qualified"] = qualified
            ko["percentile"] = np.nan
            ko.loc[qualified, "percentile"] = (
                ko.loc[qualified, "index"].rank(pct=True, method="average") * 100
            )
            lg = league.reindex(ko.player_id)
            ko["league_innings"] = lg.innings.fillna(0).to_numpy()
            ko["league_per_innings"] = lg.adj_per_innings.fillna(0).to_numpy()
            ko["league_raw_per_innings"] = lg.raw_per_innings.to_numpy()
            ko["quadrant"] = quadrant(ko.league_per_innings, ko.adj_per_innings)
            ko["role"], ko["split"] = role, split
            rows.append(ko)
            params[f"{role}/{split}"] = {
                "mu_per_ball": cred.mu,
                "sigma2_per_ball": cred.sigma2,
                "tau2_per_ball": cred.tau2,
                "k_balls": cred.k,
                "index_spread_per_innings": spread,
                "league_k_balls": league_cred.k,
            }
    return IndexResult(pd.concat(rows, ignore_index=True), params)
