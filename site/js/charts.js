import { esc, POOL_LABEL, POOLS, latestTeam, oversText, pct, prob, ROLE } from "./util.js";
import { showTooltip, hideTooltip, tipHtml } from "./tooltip.js";

export function chartTable(headers, rows) {
  return `<details class="chart-data"><summary>Show data table</summary>
    <div class="table-wrap" tabindex="0"><table><thead><tr>
      ${headers.map((h) => `<th scope="col">${esc(h)}</th>`).join("")}
    </tr></thead><tbody>${rows.map((row) => `<tr>${row.map((cell) => `<td>${esc(cell)}</td>`).join("")}</tr>`).join("")}
    </tbody></table></div></details>`;
}

// Match the SVG viewBox to the container so type and point sizes stay readable.
function responsive(host, height, label, draw, interactive = false) {
  const d3 = globalThis.d3;
  if (!d3) {
    host.textContent = "Chart unavailable. The source values are in the data table.";
    return () => {};
  }
  const svg = d3.select(host).append("svg")
    .attr("role", interactive ? "group" : "img").attr("aria-label", label);
  let previousWidth;
  const render = () => {
    const width = Math.floor(host.clientWidth);
    if (!width || width === previousWidth) return;
    previousWidth = width;
    svg.attr("viewBox", `0 0 ${width} ${height}`);
    svg.selectAll("*").remove();
    draw(d3, svg, width, height);
  };
  render();
  const observer = new ResizeObserver(render);
  observer.observe(host);
  return () => observer.disconnect();
}

/**
 * The Clutch vs Choke scatter. points: every player the filters show; they set the axes and
 * the average lines. focus: one player's points (one per pool), or null. In focus mode only
 * the focus points are drawn, labelled and ringed, joined by a line when there are several,
 * at their true place against everyone else's average. selected() is the key of the point
 * whose Clutch Card is showing; refresh() re-applies it without redrawing.
 */
