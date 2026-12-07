import { esc, POOL_LABEL, POOLS, latestTeam, mainRole, ROLE_TAG, statsFor } from "../util.js";

/** Every player with a knockout innings, in the IPL or an international tournament, filterable by name. */
export function playersView(app, core) {
  const { players } = core;
  const rows = players.map((player) => {
    const role = mainRole(player);
    const stats = Object.fromEntries(POOLS.map((c) => [c, statsFor(player, role, "playoff", c)]));
    const innings = POOLS.reduce((sum, c) => sum + (stats[c]?.innings ?? 0), 0);
    const teams = [...new Set(POOLS.map((c) => latestTeam(player, c)).filter(Boolean))].join(" · ");
    return { player, role, stats, innings, teams };
  }).filter((r) => r.innings)
    .sort((a, b) => b.innings - a.innings || a.player.name.localeCompare(b.player.name));

  const cells = (stats) => stats
    ? `<td class="r">${stats.innings}</td><td class="r"><span class="idx">${stats.clutch_index}</span></td>`
    : '<td class="r na">—</td><td class="r na">—</td>';

  app.innerHTML = `<section class="hero"><div class="hero-text"><div class="eyebrow">Player Cards</div>
      <h1>Every knockout player</h1>
      <p>${rows.length} players have batted or bowled in an IPL playoff or an international knockout (T20 World Cup or Asia Cup T20). Open any one
        for their Clutch Card. Players are listed by knockout experience, in the role they’ve played most knockouts in.
        Each Clutch Index compares a player with others in the same pool: IPL or international.</p></div>
      <div class="controls"><label class="search directory-search">
        <span class="visually-hidden">Filter players by name</span>
        <input type="search" id="player-filter" placeholder="Filter by name…" autocomplete="off"></label></div>
    </section>
    <section class="panel">
      <div class="table-wrap" tabindex="0" aria-label="All players"><table>
        <thead><tr><th scope="col">Player</th><th scope="col">Seasons</th><th scope="col">Latest teams</th>
          ${POOLS.map((c) => `<th scope="col" class="r">${POOL_LABEL[c]} knockouts</th>
            <th scope="col" class="r">${POOL_LABEL[c]} index</th>`).join("")}</tr></thead>
        <tbody id="player-rows"></tbody></table></div>
      <p class="stat-note" id="player-count" role="status"></p>
    </section>`;

  const body = app.querySelector("#player-rows");
  const count = app.querySelector("#player-count");
  const draw = (query = "") => {
    const q = query.trim().toLowerCase();
    const shown = q ? rows.filter((r) => r.player.name.toLowerCase().includes(q)) : rows;
    body.innerHTML = shown.map(({ player, role, stats, teams }) => `<tr>
      <td class="player"><a href="#/player/${esc(player.slug)}">${esc(player.name)}</a>
        <span class="role">${ROLE_TAG[role]}</span></td>
      <td>${player.first_season}–${player.last_season}</td>
      <td>${esc(teams)}</td>
      ${POOLS.map((c) => cells(stats[c])).join("")}
    </tr>`).join("");
    count.textContent = q ? `${shown.length} of ${rows.length} players match.` : "";
  };
  draw();
  app.querySelector("#player-filter").addEventListener("input", (event) => draw(event.target.value));
  return () => {};
}
