import { LEAGUE_LABEL, POOL_LABEL, POOLS, ROLE, esc, initials, num, ordinal, pct, rel } from "./util.js";

function tile(label, value, sample = "") {
  return `<div class="tile"><div class="k">${label}</div>
    <div class="v${value === "—" ? " na" : ""}">${value}</div>
    ${sample ? `<div class="k">${sample}</div>` : ""}</div>`;
}

/** Strike rate (batters) or economy (bowlers) on high-leverage balls, from all-match stats. */
function rateTile(role, all) {
  const rate = role === "bat" ? all?.high_leverage_strike_rate : all?.high_leverage_economy;
  return tile(role === "bat" ? "SR, high leverage" : "Economy, high leverage",
    rate == null ? "—" : num(rate, role === "bat" ? 1 : 2), all ? `${all.high_leverage_balls} balls · all matches` : "");
}

// The flat vs tough pitches note needs a real gap: both sides at least this many innings,
// a gap of at least 3 points of WPA per innings, and at least two standard errors. "Damage"
// needs the better side to add at least 1 point per innings.
const PITCH_NOTE = { innings: 8, gap: 0.03, z: 2, positive: 0.01 };

/**
 * A player's WPA on flat and on bowler-friendly ("tough") pitches, from the engine's
 * pitchSplit for one pool. role "all" adds batting and bowling per match. Every stage of
 * the view, so the samples are big enough to say something.
 */
export function pitchEntry(engine, f, pool, role, id) {
  const mine = engine.pitchSplit(f)[pool]?.get(id);
  if (!mine) return null;
  const side = (pitch) => {
    const parts = role === "all" ? [mine.bat[pitch], mine.bowl[pitch]] : [mine[role][pitch]];
    const t = parts.filter(Boolean);
    const n = role === "all" ? mine.matches[pitch]?.matches ?? 0 : t.reduce((s, x) => s + x.innings, 0);
    const wpa = t.reduce((s, x) => s + x.wpa, 0);
    const balls = t.reduce((s, x) => s + x.balls, 0);
    const sq = t.reduce((s, x) => s + x.wpa_sq, 0);
    // Standard error of WPA per innings, treating balls as independent around their mean.
    const se = n && balls ? Math.sqrt(Math.max(0, sq - (wpa * wpa) / balls)) / n : null;
    return { n, wpa, rate: n ? wpa / n : null, se };
  };
  return { role, flat: side("flat"), tough: side("bowler_friendly") };
}

const PITCH_NAME = { flat: "flat pitches", tough: "bowler-friendly pitches" };

/** The one-line note, when the gap between flat and tough pitches is big enough to mean something. */
export function pitchNote(p) {
  if (!p || p.flat.n < PITCH_NOTE.innings || p.tough.n < PITCH_NOTE.innings) return null;
  const gap = p.flat.rate - p.tough.rate;
  const se = Math.hypot(p.flat.se ?? 0, p.tough.se ?? 0);
  if (Math.abs(gap) < PITCH_NOTE.gap || !se || Math.abs(gap) / se < PITCH_NOTE.z) return null;
  const [better, worse] = gap > 0 ? ["flat", "tough"] : ["tough", "flat"];
  // "Damage" only when they actually add win probability there; otherwise it's a weakness.
  return p[better].rate >= PITCH_NOTE.positive
    ? `Does most of their damage on ${PITCH_NAME[better]}.`
    : `Struggles more on ${PITCH_NAME[worse]} than on ${PITCH_NAME[better].replace(" pitches", " ones")}.`;
}

function pitchTile(p, unit) {
  if (!p) return tile("Flat vs tough pitches", "—", "No data");
  const value = (s) => (s.n ? pct(s.rate) : "—");
  return `<div class="tile pitch-tile" title="WPA per ${unit} on Flat vs Bowler-friendly pitches, every stage">
    <div class="k">Flat vs tough pitches</div>
    <div class="v split-v"><span>${value(p.flat)}</span><span class="vs">vs</span><span>${value(p.tough)}</span></div>
    <div class="k">WPA per ${unit} · ${p.flat.n} vs ${p.tough.n} ${unit === "match" ? "matches" : "innings"}, all stages</div></div>`;
}

