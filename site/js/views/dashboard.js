import { chartTable, quadrant, swingChart, swingSeries } from "../charts.js";
import { clutchCard } from "../card.js";
import { playerCombobox } from "../combobox.js";
import {
  competitionsOf, dashboardHash, esc, mainRole, minimumFor, oversText, pct, POOL_LABEL, POOL_SHORT, POOLS, prob, ROLE, ROLE_TAG,
  statsFor,
} from "../util.js";

const shown = (state) => (state.comp === "all" ? POOLS : [state.comp]);
const PRESET_LABEL = { all: "IPL vs International", ipl: "IPL only", intl: "International only" };

/** "6+ knockout innings", or per pool when each uses its own default. */
function minimumNote(state, meta) {
  const comps = shown(state);
  if (state.min != null || comps.length === 1) {
    return `Players with ${minimumFor(state, meta, comps[0])}+ knockout innings.`;
  }
  return `Players with ${comps.map((c) => `${minimumFor(state, meta, c)}+ ${POOL_LABEL[c]}`).join(" or ")}
    knockout innings. An international tournament has only a few knockouts.`;
}

/**
 * A focused player is always shown, whatever the filters. Returns the filters to draw them
 * with (the current ones, loosened only where the player has no data at all, such as a
 * batter in the Bowlers view), their points, and a note for each filter that would
 * normally hide them.
 */
function focusFor(player, state, meta) {
  const view = { ...state };
  const notes = [];
  let pools = shown(state).filter((c) => player.stats[c]);
  if (!pools.length) {
    view.comp = "all";
    pools = competitionsOf(player);
    notes.push(`the ${PRESET_LABEL[state.comp]} filter (no ${POOL_LABEL[state.comp]} knockout innings)`);
  }
  const has = (role, split) => pools.some((c) => statsFor(player, role, split, c));
  if (!has(state.role, "playoff")) {
    view.role = mainRole({ ...player, stats: Object.fromEntries(pools.map((c) => [c, player.stats[c]])) });
    notes.push(`the ${ROLE_PLURAL[state.role]} filter (no knockout innings as a ${ROLE[state.role].toLowerCase()};
      shown as a ${ROLE[view.role].toLowerCase()})`);
  }
  if (!has(view.role, state.split)) {
    view.split = "playoff";
    notes.push("the Knockouts only filter (no elimination games; shown with all playoffs)");
  }
  const entries = pools.flatMap((competition) => {
    const stats = statsFor(player, view.role, view.split, competition);
    if (!stats) return [];
    const minimum = minimumFor(state, meta, competition);
    if (stats.innings < minimum) {
      notes.push(`the Min ${minimum} knockouts filter (${stats.innings} ${POOL_LABEL[competition]} knockout
        innings)`);
    }
    return [entryFor(player, competition, stats)];
  });
  return { view, entries, notes };
}

const entryFor = (player, competition, stats) => ({
  player, competition, stats, key: `${player.id}/${competition}`,
  x: stats.league_adj_wpa_per_innings, y: stats.adj_wpa_per_innings, quadrant: stats.quadrant,
});

/** Quadrants on the chart split at the average of the players shown, not at zero. */
function placeQuadrants(points, centre) {
  for (const point of points) {
    const aboveLeague = point.x > centre.x;
    const aboveKnockout = point.y > centre.y;
    if (aboveKnockout) point.quadrant = aboveLeague ? "big_game_hunter" : "rise_to_the_occasion";
    else point.quadrant = aboveLeague ? "flat_track_bully" : "quiet_in_big_games";
  }
}

