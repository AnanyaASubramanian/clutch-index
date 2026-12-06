import { esc, mainRole, ROLE_TAG, statsFor } from "../util.js";

/** Every player with a knockout innings, filterable by name. */
export function playersView(app, core) {
  const { players, meta } = core;
  const rows = players.map((player) => {
    const role = mainRole(player);
    return { player, role, stats: statsFor(player, role, "playoff") };
  }).filter((r) => r.stats)
    .sort((a, b) => b.stats.innings - a.stats.innings || a.player.name.localeCompare(b.player.name));

  app.innerHTML = `<section class="hero"><div class="hero-text"><div class="eyebrow">Player Cards</div>
      <h1>Every IPL knockout player</h1>
      <p>${rows.length} players have batted or bowled in an IPL playoff. Open any one for their Clutch Card.
        Players are listed by knockout experience, in the role they’ve played most knockouts in.</p></div>
      <div class="controls"><label class="search directory-search">
        <span class="visually-hidden">Filter players by name</span>
        <input type="search" id="player-filter" placeholder="Filter by name…" autocomplete="off"></label></div>
    </section>
    <section class="panel">
      <div class="table-wrap" tabindex="0" aria-label="All players"><table>
        <thead><tr><th scope="col">Player</th><th scope="col">Seasons</th><th scope="col">Latest team</th>
          <th scope="col" class="r">Playoff innings</th><th scope="col" class="r">Clutch Index</th>
          <th scope="col">Quadrant</th></tr></thead>
        <tbody id="player-rows"></tbody></table></div>
      <p class="stat-note" id="player-count" role="status"></p>
    </section>`;

  const body = app.querySelector("#player-rows");
  const count = app.querySelector("#player-count");
  const draw = (query = "") => {
    const q = query.trim().toLowerCase();
    const shown = q ? rows.filter((r) => r.player.name.toLowerCase().includes(q)) : rows;
    body.innerHTML = shown.map(({ player, role, stats }) => `<tr>
      <td class="player"><a href="#/player/${esc(player.slug)}">${esc(player.name)}</a>
        <span class="role">${ROLE_TAG[role]}</span></td>
      <td>${player.first_season}–${player.last_season}</td>
      <td>${esc(player.teams[0] ?? "")}</td>
      <td class="r">${stats.innings}</td>
      <td class="r"><span class="idx">${stats.clutch_index}</span></td>
      <td><span class="qtag" style="--qc:var(--q-${esc(stats.quadrant)})">${esc(meta.quadrants[stats.quadrant])}</span></td>
    </tr>`).join("");
    count.textContent = q ? `${shown.length} of ${rows.length} players match.` : "";
  };
  draw();
  app.querySelector("#player-filter").addEventListener("input", (event) => draw(event.target.value));
  return () => {};
}
