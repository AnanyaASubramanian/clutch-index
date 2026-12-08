import { chartTable, quadrant, swingChart, swingSeries } from "../charts.js";
import { clutchCard, pitchEntry } from "../card.js";
import { playerCombobox } from "../combobox.js";
import { percentRank, roundHalfEven } from "../engine.js";
import {
  activeCount, defaults, filtersHash, fullPool, MIN_HL_MAX, MIN_INNINGS_MAX, parseFilters, PITCHES, presetOf, presets,
  QUADRANTS,
} from "../filters.js";
import {
  COMP_LABEL, COMP_POOL, COMPETITIONS, esc, oversText, pct, POOL_LABEL, POOL_MIN, POOL_SHORT, POOLS, prob, ROLE,
  ROLE_PLURAL, ROLE_TAG,
} from "../util.js";

// Kept across re-renders (each filter change re-renders the dashboard from the URL).
let panelOpen = false;
let restoreFocus = null;

// All-rounders: in the view's knockouts, on average at least this many balls faced and
// bowled per match.
const ALL_ROUNDER = { bat: 6, bowl: 12 };

const mean = (list, axis) => list.reduce((sum, point) => sum + point[axis], 0) / list.length;
const centreOf = (list) => (list.length ? { x: mean(list, "x"), y: mean(list, "y") } : null);
const poolsOf = (f) => POOLS.filter((pool) => f.comps.some((c) => COMP_POOL[c] === pool));
const sum = (values) => values.reduce((a, b) => a + b, 0);
// The part of the filters that changes which balls count (the engine recomputes for it).
const scope = (f) => ({ comps: f.comps, from: f.from, to: f.to, split: f.split, venues: f.venues, pitches: f.pitches });

/** Quadrants on the chart split at the average of the players shown, not at zero. */
function quadrantAt(point, centre) {
  const aboveLeague = point.x > centre.x;
  if (point.y > centre.y) return aboveLeague ? "big_game_hunter" : "rise_to_the_occasion";
  return aboveLeague ? "flat_track_bully" : "quiet_in_big_games";
}

/**
 * Every player with knockout stats in the view (before the display filters), one entry per
 * pool: { player, competition (pool), stats, card (player stats for the Clutch Card) }.
 */
