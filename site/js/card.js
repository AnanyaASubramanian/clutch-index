import { LEAGUE_LABEL, POOL_LABEL, POOLS, ROLE, esc, initials, num, ordinal, pct, rel, statsFor } from "./util.js";

function tile(label, value, sample = "") {
  return `<div class="tile"><div class="k">${label}</div>
    <div class="v${value === "—" ? " na" : ""}">${value}</div>
    ${sample ? `<div class="k">${sample}</div>` : ""}</div>`;
}

/** options.focus: a player slug, to offer a "Focus" button that shows only them on the chart. */
export function clutchCard({ player, competition, stats, quadrant }, { role, split }, meta, options = {}) {
  const path = `#/player/${esc(player.slug)}?role=${role}&split=${split}&comp=${esc(competition)}`;
  const [lo, hi] = stats.clutch_index_range ?? [];
  const league = statsFor(player, role, "league", competition);
  const all = statsFor(player, role, "all", competition);
  const rate = role === "bat" ? all?.high_leverage_strike_rate : all?.high_leverage_economy;
  const pressureSample = all ? `${all.high_leverage_balls} balls · all matches` : "";
  const where = `${competition === "ipl" ? "IPL" : POOL_LABEL[competition].toLowerCase()} knockout`;
  const summary = league
    ? `Averages ${pct(stats.wpa_per_innings)} WPA per ${where} innings across ${stats.innings} innings, compared with ${pct(league.wpa_per_innings)} in ${LEAGUE_LABEL[competition]}.`
    : `Averages ${pct(stats.wpa_per_innings)} WPA per ${where} innings across ${stats.innings} innings.`;
  return `<aside class="card" aria-label="Clutch Card for ${esc(player.name)}">
    <div class="card-top"><span class="card-kicker">Clutch Card</span>
      <span class="badge ${esc(quadrant)}">${esc(meta.quadrants[quadrant])}</span></div>
    <div class="who"><div class="avatar" aria-hidden="true">${esc(initials(player.name))}</div>
      <div><h3><a href="${path}">${esc(player.name)}</a></h3>
      <div class="sub">${ROLE[role]} · ${stats.innings} ${POOL_LABEL[competition]} knockout innings</div></div></div>
    <div class="score"><span class="score-num">${stats.clutch_index}</span>
      <span class="score-label">${POOL_LABEL[competition]} Clutch Index
      <br>${stats.percentile == null ? "Percentile unavailable" : `${ordinal(stats.percentile)} percentile`}
      ${lo == null || hi == null ? "" : `<br>Estimated range ${lo}–${hi}`}</span></div>
    <div class="tiles">
      ${POOLS.map((key) => {
        const ko = statsFor(player, role, split, key);
        return tile(`${POOL_LABEL[key]} knockouts`, ko ? `${pct(ko.wpa_per_innings)} WPA` : "—",
          ko ? `Raw · ${ko.innings} innings` : "No data");
      }).join("")}
      ${tile(role === "bat" ? "SR, high leverage" : "Economy, high leverage",
        rate == null ? "—" : num(rate, role === "bat" ? 1 : 2), pressureSample)}
      ${tile("Pressure gap", all?.pressure_gap == null ? "—" : rel(all.pressure_gap),
        all?.pressure_gap == null ? "" : "High vs lower leverage")}
    </div>
    <p class="card-note">${summary}</p>
    <div class="card-actions">
      ${options.focus ? `<button type="button" class="button" data-focus="${esc(options.focus)}">Focus on chart</button>` : ""}
      <button type="button" class="button" data-share="${path}">Share card</button>
      <span class="share-status" role="status" hidden></span>
    </div>
  </aside>`;
}