export function quadrant(host, points, state, { focus = null, centre = null, selected, select }) {
  let refresh = () => {};
  const drawn = focus ?? points;
  const base = points.length ? points : drawn;
  const dispose = responsive(host, 464, "Clutch vs Choke. Adjusted knockout WPA against league WPA per innings.", (d3, svg, width, height) => {
    const left = 28, right = width - 2, top = 0, bottom = height - 24;
    // The average lines: given (the average before a quadrant filter), or of the points drawn.
    const meanX = centre?.x ?? d3.mean(base, (p) => p.x), meanY = centre?.y ?? d3.mean(base, (p) => p.y);
    // Leave room around real player positions for the corner labels and outer points.
    const scale = (key, mean, range) => {
      const radius = Math.max(0.005, d3.max([...base, ...drawn], (p) => Math.abs(p[key] - mean))) * 1.23;
      return d3.scaleLinear().domain([mean - radius, mean + radius]).range(range);
    };
    const x = scale("x", meanX, [left, right]);
    const y = scale("y", meanY, [bottom, top]);
    const mx = x(meanX), my = y(meanY);
    const rect = (x1, y1, x2, y2, fill) => svg.append("rect")
      .attr("x", x1).attr("y", y1).attr("width", x2 - x1).attr("height", y2 - y1).attr("fill", fill);
    rect(mx, top, right, my, "var(--lime-tint)");
    rect(left, my, mx, bottom, "var(--orange-tint)");
    const line = (x1, y1, x2, y2, dashed = false) => svg.append("line")
      .attr("x1", x1).attr("y1", y1).attr("x2", x2).attr("y2", y2)
      .attr("stroke", dashed ? "var(--grid)" : "var(--axis)").attr("stroke-dasharray", dashed ? "4 4" : null);
    line(mx, top, mx, bottom, true);
    line(left, my, right, my, true);
    line(left, top, left, bottom);
    line(left, bottom, right, bottom);
    const corners = [
      [left + 12, 19, "start", "RISE TO THE OCCASION", "--sky"],
      [right - 12, 19, "end", "BIG-GAME HUNTERS", "--accent"],
      [left + 12, bottom - 10, "start", "QUIET IN BIG GAMES", "--slate"],
      [right - 12, bottom - 10, "end", "FLAT-TRACK BULLIES", "--peach"],
    ];
    for (const [cx, cy, anchor, label, color] of corners) {
      const words = width < 480 ? label.split(" ").reduce((lines, word) => {
        if ((lines.at(-1) + " " + word).length > 15) lines.push(word);
        else lines[lines.length - 1] = (lines.at(-1) + " " + word).trim();
        return lines;
      }, [""]) : [label];
      const text = svg.append("text").attr("class", "quad-label").attr("fill", `var(${color})`)
        .attr("text-anchor", anchor).attr("y", cy - (cy > 30 ? 13 * (words.length - 1) : 0));
      text.selectAll("tspan").data(words).join("tspan").attr("x", cx).attr("dy", (_, i) => i ? 13 : 0).text((word) => word);
    }
    svg.append("text").attr("class", "axis-title").attr("text-anchor", "middle")
      .attr("x", (left + right) / 2).attr("y", height - 3).text("League / group-stage WPA →");
    svg.append("text").attr("class", "axis-title").attr("text-anchor", "middle")
      .attr("transform", `translate(12,${bottom / 2}) rotate(-90)`).text("Knockout WPA →");

    if (focus && focus.length > 1) {
      svg.append("path").attr("class", "focus-link")
        .attr("d", d3.line()(focus.map((p) => [x(p.x), y(p.y)])));
    }
    const marks = svg.selectAll("g.dot").data(drawn, (p) => p.key).join("g")
      .attr("class", focus ? "dot spot" : "dot")
      .attr("transform", (p) => `translate(${x(p.x)},${y(p.y)})`)
      .attr("role", "button").attr("tabindex", 0)
      .attr("aria-label", (p) => `Show Clutch Card for ${p.player.name}, ${POOL_LABEL[p.competition]}`)
      .on("click", (_, p) => {
        select(p);
        hideTooltip();
      }).on("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          event.currentTarget.dispatchEvent(new MouseEvent("click", { bubbles: true }));
        }
      });
    const tip = (event, p) => showTooltip(tipHtml(esc(p.player.name), [
      ["Team / role", `${esc(latestTeam(p.player, p.competition) || POOL_LABEL[p.competition])} · ${ROLE[state.role]}`],
      ["Competition", POOL_LABEL[p.competition]],
      ["League WPA / innings", pct(p.x)], ["Knockout WPA / innings", pct(p.y)],
      [p.stats.per === "match" ? "Knockout matches" : "Knockout innings", p.stats.innings],
      ...(p.flatShare == null || Number.isNaN(p.flatShare) ? [] : [["Knockout balls on flat pitches", prob(p.flatShare)]]),
      ["Clutch Index", p.stats.clutch_index],
    ]), event);
    marks.on("pointerenter pointermove focus", tip).on("pointerleave blur", hideTooltip);
    marks.append("circle").attr("class", "ring").attr("r", 9);
    // The first pool (the IPL) is drawn as circles, every other pool as squares.
    marks.filter((p) => p.competition === POOLS[0]).append("circle").attr("class", "mark").attr("r", 6);
    marks.filter((p) => p.competition !== POOLS[0]).append("rect")
      .attr("class", "icc-mark").attr("x", -6).attr("y", -6).attr("width", 12).attr("height", 12).attr("rx", 3);

    // Labels: every focus point's, always; otherwise the top names whose boxes don't collide.
    const labels = svg.append("g");
    const drawLabels = () => {
      labels.selectAll("*").remove();
      const placed = [];
      const forced = focus ?? [];
      const rest = focus ? [] : points.slice(0, 12);
      for (const p of [...forced, ...rest]) {
        const isSpot = Boolean(focus);
        const px = x(p.x), py = y(p.y);
        const anchor = px > (left + right) / 2 ? "end" : "start";
        const offset = isSpot ? 14 : 10;
        const label = labels.append("text").attr("class", `dot-label${isSpot ? " spot-label" : ""}`)
          .attr("text-anchor", anchor).attr("x", px + (anchor === "end" ? -offset : offset)).attr("y", py + 4)
          .text(forced.length > 1 ? `${p.player.name} · ${POOL_LABEL[p.competition]}` : p.player.name);
        let box = label.node().getBBox();
        if (isSpot && (box.x < left || box.x + box.width > right)) {
          const flipped = anchor === "end" ? "start" : "end";
          label.attr("text-anchor", flipped).attr("x", px + (flipped === "end" ? -offset : offset));
          box = label.node().getBBox();
        }
        const collides = placed.some((b) => box.x < b.x + b.width + 4 && box.x + box.width + 4 > b.x &&
          box.y < b.y + b.height + 3 && box.y + box.height + 3 > b.y);
        if (!isSpot && (box.x < left || box.x + box.width > right || collides)) label.remove();
        else placed.push(box);
      }
    };
    refresh = () => {
      marks.classed("selected", (p) => p.key === selected());
      labels.raise();
      drawLabels();
    };
    refresh();
  }, true);
  return { dispose, refresh: () => refresh() };
}