function candidates(core, f) {
  const { engine, byId, meta } = core;
  const view = engine.compute(scope(f));
  const seasons = engine.seasons;
  const out = [];
  for (const pool of poolsOf(f)) {
    const roles = view[pool] ?? {};
    const full = fullPool(f, meta, seasons, pool);
    const entry = (player, stats) => ({
      player, competition: pool, stats, key: `${player.id}/${pool}`,
      x: stats.league_adj_wpa_per_innings, y: stats.adj_wpa_per_innings,
    });
    if (f.role !== "all") {
      for (const [id, r] of roles[f.role] ?? []) {
        const player = byId.get(id);
        if (!player) continue;
        const range = full ? player.stats[pool]?.[f.role]?.[f.split]?.clutch_index_range : null;
        out.push({ ...entry(player, { ...r.stats, clutch_index_range: range ?? [null, null] }),
          hl: r.all.high_leverage_balls, flatShare: r.stats.flat_share, card: { league: r.league, all: r.all } });
      }
      continue;
    }
    // All-rounders: batting and bowling WPA added together, per knockout match.
    const games = engine.matches(scope(f))[pool] ?? new Map();
    const rows = [];
    for (const [id, bat] of roles.bat ?? []) {
      const bowl = roles.bowl?.get(id);
      const player = byId.get(id);
      const played = games.get(id) ?? {};
      const ko = sum(engine.matchBuckets[f.split].map((b) => played[b] ?? 0));
      if (!bowl || !player || !ko) continue;
      if (bat.balls / ko < ALL_ROUNDER.bat || bowl.balls / ko < ALL_ROUNDER.bowl) continue;
      const leagueGames = played.L ?? 0;
      rows.push({
        player, ko, bat, bowl,
        adj: (bat.adjPerBall * bat.balls + bowl.adjPerBall * bowl.balls) / ko,
        raw: (bat.stats.wpa + bowl.stats.wpa) / ko,
        league: leagueGames
          ? (bat.leagueAdjPerBall * bat.leagueBalls + bowl.leagueAdjPerBall * bowl.leagueBalls) / leagueGames : 0,
        leagueRaw: leagueGames ? ((bat.league?.wpa ?? 0) + (bowl.league?.wpa ?? 0)) / leagueGames : null,
      });
    }
    const basis = rows.filter((r) => r.ko >= POOL_MIN[pool]);
    const spreadOf = (list) => {
      const values = list.map((r) => r.adj);
      const m = sum(values) / values.length;
      return Math.sqrt(sum(values.map((v) => (v - m) ** 2)) / (values.length - 1));
    };
    const spread = basis.length > 1 ? spreadOf(basis) : rows.length > 1 ? spreadOf(rows) : NaN;
    for (const r of rows) {
      const index = Number.isFinite(spread) ? Math.min(100, Math.max(0, 50 + (15 * r.adj) / spread)) : 50;
      const stats = {
        innings: r.ko, wpa_per_innings: r.raw, adj_wpa_per_innings: r.adj, league_adj_wpa_per_innings: r.league,
        clutch_index: roundHalfEven(index), clutch_index_range: [null, null], per: "match",
        quadrant: r.adj > 0 ? (r.league > 0 ? "big_game_hunter" : "rise_to_the_occasion")
          : (r.league > 0 ? "flat_track_bully" : "quiet_in_big_games"),
      };
      out.push({ ...entry(r.player, stats), index, hl: r.bat.all.high_leverage_balls + r.bowl.all.high_leverage_balls,
        flatShare: (r.bat.flatBalls + r.bowl.flatBalls) / (r.bat.balls + r.bowl.balls),
        card: { league: r.leagueRaw == null ? null : { wpa_per_innings: r.leagueRaw }, bat: r.bat.all, bowl: r.bowl.all } });
    }
  }
  for (const e of out) e.index ??= e.stats.clutch_index;
  return out;
}

/** Which display filters (team, minimums, quadrant) would hide an entry. */
function failures(entry, f, teams, centre) {
  const out = [];
  if (f.teams.length && !f.teams.some((t) => teams.get(entry.player.id)?.has(t))) {
    out.push(`the Team / country filter (didn’t play for ${f.teams.length === 1 ? esc(f.teams[0]) : "the teams picked"})`);
  }
  if (entry.stats.innings < f.min) {
    out.push(`the Min ${f.min} knockout innings filter (${entry.stats.innings} ${POOL_LABEL[entry.competition]})`);
  }
  if (entry.hl < f.hl) out.push(`the Min ${f.hl} high-leverage balls filter (${entry.hl})`);
  if (centre && f.quads.length && f.quads.length < QUADRANTS.length && !f.quads.includes(quadrantAt(entry, centre))) {
    out.push("the Quadrant filter");
  }
  return out;
}

/** Candidates through every filter: { all, shown, centre, teams }. */
function build(core, f) {
  const all = candidates(core, f).filter(({ x, y }) => Number.isFinite(x) && Number.isFinite(y));
  const teams = core.engine.teams(f);
  const beforeQuadrant = all.filter((e) => !failures(e, f, teams, null).length);
  const centre = centreOf(beforeQuadrant);
  const shown = beforeQuadrant.filter((e) => !failures(e, f, teams, centre).length);
  for (const e of all) e.quadrant = centre ? quadrantAt(e, centre) : e.stats.quadrant;
  // Percentiles among the players shown in the same pool, so they follow the filters.
  for (const pool of POOLS) {
    const peers = shown.filter((e) => e.competition === pool).map((e) => e.index);
    for (const e of all.filter((x) => x.competition === pool)) {
      e.percentile = peers.length ? roundHalfEven(percentRank(e.index, peers)) : null;
      e.peers = peers.length;
    }
  }
  shown.sort((a, b) => b.index - a.index || b.y - a.y || a.player.name.localeCompare(b.player.name));
  return { all, shown, centre, teams };
}

