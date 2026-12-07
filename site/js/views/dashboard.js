import { chartTable, quadrant, swingChart, swingSeries } from "../charts.js";
import { clutchCard } from "../card.js";
import { COMP_LABEL, esc, minimumFor, oversText, pct, prob, ROLE_TAG, statsFor } from "../util.js";

const shown = (state) => (state.comp === "all" ? ["ipl", "icc"] : [state.comp]);

/** "6+ knockout innings", or per competition when each uses its own default. */
function minimumNote(state, meta) {
  const comps = shown(state);
  if (state.min != null || comps.length === 1) {
    return `Players with ${minimumFor(state, meta, comps[0])}+ knockout innings.`;
  }
  return `Players with ${comps.map((c) => `${minimumFor(state, meta, c)}+ ${COMP_LABEL[c]}`).join(" or ")}
    knockout innings. A T20 World Cup has only three knockouts.`;
}

function controls(state, meta) {
  const button = (field, value, label, className = "") =>
    `<button type="button" class="${className}" data-filter="${field}" data-value="${value}"
      aria-pressed="${state[field] === value}">${label}</button>`;
  return `<section class="hero">
    <div class="hero-text"><div class="eyebrow">Win Probability Added · Leverage-weighted
      ${meta.coverage.icc ? "" : '<span class="coverage-badge">IPL data</span>'}</div>
      <h1>Who shows up when it matters?</h1>
      <p>Every ball scored by how much it could swing the match. Every player credited for the swing they caused, from league games to World Cup knockouts.</p>
    </div>
    <div class="controls">
      <div class="segmented" role="group" aria-label="Competition">
        ${button("comp", "all", "IPL vs International")}
        ${button("comp", "ipl", "IPL only")}
        ${button("comp", "icc", "ICC events only")}
      </div>
      <div class="pills" role="group" aria-label="Role and sample size">
        ${button("role", "bat", "Batters", "pill")}
        ${button("role", "bowl", "Bowlers", "pill")}
        <label class="pill minimum">Min <input type="number" min="1" max="999"
          value="${state.min ?? (state.comp === "all" ? "" : minimumFor(state, meta, state.comp))}"
          placeholder="${shown(state).map((c) => minimumFor(state, meta, c)).join("/")}"
          aria-label="Minimum knockout innings. Leave empty for each competition's default." data-filter="min"> knockouts</label>
      </div>
      <div class="pills" role="group" aria-label="Match stage">
        ${button("split", "elimination", "Knockouts only", "pill")}
        ${button("split", "playoff", "All playoffs", "pill")}
      </div>
    </div>
  </section>`;
}

function rankings(players, state, meta) {
  const entries = players.flatMap((player) => shown(state).flatMap((competition) => {
    const stats = statsFor(player, state.role, state.split, competition);
    if (!stats || stats.innings < minimumFor(state, meta, competition)) return [];
    return [{ player, competition, stats, key: `${player.id}/${competition}`,
      x: stats.league_adj_wpa_per_innings, y: stats.adj_wpa_per_innings, quadrant: stats.quadrant }];
  })).sort((a, b) => b.stats.clutch_index - a.stats.clutch_index || b.y - a.y ||
    a.player.name.localeCompare(b.player.name));
  const rankByPlayer = new Map();
  for (const entry of entries) {
    if (!rankByPlayer.has(entry.player.id)) {
      entry.rank = rankByPlayer.size + 1;
      rankByPlayer.set(entry.player.id, entry);
    }
  }
  return { entries, ranked: [...rankByPlayer.values()] };
}

function leaderboard(host, entries, state, emptyMessage) {
  let full = false, field = "rank", ascending = true;
  const columns = [["rank", "#"], ["name", "Player"], ["ipl", "IPL KO"], ["icc", "ICC KO"], ["index", "Index"]];
  const values = (entry, key) => {
    if (key === "rank") return entry.rank;
    if (key === "name") return entry.player.name;
    if (key === "index") return entry.stats.clutch_index;
    return statsFor(entry.player, state.role, state.split, key)?.wpa_per_innings;
  };
  function draw() {
    const rows = full ? [...entries].sort((a, b) => {
      const av = values(a, field), bv = values(b, field);
      if (av == null || bv == null) return Number(av == null) - Number(bv == null);
      return (typeof av === "string" ? av.localeCompare(bv) : av - bv) * (ascending ? 1 : -1);
    }) : entries.slice(0, 10);
    host.innerHTML = `<div class="panel-head"><h2>Knockout leaderboard</h2>
      ${entries.length > 10 ? `<button class="text-button" type="button" data-expand aria-expanded="${full}">${full ? "Show top 10" : "View all →"}</button>` : ""}</div>
      ${rows.length ? `<div class="table-wrap" tabindex="0" aria-label="Knockout leaderboard"><table>
      <thead><tr>${columns.map(([key, name], i) => `<th scope="col" class="${i > 1 ? "r" : ""}"
        ${full && key === field ? `aria-sort="${ascending ? "ascending" : "descending"}"` : ""}>${
          full ? `<button class="sort" type="button" data-sort="${key}">${name}</button>` : name}</th>`).join("")}</tr></thead>
      <tbody>${rows.map(({ player, stats, rank, competition }) => `<tr>
        <td class="rank">${rank}</td>
        <td class="player"><a href="#/player/${esc(player.slug)}?role=${state.role}&split=${state.split}&comp=${competition}">${esc(player.name)}</a>
          <span class="role">${ROLE_TAG[state.role]}${state.comp === "all" ? ` · ${COMP_LABEL[competition]}` : ""}</span></td>
        ${["ipl", "icc"].map((key) => `<td class="r">${values({ player }, key) == null ? "—" : pct(values({ player }, key))}</td>`).join("")}
        <td class="r"><span class="idx${rank <= 3 ? " hi" : ""}">${stats.clutch_index}</span></td>
      </tr>`).join("")}</tbody></table></div>` : `<p class="empty-state">${emptyMessage}</p>`}`;
  }
  host.onclick = (event) => {
    if (event.target.hasAttribute("data-expand")) {
      full = !full;
      draw();
      host.querySelector("[data-expand]").focus();
    } else if (event.target.dataset.sort) {
      const key = event.target.dataset.sort;
      ascending = field === key ? !ascending : ["name", "rank"].includes(key);
      field = key;
      draw();
      host.querySelector(`[data-sort="${key}"]`).focus();
    }
  };
  draw();
}