export function swingSeries(match, moment) {
  return match.series.filter(([innings]) => innings === moment.innings)
    .map(([, balls, wp]) => ({ balls, wp: moment.innings === 1 ? wp : 1 - wp }));
}

/** Legal balls bowled before a ball labelled in cricket notation: "17.3" -> 104. */
export function ballsBefore(label) {
  const [over, ball] = String(label).split(".").map(Number);
  return over * 6 + ball - 1;
}

/**
 * Win probability through one innings, with the moment shaded.
 * highlight: { from, to } in legal balls, and team (whose win probability is drawn).
 */
export function swingChart(host, series, highlight) {
  const { from, to, team } = highlight;
  return responsive(host, 204, `Win probability for ${team} through the innings`, (d3, svg, width, height) => {
    const left = 38, right = width - 10, top = 8, bottom = height - 24;
    const maxBalls = Math.max(to, d3.max(series, (p) => p.balls));
    const x = d3.scaleLinear().domain([0, maxBalls]).range([left, right]);
    const y = d3.scaleLinear().domain([0, 1]).range([bottom, top]);
    svg.append("rect").attr("class", "band").attr("x", x(from))
      .attr("y", top).attr("width", Math.max(4, x(to) - x(from))).attr("height", bottom - top);
    svg.append("line").attr("x1", left).attr("x2", right).attr("y1", y(0.5)).attr("y2", y(0.5))
      .attr("stroke", "var(--grid)").attr("stroke-dasharray", "4 4");
    svg.selectAll(".y-tick").data([1, 0.5, 0]).join("text").attr("class", "axis-title y-tick")
      .attr("x", left - 7).attr("y", (p) => y(p) + 4).attr("text-anchor", "end").text(prob);
    const overs = Math.ceil(maxBalls / 6);
    svg.selectAll(".x-tick").data([1, Math.ceil(overs / 2), overs]).join("text")
      .attr("class", "axis-title x-tick").attr("x", (_, i) => [left, (left + right) / 2, right][i])
      .attr("y", height - 4).attr("text-anchor", (_, i) => ["start", "middle", "end"][i])
      .text((over, i) => i === 0 ? `Over ${over}` : over);
    svg.append("path").datum(series).attr("class", "line")
      .attr("d", d3.line().x((p) => x(p.balls)).y((p) => y(p.wp)));
    const finish = series.at(-1);
    const low = d3.least(series.slice(0, -1), (p) => p.wp) ?? finish;
    svg.selectAll("circle.end-dot").data([low, finish]).join("circle").attr("class", "end-dot")
      .attr("cx", (p) => x(p.balls)).attr("cy", (p) => y(p.wp)).attr("r", 5)
      .attr("fill", (_, i) => i ? "var(--accent)" : "var(--orange)");

    // Crosshair: the win probability after each legal ball, under the pointer.
    const cross = svg.append("g").attr("class", "crosshair").style("display", "none");
    cross.append("line").attr("y1", top).attr("y2", bottom);
    cross.append("circle").attr("r", 5);
    const bisect = d3.bisector((p) => p.balls).center;
    svg.append("rect").attr("x", left).attr("y", top).attr("width", right - left)
      .attr("height", bottom - top).attr("fill", "transparent")
      .on("pointermove", (event) => {
        const p = series[bisect(series, x.invert(d3.pointer(event)[0]))];
        cross.style("display", null);
        cross.select("line").attr("x1", x(p.balls)).attr("x2", x(p.balls));
        cross.select("circle").attr("cx", x(p.balls)).attr("cy", y(p.wp));
        showTooltip(tipHtml(`After ${oversText(p.balls)} overs`, [[`${esc(team)} win chance`, prob(p.wp)]]), event);
      })
      .on("pointerleave", () => {
        cross.style("display", "none");
        hideTooltip();
      });
  });
}