/**
 * A focused player is always shown. Returns the filters to draw them with (the current ones,
 * loosened only where the player has no knockouts at all, such as a batter in the Bowlers
 * view), their points and the population around them, and a note per filter that would
 * normally hide them.
 */
function focusFor(core, player, f) {
  const { meta, engine } = core;
  const notes = [];
  let view = { ...f };
  const mine = (ff) => candidates(core, ff).filter((e) => e.player.id === player.id);
  const any = (ff) => ["bat", "bowl"].some((role) => mine({ ...ff, role }).length);
  if (!any(view) && (f.venues.length || f.pitches.length < PITCHES.length)) {
    const loose = { ...view, venues: [], pitches: [...PITCHES] };
    if (f.venues.length && any({ ...view, venues: [] })) {
      notes.push(`the Venue filter (no knockout innings at ${f.venues.length === 1 ? esc(venueName(meta, f.venues[0])) : "the grounds picked"})`);
      view = { ...view, venues: [] };
    } else if (f.pitches.length < PITCHES.length && any({ ...view, pitches: [...PITCHES] })) {
      notes.push(`the Pitch filter (no knockout innings on ${f.pitches.map((p) => meta.pitch.labels[p]).join(" or ")} pitches)`);
      view = { ...view, pitches: [...PITCHES] };
    } else if (any(loose)) {
      notes.push("the Pitch and Venue filters (no knockout innings in that selection)");
      view = loose;
    }
  }
  if (!any(view)) {
    const d = defaults(meta, engine.seasons);
    if (any({ ...view, from: d.from, to: d.to })) {
      notes.push(`the Seasons filter (no knockout innings in ${f.from}–${f.to})`);
      view = { ...view, from: d.from, to: d.to };
    } else {
      notes.push(`the Competitions filter (no knockout innings in ${f.comps.map((c) => COMP_LABEL[c]).join(", ")})`);
      view = { ...view, comps: d.comps, from: d.from, to: d.to };
    }
  }
  if (!mine(view).length) {
    const split = ["bat", "bowl"].some((role) => mine({ ...view, role }).length) ? view.split : "playoff";
    const innings = (role) => sum(mine({ ...view, role, split }).map((e) => e.stats.innings));
    const role = innings("bowl") > innings("bat") ? "bowl" : "bat";
    if (f.role !== role && !mine({ ...view, role: f.role, split }).length) {
      notes.push(f.role === "all"
        ? `the All-rounders filter (not an all-rounder in these knockouts; shown as a ${ROLE[role].toLowerCase()})`
        : `the ${ROLE_PLURAL[f.role]} filter (no knockout innings as a ${ROLE[f.role].toLowerCase()}; shown as a ${ROLE[role].toLowerCase()})`);
      view.role = role;
    }
    if (split !== view.split) notes.push("the Knockouts only filter (no elimination games; shown with all playoffs)");
    view.split = split;
  }
  const built = view === f ? null : build(core, view);
  return { view, built, notes };
}

const venueName = (meta, key) => meta.pitch.venues.find((v) => v.key === key)?.short_name ?? key;

// --- Markup ------------------------------------------------------------------------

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

