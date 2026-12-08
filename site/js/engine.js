// The Clutch Index, recomputed in the browser for any set of competitions and seasons.
//
// The pipeline exports additive per-season totals (data/cells.json). For the competitions
// and seasons picked in the filters, this sums them and runs the same steps as
// pipeline/clutch/metrics/clutch_index.py: credibility-weight each player's knockout WPA
// toward the role average, scale to 0-100 by the spread among qualified players in the
// pool, and place each player in a quadrant. With every competition and season selected
// it reproduces players.json exactly (pipeline/tests/test_engine_parity.py checks).

const CENTER = 50;
const SCALE = 15;
const BUCKETS = { league: ["L"], playoff: ["P", "E"], elimination: ["E"], all: ["L", "P", "E", "O"] };
const SUMS = ["innings", "balls", "wpa", "wpa_sq", "runs", "balls_faced", "dismissals",
  "hl_balls", "hl_balls_faced", "hl_runs", "ll_balls_faced", "ll_runs"];

/** Python's round(): halves go to the even neighbour, so 52.5 -> 52 as in the pipeline. */
export function roundHalfEven(x) {
  const r = Math.round(x);
  return Math.abs(x % 1) === 0.5 && r % 2 !== 0 ? r - 1 : r;
}

// Derived while summing: balls on flat pitches (the quadrant tooltip's share).
const TOTALS = [...SUMS, "flat_balls"];
const zero = () => Object.fromEntries(TOTALS.map((f) => [f, 0]));
function add(into, from) {
  for (const f of TOTALS) into[f] += from[f];
  return into;
}
const sumBuckets = (buckets, split) => BUCKETS[split].reduce((acc, b) => (buckets[b] ? add(acc, buckets[b]) : acc), zero());

/** Pooled variance of ball WPA around each player's own mean (within_variance). */
function withinVariance(totals) {
  let ss = 0, n = 0, groups = 0;
  for (const t of totals) {
    if (!t.balls) continue;
    ss += t.wpa_sq - (t.wpa * t.wpa) / t.balls;
    n += t.balls;
    groups += 1;
  }
  return ss / (n - groups);
}

/** Buhlmann-Straub variance of true per-ball rates between players (between_variance). */
function betweenVariance(totals, sigma2) {
  const rows = totals.filter((t) => t.balls);
  const total = rows.reduce((s, t) => s + t.balls, 0);
  const mu = rows.reduce((s, t) => s + t.wpa, 0) / total;
  const excess = rows.reduce((s, t) => s + t.balls * (t.wpa / t.balls - mu) ** 2, 0) - (rows.length - 1) * sigma2;
  const tau2 = excess / (total - rows.reduce((s, t) => s + t.balls ** 2, 0) / total);
  return Math.max(tau2, 1e-12);
}

function credibility(totals, tau2) {
  const balls = totals.reduce((s, t) => s + t.balls, 0);
  const mu = totals.reduce((s, t) => s + t.wpa, 0) / balls;
  const sigma2 = withinVariance(totals);
  const k = sigma2 / tau2;
  return { mu, sigma2, tau2, k, weight: (n) => n / (n + k) };
}

function adjust(t, cred) {
  const rawPerBall = t.balls ? t.wpa / t.balls : 0;
  const weight = cred.weight(t.balls);
  const adjPerBall = cred.mu + weight * (rawPerBall - cred.mu);
  return { weight, adjPerBall, adjPerInnings: (adjPerBall * t.balls) / t.innings, rawPerInnings: t.wpa / t.innings };
}

function std(values) {
  if (values.length < 2) return NaN;
  const m = values.reduce((a, b) => a + b, 0) / values.length;
  return Math.sqrt(values.reduce((s, v) => s + (v - m) ** 2, 0) / (values.length - 1));
}

/** Percent rank with ties averaged, as pandas rank(pct=True, method="average") x 100. */
export function percentRank(value, values) {
  let below = 0, equal = 0;
  for (const v of values) {
    if (v < value) below += 1;
    else if (v === value) equal += 1;
  }
  return ((below + (equal + 1) / 2) / values.length) * 100;
}

/** Strike rate or economy, overall and on high-leverage balls (export.rate_stats). */
export function rateStats(t, role, minBalls) {
  const { balls_faced: balls, hl_balls_faced: hl, ll_balls_faced: ll } = t;
  if (role === "bat") {
    const hlRate = hl >= minBalls ? (100 * t.hl_runs) / hl : null;
    const llRate = ll >= minBalls ? (100 * t.ll_runs) / ll : null;
    return {
      strike_rate: balls ? (100 * t.runs) / balls : null,
      high_leverage_strike_rate: hlRate,
      high_leverage_balls: hl,
      pressure_gap: hlRate && llRate ? hlRate / llRate - 1 : null,
    };
  }
  const hlRate = hl >= minBalls ? (6 * t.hl_runs) / hl : null;
  const llRate = ll >= minBalls ? (6 * t.ll_runs) / ll : null;
  return {
    economy: balls ? (6 * t.runs) / balls : null,
    high_leverage_economy: hlRate,
    high_leverage_balls: hl,
    pressure_gap: hlRate && llRate ? 1 - hlRate / llRate : null,
  };
}