const FORMATS = {
  share: (v) => prob(v),
  swing: (v) => `${(v * 100).toFixed(1)} pts`,
  correlation: (v) => `${v < 0 ? "−" : v > 0 ? "+" : ""}${Math.abs(v).toFixed(2)}`,
};
const SERIES_COLORS = ["var(--series-knockout)", "var(--series-league)"];
// One series split into league and knockout rows: colour each row by what it is.
const rowColor = (category) => /knockout/i.test(category) ? SERIES_COLORS[0] : SERIES_COLORS[1];

/** Horizontal bars for a myth: one group per category, one bar per series. */
export function mythChart(host, chart, label) {
  const format = FORMATS[chart.format];
  const n = chart.series.length;
  const bar = 18, gap = 2, groupGap = 18;
  const groupHeight = n * bar + (n - 1) * gap;
  const height = 8 + chart.categories.length * (groupHeight + groupGap) + 18;
  const values = chart.series.flatMap((s) => s.values);
  return responsive(host, height, label, (d3, svg, width) => {
    const labelWidth = Math.min(120, width * 0.3);
    const left = labelWidth + 12, right = width - 64;
    let domain;
    if (chart.format === "share") domain = [0, 1];
    else if (chart.format === "correlation") domain = [Math.min(0, d3.min(values)) - 0.15, Math.max(0.5, d3.max(values) + 0.05)];
    else domain = [0, d3.max(values) * 1.1];
    const x = d3.scaleLinear().domain(domain).range([left, right]);
    const zero = x(Math.max(domain[0], 0));
    const bottom = height - 18;
    svg.append("line").attr("x1", zero).attr("x2", zero).attr("y1", 0).attr("y2", bottom).attr("stroke", "var(--axis)");
    if (chart.reference != null && chart.reference !== 0) {
      svg.append("line").attr("x1", x(chart.reference)).attr("x2", x(chart.reference))
        .attr("y1", 0).attr("y2", bottom).attr("stroke", "var(--grid)").attr("stroke-dasharray", "4 4");
      svg.append("text").attr("class", "axis-title").attr("x", x(chart.reference)).attr("y", height - 3)
        .attr("text-anchor", "middle").text(format(chart.reference));
    }
    svg.append("text").attr("class", "axis-title").attr("x", zero).attr("y", height - 3)
      .attr("text-anchor", "middle").text(format(Math.max(domain[0], 0)));
    chart.categories.forEach((category, c) => {
      const y0 = 8 + c * (groupHeight + groupGap);
      svg.append("text").attr("class", "bar-label").attr("x", labelWidth).attr("y", y0 + groupHeight / 2 + 4)
        .attr("text-anchor", "end").text(category);
      chart.series.forEach((series, s) => {
        const v = series.values[c];
        const y = y0 + s * (bar + gap);
        const x0 = Math.min(zero, x(v)), w = Math.max(2, Math.abs(x(v) - zero));
        const g = svg.append("g").attr("class", "bar").attr("tabindex", 0)
          .attr("aria-label", `${category}, ${series.name}: ${format(v)}`);
        g.append("rect").attr("x", x0).attr("y", y).attr("width", w).attr("height", bar).attr("rx", 4)
          .attr("fill", n === 1 ? rowColor(category) : SERIES_COLORS[s]);
        g.append("text").attr("class", "bar-value").attr("y", y + bar / 2 + 4)
          .attr("x", v < 0 ? x0 - 6 : x0 + w + 6).attr("text-anchor", v < 0 ? "end" : "start").text(format(v));
        const rows = [[esc(series.name), format(v)]];
        if (series.n) rows.push([chart.format === "correlation" ? "Players" : "Matches", series.n[c].toLocaleString("en")]);
        g.on("pointerenter pointermove focus", (event) => showTooltip(tipHtml(esc(category), rows), event))
          .on("pointerleave blur", hideTooltip);
      });
    });
  });
}