const FILTER_ICON = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
  stroke-linecap="round" aria-hidden="true"><path d="M4 6h16M7 12h10M10 18h4"></path></svg>`;

function controls(f, meta, seasons) {
  const preset = presetOf(f, meta);
  const button = (attr, value, label, pressed, className = "") =>
    `<button type="button" class="${className}" data-${attr}="${value}" aria-pressed="${pressed}">${label}</button>`;
  const active = activeCount(f, meta, seasons);
  return `<section class="hero">
    <div class="hero-text"><div class="eyebrow">Win Probability Added · Leverage-weighted</div>
      <h1>Who shows up when it matters?</h1>
      <p>Every ball scored by how much it could swing the match. Every player credited for the swing they caused, from league games to World Cup knockouts.</p>
    </div>
    <div class="controls">
      <div class="segmented" role="group" aria-label="Competitions">
        ${button("preset", "all", "IPL vs International", preset === "all")}
        ${button("preset", "ipl", "IPL only", preset === "ipl")}
        ${button("preset", "icc", "ICC events only", preset === "icc")}
      </div>
      <div class="pills" role="group" aria-label="Role">
        ${["bat", "bowl", "all"].map((r) => button("role", r, ROLE_PLURAL[r], f.role === r, "pill")).join("")}
      </div>
      <div class="pills" role="group" aria-label="Match stage and more filters">
        ${button("split", "elimination", "Knockouts only", f.split === "elimination", "pill")}
        ${button("split", "playoff", "All playoffs", f.split === "playoff", "pill")}
        <button type="button" class="pill filters-toggle" data-toggle-panel aria-expanded="${panelOpen}"
          aria-controls="filter-panel">${FILTER_ICON} Filters${active ? ` <span class="count-badge">${active}</span>` : ""}</button>
      </div>
    </div>
  </section>`;
}

function filterPanel(core, f, built) {
  const { meta, engine, players } = core;
  const seasons = engine.seasons;
  const teams = engine.teamList(f);
  const quadrantNames = meta.quadrants;
  // Grounds that host matches in the view's competitions and seasons, most matches first.
  const hosted = new Set(engine.venues);
  const venues = meta.pitch.venues.filter((v) => hosted.has(v.key)
    && v.competitions.some((c) => f.comps.includes(c)) && v.seasons[1] >= f.from && v.seasons[0] <= f.to)
    .sort((a, b) => b.matches - a.matches || a.short_name.localeCompare(b.short_name));
  const check = (name, value, label, checked, extra = "") => `<label class="check"><input type="checkbox"
    name="${name}" value="${esc(value)}" ${checked ? "checked" : ""}>${extra}<span>${esc(label)}</span></label>`;
  const seasonSelect = (name, value) => `<select name="${name}" class="field-select" aria-label="${name === "from" ? "From season" : "To season"}">
    ${seasons.map((s) => `<option value="${s}" ${s === value ? "selected" : ""}>${s}</option>`).join("")}</select>`;
  const seg = (name, value, label, pressed) => `<button type="button" data-${name}="${value}" aria-pressed="${pressed}">${label}</button>`;
  const count = new Set(built.shown.map((e) => e.player.id)).size;
  return `<section class="filter-panel" id="filter-panel" aria-label="Filters" ${panelOpen ? "" : "hidden"}>
    <div class="filter-grid">
      <fieldset class="filter-group"><legend>Competitions</legend>
        ${POOLS.map((pool) => `<div class="check-group"><span class="group-label">${esc(POOL_LABEL[pool])}</span>
          ${COMPETITIONS.filter((c) => COMP_POOL[c] === pool).map((c) => check("comp", c,
            meta.competitions.find((m) => m.key === c).short_label, f.comps.includes(c))).join("")}</div>`).join("")}
      </fieldset>
      <fieldset class="filter-group"><legend>Seasons</legend>
        <div class="range-row">${seasonSelect("from", f.from)}<span aria-hidden="true">–</span>${seasonSelect("to", f.to)}</div>
        <legend class="sub-legend">Stage</legend>
        <div class="segmented compact" role="group" aria-label="Stage">
          ${seg("split", "elimination", "Knockouts only", f.split === "elimination")}
          ${seg("split", "playoff", "All playoffs", f.split === "playoff")}</div>
        <legend class="sub-legend">Role</legend>
        <div class="segmented compact" role="group" aria-label="Role">
          ${["bat", "bowl", "all"].map((r) => seg("role", r, ROLE_PLURAL[r], f.role === r)).join("")}</div>
      </fieldset>
      <fieldset class="filter-group"><legend>Team / country</legend>
        <input type="search" class="field-input" data-team-search placeholder="Filter teams…" aria-label="Filter the team list">
        <div class="team-list" role="group" aria-label="Teams">
          ${[...teams.filter((t) => f.teams.includes(t)), ...teams.filter((t) => !f.teams.includes(t))]
            .map((t) => check("team", t, t, f.teams.includes(t))).join("")}
        </div>
        ${f.teams.length ? `<button type="button" class="text-button" data-clear-teams>Clear ${f.teams.length} selected</button>` : '<span class="hint">None picked: every team.</span>'}
      </fieldset>
      <fieldset class="filter-group"><legend>Pitch</legend>
        ${PITCHES.map((p) => check("pitch", p, meta.pitch.labels[p], f.pitches.includes(p),
          `<i class="qdot" style="--qc:var(--pitch-${p})"></i>`)).join("")}
        <span class="hint">By the ground's par before each match. <a href="#/venues">Venue ratings</a></span>
        <legend class="sub-legend">Venue</legend>
        <input type="search" class="field-input" data-venue-search placeholder="Filter grounds…" aria-label="Filter the venue list">
        <div class="team-list venue-list" role="group" aria-label="Venues">
          ${[...venues.filter((v) => f.venues.includes(v.key)), ...venues.filter((v) => !f.venues.includes(v.key))]
            .map((v) => check("venue", v.key, v.city ? `${v.short_name} · ${v.city}` : v.short_name, f.venues.includes(v.key),
              `<i class="qdot" style="--qc:var(--pitch-${v.pitch})"></i>`)).join("")}
        </div>
        ${f.venues.length ? `<button type="button" class="text-button" data-clear-venues>Clear ${f.venues.length} selected</button>` : '<span class="hint">None picked: every ground.</span>'}
      </fieldset>
      <fieldset class="filter-group"><legend>Sample size</legend>
        <label class="slider"><span>Min knockout ${f.role === "all" ? "matches" : "innings"} <output data-out="min">${f.min}</output></span>
          <input type="range" name="min" min="1" max="${MIN_INNINGS_MAX}" step="1" value="${f.min}"></label>
        <label class="slider"><span>Min high-leverage balls <output data-out="hl">${f.hl}</output></span>
          <input type="range" name="hl" min="0" max="${MIN_HL_MAX}" step="10" value="${f.hl}"></label>
        <span class="hint">High-leverage balls faced or bowled, in all matches of the view.</span>
        <legend class="sub-legend">Quadrant</legend>
        ${QUADRANTS.map((q) => check("quad", q, quadrantNames[q], f.quads.includes(q),
          `<i class="qdot" style="--qc:var(--q-${q})"></i>`)).join("")}
      </fieldset>
    </div>
    <div class="filter-foot">
      <span role="status">Showing <strong>${count}</strong> of ${players.length} players</span>
      <button type="button" class="button" data-reset>Reset filters</button>
    </div>
  </section>`;
}

function leaderboard(host, shown, f, emptyMessage) {
  let full = false, field = "rank", ascending = true;
  const byPlayer = new Map();
  for (const e of shown) {
    if (!byPlayer.has(e.player.id)) byPlayer.set(e.player.id, { ...e, rank: byPlayer.size + 1, pools: {} });
    byPlayer.get(e.player.id).pools[e.competition] = e.stats;
  }
  const ranked = [...byPlayer.values()];
  const pools = POOLS.filter((p) => shown.some((e) => e.competition === p));
  const columns = [["rank", "#"], ["name", "Player"], ...pools.map((k) => [k, `${POOL_SHORT[k]} KO`]), ["index", "Index"]];
  const values = (entry, key) => {
    if (key === "rank") return entry.rank;
    if (key === "name") return entry.player.name;
    if (key === "index") return entry.stats.clutch_index;
    return entry.pools[key]?.wpa_per_innings;
  };
  const role = f.role === "all" ? "" : `role=${f.role}&`;
  function draw() {
    const rows = full ? [...ranked].sort((a, b) => {
      const av = values(a, field), bv = values(b, field);
      if (av == null || bv == null) return Number(av == null) - Number(bv == null);
      return (typeof av === "string" ? av.localeCompare(bv) : av - bv) * (ascending ? 1 : -1);
    }) : ranked.slice(0, 10);
    host.innerHTML = `<div class="panel-head"><h2>Knockout leaderboard</h2>
      ${ranked.length > 10 ? `<button class="text-button" type="button" data-expand aria-expanded="${full}">${full ? "Show top 10" : "View all →"}</button>` : ""}</div>
      ${rows.length ? `<div class="table-wrap" tabindex="0" aria-label="Knockout leaderboard"><table>
      <thead><tr>${columns.map(([key, name], i) => `<th scope="col" class="${i > 1 ? "r" : ""}"
        ${full && key === field ? `aria-sort="${ascending ? "ascending" : "descending"}"` : ""}>${
          full ? `<button class="sort" type="button" data-sort="${key}">${name}</button>` : name}</th>`).join("")}</tr></thead>
      <tbody>${rows.map((entry) => `<tr>
        <td class="rank">${entry.rank}</td>
        <td class="player"><a href="#/player/${esc(entry.player.slug)}?${role}split=${f.split}&comp=${entry.competition}">${esc(entry.player.name)}</a>
          <span class="role">${ROLE_TAG[f.role]}${pools.length > 1 ? ` · ${POOL_SHORT[entry.competition]}` : ""}</span></td>
        ${pools.map((key) => `<td class="r">${values(entry, key) == null ? "—" : pct(values(entry, key))}</td>`).join("")}
        <td class="r"><span class="idx${entry.rank <= 3 ? " hi" : ""}">${entry.stats.clutch_index}</span></td>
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

/** The player and stats the Clutch Card needs, from an engine entry. */
function cardEntry(entry, built, core, f) {
  const others = built.all.filter((e) => e.player.id === entry.player.id);
  const stats = {};
  for (const e of others) stats[e.competition] = { card: { ...e.card, ko: e.stats } };
  return {
    ...entry,
    quadrant: entry.quadrant,
    stats: { ...entry.stats, percentile: entry.percentile, percentile_of: entry.peers },
    pools: Object.fromEntries(others.map((e) => [e.competition, e.stats])),
    league: entry.card.league,
    all: entry.card.all,
    bat: entry.card.bat,
    bowl: entry.card.bowl,
    pitch: pitchEntry(core.engine, f, entry.competition, f.role, entry.player.id),
  };
}

// --- The dashboard -----------------------------------------------------------------

export function dashboard(app, core, moments, myths, state) {
  const { players, meta, engine } = core;
  const seasons = engine.seasons;
  const f = parseFilters(state.params, meta, seasons);
  const built = build(core, f);
  const { shown } = built;
  const emptyMessage = f.venues.length || f.pitches.length < PITCHES.length
    ? `No players meet these filters. Few players have ${f.min} knockout innings at a handful of grounds or on one kind of pitch: try a lower minimum in Filters.`
    : "No players meet these filters.";
  const myth = myths?.[0];
  const shownPools = poolsOf(f);
  app.innerHTML = `${controls(f, meta, seasons)}
    ${filterPanel(core, f, built)}
    <section class="row">
      <section class="panel chart-panel">
        <div class="panel-head chart-head">
          <div class="title-group"><h2>Clutch vs Choke</h2><span class="note">WPA per match · each dot is a player</span></div>
          ${chartSearch}
        </div>
        <div class="focus-chip" id="focus-chip" hidden></div>
        <div class="chart-note" id="chart-note" role="status"></div>
        <div class="chart" id="quadrant-chart"></div>
        <p class="empty-state" id="chart-empty" hidden>${emptyMessage}</p>
        <div class="chart-foot">${shownPools.map((pool) => `<span><i class="${pool === POOLS[0] ? "ipl" : "icc"}-marker"></i>${esc(POOL_LABEL[pool])} knockouts</span>`).join("")}</div>
        <p class="stat-note">${f.role === "all"
          ? `All-rounders: on average ${ALL_ROUNDER.bat}+ balls faced and ${ALL_ROUNDER.bowl}+ bowled per knockout match, with batting and bowling WPA added together. Players with ${f.min}+ knockout matches.`
          : `Players with ${f.min}+ knockout innings.`}${shownPools.length > 1
          ? " Each index compares a player with others in the same pool (IPL, or international tournaments together); a player with both appears twice."
          : ""}</p>
        ${chartTable(["Player", "Pool", "League WPA / innings", "Knockout WPA / innings", "Innings", "Clutch Index"],
          shown.map((p) => [p.player.name, POOL_LABEL[p.competition], pct(p.x), pct(p.y), p.stats.innings, p.stats.clutch_index]))}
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
  let selection, chart, focused = null, current = { f, built };

  const showCard = (entry) => {
    selection = entry?.key;
    card.innerHTML = entry
      ? clutchCard(cardEntry(entry, current.built, core, current.f), current.f, meta, { focus: focused ? null : entry.player.slug, computed: true })
      : `<aside class="card"><span class="card-kicker">Clutch Card</span><p class="empty-state">${emptyMessage}</p></aside>`;
    chart?.refresh();
  };

  function draw(population, focus, view, centre) {
    chart?.dispose();
    chart = null;
    host.replaceChildren();
    const any = population.length || focus?.length;
    host.hidden = !any;
    empty.hidden = Boolean(any);
    if (!any) return;
    chart = quadrant(host, population, view, { focus, centre, selected: () => selection, select: showCard });
  }

  /** Focus on a player (or none): only their points, their card, and the URL. */
  function choose(player, { updateUrl = true } = {}) {
    focused = player ?? null;
    note.innerHTML = "";
    input.value = player?.name ?? "";
    clear.hidden = !player;
    chip.hidden = !player;
    if (!player) {
      current = { f, built };
      draw(shown, null, { role: f.role }, built.centre);
      showCard(shown[0]);
    } else {
      const { view, built: other, notes } = focusFor(core, player, f);
      current = { f: view, built: other ?? built };
      const { all, teams, centre } = current.built;
      const focus = all.filter((e) => e.player.id === player.id);
      for (const e of focus) notes.push(...failures(e, view, teams, centre));
      chip.innerHTML = `<span>Showing: <strong>${esc(player.name)}</strong></span>
        <button type="button" class="chip-close" data-unfocus aria-label="Show all players">×</button>`;
      const unique = [...new Set(notes)];
      if (unique.length) {
        note.innerHTML = `<div><p>${esc(player.name)} is shown, although ${unique.length > 1 ? "these filters" : "this filter"}
          would normally exclude them:</p><ul>${unique.map((n) => `<li>${n.charAt(4).toUpperCase() + n.slice(5)}</li>`).join("")}</ul></div>`;
      }
      draw(current.built.shown, focus, { role: view.role }, centre);
      showCard(focus[0]);
    }
    if (updateUrl) history.replaceState(null, "", filtersHash(f, meta, seasons, player?.slug));
  }
  cleanup.push(() => chart?.dispose());
  choose(core.bySlug.get(state.params.get("player")), { updateUrl: false });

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

  // --- Filter controls: every change goes into the URL, which re-renders the dashboard.
  const apply = (next, focusSelector) => {
    restoreFocus = focusSelector;
    const hash = filtersHash(next, meta, seasons, focused?.slug);
    if (hash !== location.hash) location.hash = hash;
  };
  const panel = app.querySelector("#filter-panel");
  const toggle = app.querySelector("[data-toggle-panel]");
  const onClick = (event) => {
    const target = event.target.closest("button");
    if (!target || !app.contains(target)) return;
    const { preset, role, split } = target.dataset;
    const inPanel = panel.contains(target) ? "#filter-panel " : ".controls ";
    if (preset) apply({ ...f, comps: presets(meta)[preset] }, `[data-preset="${preset}"]`);
    else if (role) apply({ ...f, role }, `${inPanel}[data-role="${role}"]`);
    else if (split) apply({ ...f, split }, `${inPanel}[data-split="${split}"]`);
    else if (target.hasAttribute("data-toggle-panel")) {
      panelOpen = !panelOpen;
      panel.hidden = !panelOpen;
      toggle.setAttribute("aria-expanded", panelOpen);
      if (panelOpen) panel.querySelector("input, select, button")?.focus();
    } else if (target.hasAttribute("data-reset")) {
      apply(defaults(meta, seasons), "[data-reset]");
    } else if (target.hasAttribute("data-clear-teams")) {
      apply({ ...f, teams: [] }, "[data-team-search]");
    } else if (target.hasAttribute("data-clear-venues")) {
      apply({ ...f, venues: [] }, "[data-venue-search]");
    }
  };
  app.querySelector(".controls").addEventListener("click", onClick);
  panel.addEventListener("click", onClick);
  panel.addEventListener("change", (event) => {
    const el = event.target;
    const checked = (name) => [...panel.querySelectorAll(`input[name="${name}"]:checked`)].map((i) => i.value);
    const focusSel = `[name="${el.name}"]${el.type === "checkbox" ? `[value="${CSS.escape(el.value)}"]` : ""}`;
    if (el.name === "comp") {
      const comps = checked("comp");
      if (!comps.length) {
        el.checked = true; // at least one competition
        return;
      }
      apply({ ...f, comps }, focusSel);
    } else if (el.name === "from" || el.name === "to") {
      let from = Number(panel.querySelector('[name="from"]').value);
      let to = Number(panel.querySelector('[name="to"]').value);
      if (from > to) [from, to] = el.name === "from" ? [from, from] : [to, to];
      apply({ ...f, from, to }, focusSel);
    } else if (el.name === "pitch") {
      const pitches = checked("pitch");
      if (!pitches.length) {
        el.checked = true; // at least one kind of pitch
        return;
      }
      apply({ ...f, pitches }, focusSel);
    } else if (el.name === "venue") apply({ ...f, venues: checked("venue") }, focusSel);
    else if (el.name === "team") apply({ ...f, teams: checked("team") }, focusSel);
    else if (el.name === "quad") apply({ ...f, quads: checked("quad") }, focusSel);
    else if (el.name === "min" || el.name === "hl") apply({ ...f, [el.name]: Number(el.value) }, focusSel);
  });
  panel.addEventListener("input", (event) => {
    const el = event.target;
    if (el.type === "range") panel.querySelector(`[data-out="${el.name}"]`).textContent = el.value;
    const list = el.hasAttribute("data-team-search") ? ".team-list:not(.venue-list)"
      : el.hasAttribute("data-venue-search") ? ".venue-list" : null;
    if (list) {
      const q = el.value.trim().toLowerCase();
      for (const label of panel.querySelectorAll(`${list} .check`)) {
        label.hidden = Boolean(q) && !label.textContent.toLowerCase().includes(q);
      }
    }
  });
  if (restoreFocus) {
    (app.querySelector(restoreFocus) ?? toggle).focus({ preventScroll: true });
    restoreFocus = null;
  }

  leaderboard(app.querySelector("#leaderboard"), shown, f, emptyMessage);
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
