import { chartTable, mythChart } from "../charts.js";
import { esc, prob } from "../util.js";

const VERDICT_CLASS = { TRUE: "true", FALSE: "false", "NOT PROVEN": "unproven" };

function value(format, v) {
  if (format === "share") return prob(v);
  if (format === "swing") return `${(v * 100).toFixed(1)} points`;
  return v.toFixed(2);
}

function myth(m, i) {
  const { chart } = m;
  const rows = chart.categories.flatMap((category, c) => chart.series.map((s) =>
    [category, s.name, value(chart.format, s.values[c]), s.n ? s.n[c] : "—"]));
  return `<article class="panel myth" aria-labelledby="myth-${i}">
    <div class="myth-head">
      <span class="verdict ${VERDICT_CLASS[m.verdict] ?? "unproven"}">${esc(m.verdict)}</span>
      <h2 id="myth-${i}">“${esc(m.claim)}”</h2>
    </div>
    <p class="myth-finding">${esc(m.finding)}</p>
    ${chart.series.length > 1 ? `<div class="legend">${chart.series.map((s, j) =>
      `<span><i style="background:var(${j ? "--series-league" : "--series-knockout"})"></i>${esc(s.name)}</span>`).join("")}</div>` : ""}
    <div class="chart myth-chart" data-myth="${i}"></div>
    <p class="myth-detail">${esc(m.detail)}</p>
    <details class="myth-method"><summary>How we tested it</summary><p>${esc(m.method)}</p></details>
    ${chartTable(["Group", "Measure", "Value", chart.format === "correlation" ? "Players" : "Matches"], rows)}
  </article>`;
}

export function mythsView(app, myths) {
  if (!myths?.length) {
    app.innerHTML = '<p class="empty-state" role="alert">Myth data could not load. Reload to try again.</p>';
    return () => {};
  }
  app.innerHTML = `<section class="hero">
      <div class="hero-text"><div class="eyebrow">Myth Busters</div>
        <h1>Big-game folklore, tested</h1>
        <p>Commentators say it every playoff season. We checked each claim against IPL matches, and the
          last one against men’s T20 World Cup and T20 Asia Cup matches too.
          A verdict is <strong>true</strong> or <strong>false</strong> only when the gap is bigger than luck
          could produce (a 95% interval); otherwise it’s <strong>not proven</strong>.</p></div>
    </section>
    <p class="myth-intro">The IPL has played only a few dozen matches where the loser goes home, and international
      tournaments fewer still. That is enough to tell a big effect from luck, but not a small one, so most folklore can’t
      be settled either way yet.</p>
    <div class="myth-grid">${myths.map(myth).join("")}</div>`;
  const disposers = myths.map((m, i) =>
    mythChart(app.querySelector(`[data-myth="${i}"]`), m.chart, `${m.claim} ${m.finding}`));
  return () => disposers.forEach((d) => d());
}
