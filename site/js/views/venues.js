// #/venues: every ground ranked by its era-adjusted par, with its pitch label. Each row
// links to the dashboard filtered to that ground.
import { esc } from "../util.js";

// One ground hosts only a few knockouts, so its link lowers the dashboard's minimum.
const VENUE_MIN = 2;
const SCOPES = { all: "All grounds", ipl: "IPL", intl: "International" };

const signed = (v, digits = 1) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v * 100).toFixed(digits)}%`;

export function venuesView(app, core) {
  const { meta } = core;
  const { venues, labels, cutoffs, window: span, shrinkage_matches: k, reference_par: ref } = meta.pitch;
  const poolOf = Object.fromEntries(meta.competitions.map((c) => [c.key, c.pool]));
  const extent = Math.max(...venues.map((v) => Math.abs(v.vs_average)));
  let scope = "all";

  const bar = (v) => {
    const width = (Math.abs(v.vs_average) / extent) * 50;
    const left = v.vs_average < 0 ? 50 - width : 50;
    return `<div class="par-bar" aria-hidden="true"><span class="par-zero"></span>
      <span class="par-fill" style="left:${left}%;width:${width}%;background:var(--pitch-${v.pitch})"></span></div>`;
  };

  function draw() {
    const rows = venues.filter((v) => scope === "all" || v.competitions.some((c) => poolOf[c] === scope));
    app.querySelector("#venue-table").innerHTML = `<table>
      <thead><tr><th scope="col" class="r">#</th><th scope="col">Venue</th><th scope="col">Pitch</th>
        <th scope="col" class="r">Par (era-adj.)</th><th scope="col" class="bar-col">vs average ground</th>
        <th scope="col" class="r">Matches</th><th scope="col" class="r">Avg 1st-inns total</th><th scope="col" class="r">Seasons</th></tr></thead>
      <tbody>${rows.map((v, i) => `<tr>
        <td class="rank r">${i + 1}</td>
        <td class="player"><a href="#/?venues=${esc(v.key)}&min=${VENUE_MIN}" title="Show the dashboard for ${esc(v.name)}">${esc(v.short_name)}</a>
          <span class="role">${esc(v.city ?? "")}</span></td>
        <td><span class="pitch-badge" style="--qc:var(--pitch-${v.pitch})">${esc(labels[v.pitch])}</span></td>
        <td class="r num">${v.era_adjusted_par.toFixed(1)}</td>
        <td class="bar-col">${bar(v)}<span class="bar-value">${signed(v.vs_average)}</span></td>
        <td class="r">${v.matches}</td>
        <td class="r">${Math.round(v.avg_first_innings)}</td>
        <td class="r">${v.seasons[0] === v.seasons[1] ? v.seasons[0] : `${v.seasons[0]}–${v.seasons[1]}`}</td>
      </tr>`).join("")}</tbody></table>`;
  }

  app.innerHTML = `<section class="hero"><div class="hero-text"><div class="eyebrow">Pitches</div>
      <h1>Which grounds are flat?</h1>
      <p>Every ground ranked by its <strong>par score</strong>: the first-innings total to expect there, at a fixed
      ${ref}-run scoring level so grounds from different eras and competitions compare fairly. It comes from how freely
      runs came in the ground's last ${span} matches, run rate over both innings against the era's, pulled toward average
      when a ground has few matches (a ground with ${k} counts half). Labels split all matches into thirds:
      <strong>Flat</strong> above ${signed(cutoffs.flat_above - 1)}, <strong>Bowler-friendly</strong> below
      ${signed(cutoffs.bowler_friendly_below - 1)}. Grounds differ less than people think: the extremes are about ±6%.
      Pick a ground to see the dashboard for its matches only (with a ${VENUE_MIN}-innings minimum, since one
      ground hosts few knockouts).
      <a href="#/method?s=pitches">How it works</a></p></div>
    </section>
    <section class="panel venues-panel">
      <div class="panel-head"><h2>Grounds by par</h2>
        <div class="segmented" role="group" aria-label="Competitions">
          ${Object.entries(SCOPES).map(([key, label]) => `<button type="button" data-scope="${key}" aria-pressed="${key === scope}">${label}</button>`).join("")}
        </div></div>
      <div class="legend">${Object.entries(labels).map(([key, label]) => `<span><i style="background:var(--pitch-${key})"></i>${esc(label)}</span>`).join("")}
        <span class="note">Avg 1st-innings total is the raw average, not era-adjusted.</span></div>
      <div class="table-wrap" tabindex="0" aria-label="Venues by par score" id="venue-table"></div>
    </section>`;
  draw();
  const onClick = (event) => {
    const button = event.target.closest("[data-scope]");
    if (!button) return;
    scope = button.dataset.scope;
    app.querySelectorAll("[data-scope]").forEach((b) => b.setAttribute("aria-pressed", b === button));
    draw();
  };
  app.addEventListener("click", onClick);
  return () => app.removeEventListener("click", onClick);
}
