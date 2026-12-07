// Loads the JSON written by `make export` (site/data/). Each file is fetched once.

import { createEngine } from "./engine.js";

const cache = new Map();

function load(path) {
  if (!cache.has(path)) {
    cache.set(
      path,
      fetch(`data/${path}`).then((r) => {
        if (!r.ok) throw new Error(`Couldn't load data/${path} (${r.status})`);
        return r.json();
      }),
    );
  }
  return cache.get(path);
}

let core;
/**
 * meta.json, players.json and cells.json, plus lookups by slug and id and the index engine
 * that recomputes the Clutch Index for the dashboard's filters.
 */
export function loadCore() {
  core ??= Promise.all([load("meta.json"), load("players.json"), load("cells.json")])
    .then(([meta, players, cells]) => ({
      meta,
      players,
      engine: createEngine(cells, meta),
      bySlug: new Map(players.map((p) => [p.slug, p])),
      byId: new Map(players.map((p) => [p.id, p])),
    }));
  return core;
}

export const loadPlayer = (id) => load(`players/${id}.json`);
export const loadMoments = () => load("moments.json");

export const loadMyths = () => load("myths.json");

// --- Player search, shared by the header and the dashboard ------------------------

const normalize = (s) => String(s).normalize("NFD").replace(/[̀-ͯ]/g, "")
  .toLowerCase().replace(/[.'’-]/g, " ").replace(/\s+/g, " ").trim();

const prepared = new WeakMap();
function prepare(player) {
  if (!prepared.has(player)) {
    const name = normalize(player.name);
    const knockouts = Object.values(player.stats ?? {}).reduce((sum, comp) =>
      sum + Math.max(0, ...Object.values(comp).map((role) => role?.playoff?.innings ?? 0)), 0);
    prepared.set(player, { name, tokens: name.split(" "), compact: name.replaceAll(" ", ""), knockouts });
  }
  return prepared.get(player);
}

/**
 * How well a name matches a query; lower is better, null is no match.
 * Cricsheet names use initials ("V Kohli", "MS Dhoni"), so a full first name in the query
 * matches its initial: "virat kohli" finds "V Kohli".
 */
function score({ name, tokens, compact }, q) {
  if (name === q) return 0;
  if (name.startsWith(q)) return 1;
  if (tokens.some((t) => t.startsWith(q))) return 2;
  if (name.includes(q) || compact.includes(q.replaceAll(" ", ""))) return 3;
  const words = q.split(" ");
  if (words.length > 1 && tokens.length > 1 && words[0][0] === tokens[0][0]
    && tokens.slice(1).some((t) => t.startsWith(words.at(-1)))) return 4;
  return null;
}

/** Players whose names match a query, anywhere and ignoring case; best matches first. */
export function searchPlayers(players, query, limit = 8) {
  const q = normalize(query);
  if (!q) return [];
  return players.map((player) => ({ player, info: prepare(player) }))
    .map((m) => ({ ...m, score: score(m.info, q) }))
    .filter((m) => m.score != null)
    .sort((a, b) => a.score - b.score || b.info.knockouts - a.info.knockouts
      || a.player.name.localeCompare(b.player.name))
    .slice(0, limit)
    .map((m) => m.player);
}
