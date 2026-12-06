// Loads the JSON written by `make export` (site/data/). Each file is fetched once.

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
/** meta.json and players.json, plus lookups by slug and id. */
export function loadCore() {
  core ??= Promise.all([load("meta.json"), load("players.json")]).then(([meta, players]) => ({
    meta,
    players,
    bySlug: new Map(players.map((p) => [p.slug, p])),
    byId: new Map(players.map((p) => [p.id, p])),
  }));
  return core;
}

export const loadPlayer = (id) => load(`players/${id}.json`);
export const loadMoments = () => load("moments.json");

export const loadMyths = () => load("myths.json");
