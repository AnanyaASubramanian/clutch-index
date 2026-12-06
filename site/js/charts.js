import { esc, pct, prob, ROLE } from "./util.js";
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

export function quadrant(host, points, state, selected, select) {
  return responsive(host, 464, "Clutch vs Choke. Adjusted knockout WPA against league WPA per innings.", (d3, svg, width, height) => {
    const left = 28, right = width - 2, top = 0, bottom = height - 24;
    const meanX = d3.mean(points, (p) => p.x), meanY = d3.mean(points, (p) => p.y);
    // Leave room around real player positions for the corner labels and outer points.
    const scale = (key, mean, range) => {
      const radius = Math.max(0.005, d3.max(points, (p) => Math.abs(p[key] - mean))) * 1.23;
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
      .attr("x", (left + right) / 2).attr("y", height - 3).text("League / bilateral WPA →");
    svg.append("text").attr("class", "axis-title").attr("text-anchor", "middle")
      .attr("transform", `translate(12,${bottom / 2}) rotate(-90)`).text("Knockout WPA →");

    const marks = svg.selectAll("g.dot").data(points, (p) => p.key).join("g")
      .attr("class", "dot").classed("selected", (p) => p.key === selected())
      .attr("transform", (p) => `translate(${x(p.x)},${y(p.y)})`)
      .attr("role", "button").attr("tabindex", 0)
      .attr("aria-label", (p) => `Show Clutch Card for ${p.player.name}, ${p.competition.toUpperCase()}`)
      .on("click", (_, p) => {
        select(p);
        marks.classed("selected", (entry) => entry.key === selected());
        hideTooltip();
      }).on("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          event.currentTarget.dispatchEvent(new MouseEvent("click", { bubbles: true }));
        }
      });
    const tip = (event, p) => showTooltip(tipHtml(esc(p.player.name), [
      ["Team / role", `${esc(p.player.teams[0] ?? p.competition.toUpperCase())} · ${ROLE[state.role]}`],
      ["League WPA / innings", pct(p.x)], ["Knockout WPA / innings", pct(p.y)],
      ["Knockout innings", p.stats.innings], ["Clutch Index", p.stats.clutch_index],
    ]), event);
    marks.on("pointerenter pointermove focus", tip).on("pointerleave blur", hideTooltip);
    marks.append("circle").attr("class", "ring").attr("r", 9);
    marks.filter((p) => p.competition === "ipl").append("circle").attr("class", "mark").attr("r", 6);
    marks.filter((p) => p.competition !== "ipl").append("rect")
      .attr("class", "icc-mark").attr("x", -6).attr("y", -6).attr("width", 12).attr("height", 12).attr("rx", 3);

    // Skip labels whose measured boxes would overlap one another.
    const placed = [];
    for (const p of points.slice(0, 12)) {
      const px = x(p.x), py = y(p.y);
      const anchor = px > (left + right) / 2 ? "end" : "start";
      const label = svg.append("text").attr("class", "dot-label").attr("text-anchor", anchor)
        .attr("x", px + (anchor === "end" ? -10 : 10)).attr("y", py + 4).text(p.player.name);
      const box = label.node().getBBox();
      if (box.x < left || box.x + box.width > right || placed.some((b) =>
        box.x < b.x + b.width + 4 && box.x + box.width + 4 > b.x &&
        box.y < b.y + b.height + 3 && box.y + box.height + 3 > b.y)) label.remove();
      else placed.push(box);
    }
  }, true);
}

export function swingSeries(match, moment) {
  return match.series.filter(([innings]) => innings === moment.innings)
    .map(([, balls, wp]) => ({ balls, wp: moment.innings === 1 ? wp : 1 - wp }));
}

export function swingChart(host, series, moment) {
  return responsive(host, 204, `Win probability for ${moment.batting_team} in innings ${moment.innings}`, (d3, svg, width, height) => {
    const left = 38, right = width - 10, top = 8, bottom = height - 24;
    const maxBalls = Math.max((moment.over ?? 0) * 6, d3.max(series, (p) => p.balls));
    const x = d3.scaleLinear().domain([0, maxBalls]).range([left, right]);
    const y = d3.scaleLinear().domain([0, 1]).range([bottom, top]);
    svg.append("rect").attr("class", "band").attr("x", x((moment.over - 1) * 6))
      .attr("y", top).attr("width", x(6) - x(0)).attr("height", bottom - top);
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
    svg.selectAll("circle").data([low, finish]).join("circle")
      .attr("cx", (p) => x(p.balls)).attr("cy", (p) => y(p.wp)).attr("r", 5)
      .attr("fill", (_, i) => i ? "var(--accent)" : "var(--orange)");
  });
}
