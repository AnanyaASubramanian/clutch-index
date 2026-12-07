import { ballsBefore, chartTable, swingChart, swingSeries } from "../charts.js";
import { esc, oversText, pct, possessive, prob, signClass } from "../util.js";

const VIEWS = {
  balls: { label: "Single balls", note: "The 25 balls that moved win probability most in IPL playoffs and international knockouts" },
  overs: { label: "Whole overs", note: "The 15 overs that moved win probability most in IPL playoffs and international knockouts" },
  seasons: { label: "Season by season", note: "The biggest over of each IPL season, league games included" },
};

function playerLink(core, id, name) {
  const player = id && core.byId.get(id);
  return player ? `<a href="#/player/${esc(player.slug)}">${esc(name)}</a>` : esc(name);
}

const innings = (n) => (n === 1 ? "1st innings" : "2nd innings");
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** Headline, sub-line and caption for one moment, and the balls to shade on its chart. */
function describe(view, m, core) {
  if (view === "balls") {
    const from = ballsBefore(m.over);
    return {
      title: `${esc(m.batter)}: ${esc(m.outcome)}`,
      sub: `${esc(m.match)} · over ${esc(m.over)}`,
      caption: `<strong>Ball ${esc(m.over)}: ${pct(m.wpa)} WPA.</strong>
        ${playerLink(core, m.batter_id, m.batter)} faced ${playerLink(core, m.bowler_id, m.bowler)}
        in the ${innings(m.innings)}, with ${esc(m.situation)}. ${esc(m.outcome)}:
        ${esc(possessive(m.batting_team))} chance to win went from ${prob(m.wp_before)} to ${prob(m.wp_after)}.
        Leverage ${m.leverage}, so this ball could swing the match ${m.leverage} times as much as an average ball.`,
      from, to: from + 1,
    };
  }
  const season = view === "seasons" ? `${m.season} · ` : "";
  return {
    title: `${season}${esc(m.batting_team)}: ${plural(m.runs, "run")}, ${plural(m.wickets, "wicket")}`,
    sub: `${esc(m.match)} · over ${m.over}`,
    caption: `<strong>Over ${m.over}: ${pct(m.wpa)} WPA.</strong>
      ${esc(m.batting_team)} started the over with ${esc(m.situation)} and a ${prob(m.wp_before)} chance to win.
      ${esc(m.bowler)} bowled it; ${esc(m.batters)} batted. They scored ${plural(m.runs, "run")}
      for ${plural(m.wickets, "wicket")}, and finished it at ${prob(m.wp_after)}.`,
    from: (m.over - 1) * 6, to: m.over * 6,
  };
}

export function momentsView(app, core, moments, params) {
  if (!moments) {
    app.innerHTML = '<p class="empty-state" role="alert">Moments data could not load. Reload to try again.</p>';
    return () => {};
  }
  const view = VIEWS[params.get("view")] ? params.get("view") : "balls";
  const list = view === "balls" ? moments.balls : view === "overs" ? moments.overs
    : [...moments.season_swings].reverse();
  let pick = Number(params.get("pick"));
  if (!Number.isInteger(pick) || pick < 0 || pick >= list.length) pick = 0;

  app.innerHTML = `<section class="hero">
      <div class="hero-text"><div class="eyebrow">Big Moments</div>
        <h1>The balls that swung a season</h1>
        <p>Win probability can jump 80 points on one delivery. These are the biggest swings in IPL playoffs and
          international knockouts (T20 World Cup semis and finals, Asia Cup T20 Super Four games and finals): single balls, whole overs, and the wildest over of every IPL season.</p></div>
      <div class="controls"><div class="segmented" role="group" aria-label="Moment type">
        ${Object.entries(VIEWS).map(([key, { label }]) => `<a class="segment" href="#/moments?view=${key}"
          ${key === view ? 'aria-current="true"' : ""}>${label}</a>`).join("")}
      </div></div>
    </section>
    <section class="row">
      <section class="panel swing-panel moment-feature" id="moment-feature" aria-live="polite"></section>
      <section class="panel moment-list-panel">
        <div class="panel-head"><h2>${VIEWS[view].label}</h2><span class="note">${VIEWS[view].note}</span></div>
        <ol class="moment-list">${list.map((m, i) => {
          const d = describe(view, m, core);
          return `<li><button type="button" class="moment" data-pick="${i}" aria-pressed="${i === pick}">
            <span class="swing ${signClass(m.wpa)}">${pct(m.wpa)}</span>
            <span class="what"><span class="t">${d.title}</span><span class="s">${d.sub}</span></span>
          </button></li>`;
        }).join("")}</ol>
      </section>
    </section>`;

  const feature = app.querySelector("#moment-feature");
  let dispose = () => {};
  function show(i) {
    dispose();
    const m = list[i];
    const match = moments.matches[m.match_id];
    const d = describe(view, m, core);
    const series = match?.series ? swingSeries(match, m) : [];
    feature.innerHTML = `<div class="panel-head"><h2>${esc(match?.label ?? m.match)}</h2>
        <span class="note">${match ? `${esc(match.venue)} · ${esc(match.date)}` : ""}</span></div>
      ${series.length ? `<div class="chart swing-chart"></div>` : ""}
      <p class="swing-caption">${d.caption}</p>
      ${match ? `<p class="stat-note">${esc(match.result)}. The line is ${esc(possessive(m.batting_team))} chance to win
        through the ${innings(m.innings)}; the shaded band is the moment.</p>` : ""}
      ${series.length ? chartTable(["Overs completed", `${m.batting_team} win probability`],
        series.map((p) => [oversText(p.balls), prob(p.wp)])) : ""}`;
    dispose = series.length
      ? swingChart(feature.querySelector(".chart"), series, { from: d.from, to: d.to, team: m.batting_team })
      : () => {};
  }
  show(pick);

  app.querySelector(".moment-list").addEventListener("click", (event) => {
    const button = event.target.closest("[data-pick]");
    if (!button) return;
    pick = Number(button.dataset.pick);
    for (const b of app.querySelectorAll("[data-pick]")) b.setAttribute("aria-pressed", b === button);
    history.replaceState(null, "", `#/moments?view=${view}&pick=${pick}`);
    show(pick);
    if (window.matchMedia("(max-width: 900px)").matches) feature.scrollIntoView({ block: "start" });
  });
  return () => dispose();
}
