// Recompute the Clutch Index with the site's engine (site/js/engine.js) from cells.json, for
// every competition and season, and compare with the pipeline's players.json.
// Usage: node engine_parity.mjs <site/data dir>. Prints a JSON summary; exits 1 on mismatch.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { createEngine } from "../../site/js/engine.js";

const dir = process.argv[2];
const read = (f) => JSON.parse(readFileSync(join(dir, f), "utf8"));
const [meta, players, cells] = [read("meta.json"), read("players.json"), read("cells.json")];
const engine = createEngine(cells, meta);
const comps = meta.competitions.map((c) => c.key);
const [from, to] = [engine.seasons[0], engine.seasons.at(-1)];
const problems = [];
let compared = 0;
const close = (a, b, tol = 1e-6) => (a == null && b == null) || Math.abs(a - b) <= tol * Math.max(1, Math.abs(b));
// Two players whose indexes differ by less than the cells' rounding can be ranked either
// way: cells.json rounds each cell's WPA to 6 decimals, which moves an index by up to about
// 1e-5 points. Their percentiles may then swap.
const nearTie = (map, id) => {
  const mine = map.get(id).index;
  return [...map].some(([other, r]) => other !== id && Math.abs(r.index - mine) < 1e-3);
};
for (const split of meta.knockout_splits) {
  const view = engine.compute({ comps, from, to, split });
  for (const p of players) {
    for (const [pool, roles] of Object.entries(p.stats)) {
      for (const [role, splits] of Object.entries(roles)) {
        const want = splits[split];
        const got = view[pool]?.[role]?.get(p.id);
        if (!want) {
          if (got) problems.push([p.name, pool, role, split, "extra"]);
          continue;
        }
        compared += 1;
        if (!got) { problems.push([p.name, pool, role, split, "missing"]); continue; }
        const g = got.stats;
        for (const k of ["innings", "balls", "runs", "dismissals", "clutch_index", "percentile", "quadrant"]) {
          if (g[k] === want[k]) continue;
          if (k === "percentile" && Math.abs(g[k] - want[k]) <= 2 && nearTie(view[pool][role], p.id)) continue;
          problems.push([p.name, pool, role, split, k, g[k], want[k]]);
        }
        for (const k of ["wpa", "wpa_per_innings", "adj_wpa_per_innings", "league_adj_wpa_per_innings"]) {
          if (!close(g[k], want[k], 2e-4)) problems.push([p.name, pool, role, split, k, g[k], want[k]]);
        }
        for (const [k, digits] of [["strike_rate", 1], ["economy", 2], ["high_leverage_balls", 0], ["pressure_gap", 3]]) {
          const ours = got.all[k] == null ? null : Number(got.all[k].toFixed(digits));
          const theirs = splits.all?.[k] ?? null;
          if (k in got.all && ours !== theirs && !close(ours, theirs, 10 ** -digits)) problems.push([p.name, pool, role, "all", k, ours, theirs]);
        }
      }
    }
  }
}
console.log(JSON.stringify({ compared, problems: problems.length, examples: problems.slice(0, 15) }));
process.exit(problems.length ? 1 : 0);