const SEARCH_ICON = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#A9B3C1" stroke-width="2"
  aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="M20 20l-3.5-3.5"></path></svg>`;

const chartSearch = `<div class="chart-search">
    <label class="visually-hidden" for="chart-search">Find a player in the Clutch vs Choke chart</label>
    <div class="search">${SEARCH_ICON}
      <input id="chart-search" type="text" placeholder="Find a player…" autocomplete="off" spellcheck="false"
        role="combobox" aria-expanded="false" aria-controls="chart-search-results" aria-autocomplete="list">
      <button type="button" class="clear-search" aria-label="Clear player search" hidden>×</button>
    </div>
    <ul id="chart-search-results" class="search-results" role="listbox" aria-label="Matching players" hidden></ul>
  </div>`;

function controls(state, meta) {
  const button = (field, value, label, className = "") =>
    `<button type="button" class="${className}" data-filter="${field}" data-value="${value}"
      aria-pressed="${state[field] === value}">${label}</button>`;
  return `<section class="hero">
    <div class="hero-text"><div class="eyebrow">Win Probability Added · Leverage-weighted
      ${POOLS.length > 1 ? "" : '<span class="coverage-badge">IPL data</span>'}</div>
      <h1>Who shows up when it matters?</h1>
      <p>Every ball scored by how much it could swing the match. Every player credited for the swing they caused, from league games to World Cup knockouts.</p>
    </div>
    <div class="controls">
      <div class="segmented" role="group" aria-label="Competition">
        ${button("comp", "all", "IPL vs International")}
        ${button("comp", "ipl", "IPL only")}
        ${button("comp", "intl", "International only")}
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
    return [entryFor(player, competition, stats)];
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
  const columns = [["rank", "#"], ["name", "Player"], ...POOLS.map((k) => [k, `${POOL_SHORT[k]} KO`]), ["index", "Index"]];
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
          <span class="role">${ROLE_TAG[state.role]}${state.comp === "all" ? ` · ${POOL_SHORT[competition]}` : ""}</span></td>
        ${POOLS.map((key) => `<td class="r">${values({ player }, key) == null ? "—" : pct(values({ player }, key))}</td>`).join("")}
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
  const mean = (list, axis) => list.reduce((sum, point) => sum + point[axis], 0) / list.length;
  if (points.length) placeQuadrants(points, { x: mean(points, "x"), y: mean(points, "y") });
  const emptyMessage = "No players meet these filters.";
  const myth = myths?.[0];
  app.innerHTML = `${controls(state, meta)}
    <section class="row">
      <section class="panel chart-panel">
        <div class="panel-head chart-head">
          <div class="title-group"><h2>Clutch vs Choke</h2><span class="note">WPA per match · each dot is a player</span></div>
          ${chartSearch}
        </div>
        <div class="focus-chip" id="focus-chip" hidden></div>
        <div class="chart-note" id="chart-note" role="status"></div>
        <div class="chart" id="quadrant-chart"></div>
        <p class="empty-state" id="chart-empty" hidden>${entries.length ? "League WPA is unavailable for these players." : emptyMessage}</p>
        <div class="chart-foot"><span><i class="ipl-marker"></i>IPL knockouts</span>
          <span><i class="icc-marker"></i>International knockouts</span></div>
        <p class="stat-note">${minimumNote(state, meta)}${state.comp === "all"
          ? " Each index compares a player with others in the same pool (IPL, or T20 World Cup and Asia Cup T20 together); a player with both appears twice."
          : ""}</p>
        ${chartTable(["Player", "Competition", "League WPA / innings", "Knockout WPA / innings", "Innings", "Clutch Index"],
          points.map((p) => [p.player.name, POOL_LABEL[p.competition], pct(p.x), pct(p.y), p.stats.innings, p.stats.clutch_index]))}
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
  const note = app.querySelector("#chart-note");
  const chip = app.querySelector("#focus-chip");
  const host = app.querySelector("#quadrant-chart");
  const empty = app.querySelector("#chart-empty");
  const input = app.querySelector("#chart-search");
  const clear = app.querySelector(".clear-search");
  let selection, chart, focused = null, cardView = state;
  const showCard = (entry) => {
    selection = entry?.key;
    card.innerHTML = entry ? clutchCard(entry, cardView, meta, { focus: focused ? null : entry.player.slug })
      : `<aside class="card"><span class="card-kicker">Clutch Card</span><p class="empty-state">${emptyMessage}</p></aside>`;
    chart?.refresh();
  };

  /** Draw the chart: everyone the filters show, or only the focused player's points. */
  function draw(population, focus, view) {
    chart?.dispose();
    chart = null;
    host.replaceChildren();
    const any = population.length || focus?.length;
    host.hidden = !any;
    empty.hidden = Boolean(any);
    if (!any) return;
    chart = quadrant(host, population, view, {
      focus,
      selected: () => selection,
      select: (entry) => {
        cardView = focused ? cardView : state;
        showCard(entry);
      },
    });
  }

  /** Focus on a player (or none): only their points, their card, and the URL. */
  function choose(player, { updateUrl = true } = {}) {
    focused = player ?? null;
    note.innerHTML = "";
    input.value = player?.name ?? "";
    clear.hidden = !player;
    chip.hidden = !player;
    if (!player) {
      cardView = state;
      draw(points, null, state);
      showCard(entries[0]);
    } else {
      const { view, entries: focus, notes } = focusFor(player, state, meta);
      // Loosened filters (another role, stage or pool) change who the player is compared with.
      const changed = view.role !== state.role || view.split !== state.split || view.comp !== state.comp;
      const population = changed ? rankings(players, view, meta).entries
        .filter(({ x, y }) => Number.isFinite(x) && Number.isFinite(y)) : points;
      if (population.length) placeQuadrants(focus, { x: mean(population, "x"), y: mean(population, "y") });
      cardView = view;
      chip.innerHTML = `<span>Showing: <strong>${esc(player.name)}</strong></span>
        <button type="button" class="chip-close" data-unfocus aria-label="Show all players">×</button>`;
      if (notes.length) {
        note.innerHTML = `<div><p>${esc(player.name)} is shown, although ${notes.length > 1 ? "these filters" : "this filter"}
          would normally exclude them:</p><ul>${notes.map((n) => `<li>${esc(n.charAt(4).toUpperCase() + n.slice(5))}</li>`).join("")}</ul></div>`;
      }
      draw(population, focus, view);
      showCard(focus[0]);
    }
    if (updateUrl) history.replaceState(null, "", dashboardHash({ ...state, player: player?.slug }));
  }
  cleanup.push(() => chart?.dispose());
  choose(core.bySlug.get(state.player), { updateUrl: false });

  playerCombobox({ input, list: app.querySelector("#chart-search-results"), getPlayers: () => players,
    onPick: (player) => choose(player) });
  clear.addEventListener("click", () => {
    choose(null);
    input.focus();
  });
  chip.addEventListener("click", (event) => {
    if (!event.target.closest("[data-unfocus]")) return;
    choose(null);
    input.focus();
  });
  card.addEventListener("click", (event) => {
    const button = event.target.closest("[data-focus]");
    if (!button) return;
    choose(core.bySlug.get(button.dataset.focus));
    chip.querySelector("[data-unfocus]").focus();
  });

  leaderboard(app.querySelector("#leaderboard"), ranked, state, emptyMessage);
  const swing = app.querySelector("#season-swing");
  const moment = moments?.season_swings.at(-1);
  const match = moments?.matches[moment?.match_id];
  const series = match?.series ? swingSeries(match, moment) : [];
  swing.innerHTML = `<div class="panel-head"><h2>Biggest swing of the season</h2>
    ${series.length ? `<span class="note">${moment.season} · ${esc(moment.stage_label)} · ${moment.innings === 1 ? "1st" : "2nd"} innings</span>` : ""}</div>
    ${series.length ? `<div class="chart swing-chart"></div>
      <p class="swing-caption"><strong>Over ${moment.over}: ${pct(moment.wpa)} WPA.</strong>
      ${esc(moment.batting_team)} started the over with ${esc(moment.situation)} and a ${esc(prob(moment.wp_before))} chance to win.
      They scored ${moment.runs} runs for ${moment.wickets} wicket${moment.wickets === 1 ? "" : "s"}.
      ${esc(match.result)}.</p>
      ${chartTable(["Overs completed", "Win probability"], series.map((p) => [oversText(p.balls), prob(p.wp)]))}`
      : '<p class="empty-state">No season swing data available.</p>'}`;
  if (series.length) cleanup.push(swingChart(swing.querySelector(".chart"), series,
    { from: (moment.over - 1) * 6, to: moment.over * 6, team: moment.batting_team }));
  return () => cleanup.forEach((dispose) => dispose());
}