const quadrantOf = (league, knockout) => knockout > 0
  ? (league > 0 ? "big_game_hunter" : "rise_to_the_occasion")
  : (league > 0 ? "flat_track_bully" : "quiet_in_big_games");

export function createEngine(cells, meta) {
  const col = Object.fromEntries(cells.fields.map((f, i) => [f, i]));
  const mcol = Object.fromEntries(cells.match_fields.map((f, i) => [f, i]));
  const poolOf = Object.fromEntries(meta.competitions.map((c) => [c.key, c.pool]));
  const pools = Object.fromEntries(meta.pools.map((p) => [p.key, p]));
  const minHl = meta.index.min_high_leverage_balls;
  const seasons = [...new Set(cells.rows.map((r) => r[col.season]))].sort((a, b) => a - b);
  const flat = cells.pitches.indexOf("flat");
  const cache = new Map();

  // f.venues: venue keys ([] or missing = every ground); f.pitches: pitch labels (missing =
  // all three). withPitch = false ignores the pitch filter (the card's flat vs tough tile).
  const inView = (f, row, c, withPitch = true) => f.comps.includes(cells.competitions[row[c.competition]])
    && row[c.season] >= f.from && row[c.season] <= f.to
    && (!f.venues?.length || f.venues.includes(cells.venues[row[c.venue]]))
    && (!withPitch || !f.pitches || f.pitches.includes(cells.pitches[row[c.pitch]]));

  /** Per pool and role: player id -> { L, P, E, O } bucket totals for the view. */
  function totals(f) {
    const out = {};
    for (const r of cells.rows) {
      if (!inView(f, r, col)) continue;
      const pool = poolOf[cells.competitions[r[col.competition]]];
      const byPlayer = ((out[pool] ??= {})[r[col.role]] ??= new Map());
      const id = cells.players[r[col.player]];
      if (!byPlayer.has(id)) byPlayer.set(id, {});
      const buckets = byPlayer.get(id);
      const t = (buckets[r[col.bucket]] ??= zero());
      for (const field of SUMS) t[field] += r[col[field]];
      if (r[col.pitch] === flat) t.flat_balls += r[col.balls];
    }
    return out;
  }

  /**
   * The index for one view: { [pool]: { bat, bowl } }, each a Map of player id to
   * { stats, league, all, adjPerBall, balls, leagueAdjPerBall, leagueBalls }.
   * f: { comps: [competition keys], from, to, split }.
   */
  function compute(f) {
    const key = JSON.stringify([f.comps, f.from, f.to, f.split, f.venues ?? [], f.pitches ?? null]);
    if (cache.has(key)) return cache.get(key);
    const result = {};
    for (const [pool, roles] of Object.entries(totals(f))) {
      const settings = pools[pool];
      result[pool] = {};
      for (const [role, players] of Object.entries(roles)) {
        const rows = [...players].map(([id, buckets]) => ({
          id, all: sumBuckets(buckets, "all"), league: sumBuckets(buckets, "league"),
          ko: sumBuckets(buckets, f.split), playoff: sumBuckets(buckets, "playoff"),
        }));
        const talent = settings.talent_pool === "knockout" ? rows.filter((r) => r.playoff.balls) : rows;
        const tau2 = betweenVariance(talent.map((r) => r.all), withinVariance(rows.map((r) => r.all)));
        const leagueCred = credibility(rows.map((r) => r.league).filter((t) => t.balls), tau2);
        const koRows = rows.filter((r) => r.ko.balls);
        const out = new Map();
        result[pool][role] = out;
        if (!koRows.length) continue;
        const cred = credibility(koRows.map((r) => r.ko), tau2);
        for (const r of koRows) {
          r.adj = adjust(r.ko, cred);
          r.leagueAdj = r.league.balls ? adjust(r.league, leagueCred) : null;
        }
        const qualified = koRows.filter((r) => r.ko.innings >= settings.min_innings);
        const spread = std(qualified.map((r) => r.adj.adjPerInnings));
        const indexOf = (v) => Math.min(100, Math.max(0, CENTER + (SCALE * v) / spread));
        const qualifiedIndex = qualified.map((r) => indexOf(r.adj.adjPerInnings));
        for (const r of koRows) {
          const index = indexOf(r.adj.adjPerInnings);
          const leaguePerInnings = r.leagueAdj?.adjPerInnings ?? 0;
          out.set(r.id, {
            index,
            balls: r.ko.balls,
            adjPerBall: r.adj.adjPerBall,
            leagueAdjPerBall: r.leagueAdj?.adjPerBall ?? 0,
            leagueBalls: r.league.balls,
            flatBalls: r.ko.flat_balls,
            stats: {
              innings: r.ko.innings,
              balls: r.ko.balls,
              flat_share: r.ko.balls ? r.ko.flat_balls / r.ko.balls : null,
              runs: r.ko.runs,
              dismissals: r.ko.dismissals,
              wpa: r.ko.wpa,
              wpa_per_innings: r.adj.rawPerInnings,
              adj_wpa_per_innings: r.adj.adjPerInnings,
              credibility_weight: r.adj.weight,
              clutch_index: roundHalfEven(index),
              clutch_index_range: [null, null],
              percentile: r.ko.innings >= settings.min_innings
                ? roundHalfEven(percentRank(index, qualifiedIndex)) : null,
              quadrant: quadrantOf(leaguePerInnings, r.adj.adjPerInnings),
              league_adj_wpa_per_innings: leaguePerInnings,
              ...rateStats(r.ko, role, minHl),
            },
            league: r.league.innings ? {
              innings: r.league.innings, balls: r.league.balls, runs: r.league.runs, wpa: r.league.wpa,
              wpa_per_innings: r.league.wpa / r.league.innings, ...rateStats(r.league, role, minHl),
            } : null,
            all: {
              innings: r.all.innings, balls: r.all.balls, runs: r.all.runs, wpa: r.all.wpa,
              wpa_per_innings: r.all.wpa / r.all.innings, ...rateStats(r.all, role, minHl),
            },
          });
        }
      }
    }
    cache.set(key, result);
    return result;
  }

  /** Per pool: player id -> { L, P, E, O } matches played in any role (all-rounder view). */
  function matches(f) {
    const out = {};
    for (const r of cells.matches) {
      if (!inView(f, r, mcol)) continue;
      const pool = poolOf[cells.competitions[r[mcol.competition]]];
      const byPlayer = (out[pool] ??= new Map());
      const id = cells.players[r[mcol.player]];
      const m = byPlayer.get(id) ?? {};
      m[r[mcol.bucket]] = (m[r[mcol.bucket]] ?? 0) + r[mcol.matches];
      byPlayer.set(id, m);
    }
    return out;
  }

  /** Player id -> set of teams they played for in the view's competitions and seasons. */
  function teams(f) {
    const out = new Map();
    for (const r of cells.matches) {
      if (!inView(f, r, mcol)) continue;
      const id = cells.players[r[mcol.player]];
      if (!out.has(id)) out.set(id, new Set());
      out.get(id).add(cells.teams[r[mcol.team]]);
    }
    return out;
  }

  /** Every team in the given competitions (and seasons), alphabetical. */
  function teamList(f) {
    const set = new Set();
    for (const r of cells.matches) {
      if (inView(f, r, mcol)) set.add(cells.teams[r[mcol.team]]);
    }
    return [...set].sort((a, b) => a.localeCompare(b));
  }

  /**
   * WPA on each kind of pitch, ignoring the pitch filter: per pool, player id ->
   * { bat, bowl, matches } -> { flat, balanced, bowler_friendly } -> { innings, balls, wpa,
   * wpa_sq } (matches: { matches }). Every stage, for the Clutch Card's pitch tile.
   */
  function pitchSplit(f) {
    const key = JSON.stringify(["pitch", f.comps, f.from, f.to, f.venues ?? []]);
    if (cache.has(key)) return cache.get(key);
    const out = {};
    const slot = (pool, id, kind, pitch) => {
      const byPlayer = (out[pool] ??= new Map());
      if (!byPlayer.has(id)) byPlayer.set(id, { bat: {}, bowl: {}, matches: {} });
      return (byPlayer.get(id)[kind][pitch] ??= { innings: 0, balls: 0, wpa: 0, wpa_sq: 0, matches: 0 });
    };
    for (const r of cells.rows) {
      if (!inView(f, r, col, false)) continue;
      const t = slot(poolOf[cells.competitions[r[col.competition]]], cells.players[r[col.player]], r[col.role],
        cells.pitches[r[col.pitch]]);
      for (const field of ["innings", "balls", "wpa", "wpa_sq"]) t[field] += r[col[field]];
    }
    for (const r of cells.matches) {
      if (!inView(f, r, mcol, false)) continue;
      slot(poolOf[cells.competitions[r[mcol.competition]]], cells.players[r[mcol.player]], "matches",
        cells.pitches[r[mcol.pitch]]).matches += r[mcol.matches];
    }
    cache.set(key, out);
    return out;
  }

  return { compute, matches, teams, teamList, pitchSplit, venues: cells.venues, seasons, matchBuckets: BUCKETS };
}
