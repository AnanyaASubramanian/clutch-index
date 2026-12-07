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

/**
 * A Clutch Card. entry: { player, competition (pool), stats (knockout split), quadrant,
 * pools: { [pool]: knockout stats }, league, all } plus, for all-rounders, bat and bowl
 * (all-match stats per role). options.focus: a player slug, to offer a "Focus" button;
 * options.inView: pools the dashboard's filters include (others read "Not in view").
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
    </div>
    <p class="card-note">${summary}</p>
    <div class="card-actions">
      ${options.focus ? `<button type="button" class="button" data-focus="${esc(options.focus)}">Focus on chart</button>` : ""}
      <button type="button" class="button" data-share="${path}">Share card</button>
      <span class="share-status" role="status" hidden></span>
    </div>
  </aside>`;
}