/**
 * A Clutch Card. entry: { player, competition (pool), stats (knockout split), quadrant,
 * pools: { [pool]: knockout stats }, league, all } plus, for all-rounders, bat and bowl
 * (all-match stats per role). options.focus: a player slug, to offer a "Focus" button;
 * options.inView: pools the dashboard's filters include (others read "Not in view").
 * entry.pitch: pitchEntry() for the flat vs tough pitches tile.
 */
export function clutchCard(entry, { role, split }, meta, options = {}) {
  const { player, competition, stats, quadrant, pools = {}, league, all } = entry;
  const path = `#/player/${esc(player.slug)}?${role === "all" ? "" : `role=${role}&`}split=${split}&comp=${esc(competition)}`;
  const [lo, hi] = stats.clutch_index_range ?? [];
  const unit = stats.per === "match" ? "match" : "innings";
  const units = stats.per === "match" ? "matches" : "innings";
  const where = `${competition === "ipl" ? "IPL" : POOL_LABEL[competition].toLowerCase()} knockout`;
  const summary = league
    ? `Averages ${pct(stats.wpa_per_innings)} WPA per ${where} ${unit} across ${stats.innings} ${units}, compared with ${pct(league.wpa_per_innings)} in ${LEAGUE_LABEL[competition]}.`
    : `Averages ${pct(stats.wpa_per_innings)} WPA per ${where} ${unit} across ${stats.innings} ${units}.`;
  const percentile = stats.percentile == null ? "Percentile unavailable"
    : `${ordinal(stats.percentile)} percentile${stats.percentile_of ? ` of the ${stats.percentile_of} ${POOL_LABEL[competition]} ${stats.percentile_of === 1 ? "player" : "players"} shown` : ""}`;
  return `<aside class="card" aria-label="Clutch Card for ${esc(player.name)}">
    <div class="card-top"><span class="card-kicker">Clutch Card</span>
      <span class="badge ${esc(quadrant)}">${esc(meta.quadrants[quadrant])}</span></div>
    <div class="who"><div class="avatar" aria-hidden="true">${esc(initials(player.name))}</div>
      <div><h3><a href="${path}">${esc(player.name)}</a></h3>
      <div class="sub">${ROLE[role]} · ${stats.innings} ${POOL_LABEL[competition]} knockout ${units}</div></div></div>
    <div class="score"><span class="score-num">${stats.clutch_index}</span>
      <span class="score-label">${POOL_LABEL[competition]} Clutch Index
      <br>${percentile}
      ${lo == null || hi == null ? "" : `<br>Estimated range ${lo}–${hi}`}</span></div>
    <div class="tiles">
      ${POOLS.map((key) => {
        const ko = pools[key];
        const missing = options.inView && !options.inView.includes(key) ? "Not in view" : "No data";
        return tile(`${POOL_LABEL[key]} knockouts`, ko ? `${pct(ko.wpa_per_innings)} WPA` : "—",
          ko ? `Raw · ${ko.innings} ${units}` : missing);
      }).join("")}
      ${role === "all" ? rateTile("bat", entry.bat) + rateTile("bowl", entry.bowl) : `${rateTile(role, all)}
      ${tile("Pressure gap", all?.pressure_gap == null ? "—" : rel(all.pressure_gap),
        all?.pressure_gap == null ? "" : "High vs lower leverage")}`}
      ${pitchTile(entry.pitch, unit)}
    </div>
    <p class="card-note">${summary}</p>
    ${pitchNote(entry.pitch) ? `<p class="card-note pitch-note">${esc(pitchNote(entry.pitch))}</p>` : ""}
    <div class="card-actions">
      ${options.focus ? `<button type="button" class="button" data-focus="${esc(options.focus)}">Focus on chart</button>` : ""}
      <button type="button" class="button" data-share="${path}">Share card</button>
      <span class="share-status" role="status" hidden></span>
    </div>
  </aside>`;
}