export function dashboard(app, core, moments, myths, state) {
  const { players, meta } = core;
  const { entries, ranked } = rankings(players, state, meta);
  const points = entries.filter(({ x, y }) => Number.isFinite(x) && Number.isFinite(y));
  if (points.length) {
    const mean = (axis) => points.reduce((sum, point) => sum + point[axis], 0) / points.length;
    const midX = mean("x"), midY = mean("y");
    for (const point of points) {
      const aboveLeague = point.x > midX;
      const aboveKnockout = point.y > midY;
      if (aboveKnockout) point.quadrant = aboveLeague ? "big_game_hunter" : "rise_to_the_occasion";
      else point.quadrant = aboveLeague ? "flat_track_bully" : "quiet_in_big_games";
    }
  }
  const emptyMessage = state.comp === "icc" && !meta.coverage.icc
    ? "ICC event data isn’t available yet." : "No players meet these filters.";
  const myth = myths?.[0];
  app.innerHTML = `${controls(state, meta)}
    <section class="row">
      <section class="panel chart-panel">
        <div class="panel-head"><h2>Clutch vs Choke</h2><span class="note">WPA per match · each dot is a player</span></div>
        ${points.length ? `<div class="chart" id="quadrant-chart"></div>
          <div class="chart-foot"><span><i class="ipl-marker"></i>IPL knockouts</span>
            <span><i class="icc-marker"></i>ICC knockouts</span></div>
          <p class="stat-note">${minimumNote(state, meta)}${state.comp === "all"
            ? " Each index compares a player with others in the same competition; a player with both appears twice."
            : ""}</p>
          ${chartTable(["Player", "Competition", "League WPA / innings", "Knockout WPA / innings", "Innings", "Clutch Index"],
            points.map((p) => [p.player.name, p.competition.toUpperCase(), pct(p.x), pct(p.y), p.stats.innings, p.stats.clutch_index]))}`
          : `<p class="empty-state">${entries.length ? "League WPA is unavailable for these players." : emptyMessage}</p>`}
      </section>
      <div class="card-slot" id="clutch-card" aria-live="polite"></div>
    </section>
    <section class="row">
      <section class="panel swing-panel" id="season-swing"></section>
      <section class="panel swing-panel" id="leaderboard"></section>
    </section>
    <section class="myth-banner">
      <span class="myth-label">Myth Buster</span>
      <div class="myth-copy">${myth ? `<h2>“${esc(myth.claim)}”</h2>
        <div>Verdict: <strong>${esc(myth.verdict)}.</strong> ${esc(myth.finding)}</div>` : "No myth results available yet."}</div>
      <a href="#/myths">See the breakdown</a>
    </section>`;
  const cleanup = [];
  const card = app.querySelector("#clutch-card");
  let selection;
  const select = (entry) => {
    selection = entry?.key;
    card.innerHTML = entry ? clutchCard(entry, state, meta) : `<aside class="card">
      <span class="card-kicker">Clutch Card</span><p class="empty-state">${emptyMessage}</p></aside>`;
  };
  select(entries[0]);
  if (points.length) cleanup.push(quadrant(app.querySelector("#quadrant-chart"), points, state, () => selection, select));
  leaderboard(app.querySelector("#leaderboard"), ranked, state, emptyMessage);
  const host = app.querySelector("#season-swing");
  const moment = moments?.season_swings.at(-1);
  const match = moments?.matches[moment?.match_id];
  const series = match?.series ? swingSeries(match, moment) : [];
  host.innerHTML = `<div class="panel-head"><h2>Biggest swing of the season</h2>
    ${series.length ? `<span class="note">${moment.season} · ${esc(moment.stage_label)} · ${moment.innings === 1 ? "1st" : "2nd"} innings</span>` : ""}</div>
    ${series.length ? `<div class="chart swing-chart"></div>
      <p class="swing-caption"><strong>Over ${moment.over}: ${pct(moment.wpa)} WPA.</strong>
      ${esc(moment.batting_team)} started the over with ${esc(moment.situation)} and a ${esc(prob(moment.wp_before))} chance to win.
      They scored ${moment.runs} runs for ${moment.wickets} wicket${moment.wickets === 1 ? "" : "s"}.
      ${esc(match.result)}.</p>
      ${chartTable(["Overs completed", "Win probability"], series.map((p) => [oversText(p.balls), prob(p.wp)]))}`
      : '<p class="empty-state">No season swing data available.</p>'}`;
  if (series.length) cleanup.push(swingChart(host.querySelector(".chart"), series,
    { from: (moment.over - 1) * 6, to: moment.over * 6, team: moment.batting_team }));
  return () => cleanup.forEach((dispose) => dispose());
}
