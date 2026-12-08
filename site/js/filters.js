// Dashboard filters: defaults, presets, and their place in the URL hash. Only filters that
// differ from the default are written, so the plain dashboard URL stays short and any
// filtered view can be shared.

export const QUADRANTS = ["big_game_hunter", "rise_to_the_occasion", "flat_track_bully", "quiet_in_big_games"];
export const ROLES = ["bat", "bowl", "all"];
export const PITCHES = ["flat", "balanced", "bowler_friendly"];
export const MIN_INNINGS_MAX = 20;
export const MIN_HL_MAX = 600;

/** The competition presets: every competition, the IPL's pool, or ICC-run events. */
export function presets(meta) {
  const all = meta.competitions.map((c) => c.key);
  return {
    all,
    ipl: meta.competitions.filter((c) => c.pool === "ipl").map((c) => c.key),
    icc: meta.competitions.filter((c) => c.organiser === "ICC").map((c) => c.key),
  };
}

export function defaults(meta, seasons) {
  return {
    comps: presets(meta).all,
    from: seasons[0],
    to: seasons.at(-1),
    split: meta.defaults.split,
    role: "bat",
    teams: [],
    min: meta.defaults.min_knockout_innings,
    hl: 0,
    quads: [],
    pitches: [...PITCHES],
    venues: [],
  };
}

const venueKeys = (meta) => meta.pitch.venues.map((v) => v.key);
const orAll = (picked) => (picked.length ? picked : [...PITCHES]);
const list = (value) => (value ? value.split(",").filter(Boolean) : []);
const same = (a, b) => a.length === b.length && a.every((x) => b.includes(x));
const intIn = (value, lo, hi, fallback) => {
  const n = Number(value);
  return value != null && value !== "" && Number.isInteger(n) && n >= lo && n <= hi ? n : fallback;
};

/** Filters from the hash's query parameters; anything invalid falls back to its default. */
export function parseFilters(params, meta, seasons) {
  const d = defaults(meta, seasons);
  const keys = d.comps;
  let comps = list(params.get("comps")).filter((c) => keys.includes(c));
  // Older links: comp=ipl / intl / icc / all.
  const legacy = { ipl: presets(meta).ipl, icc: presets(meta).icc, all: keys,
    intl: meta.competitions.filter((c) => c.pool === "intl").map((c) => c.key) };
  if (!comps.length) comps = legacy[params.get("comp")] ?? keys;
  comps = keys.filter((c) => comps.includes(c));
  let from = intIn(params.get("from"), d.from, d.to, d.from);
  let to = intIn(params.get("to"), d.from, d.to, d.to);
  if (from > to) [from, to] = [to, from];
  return {
    comps,
    from,
    to,
    split: params.get("split") === "elimination" ? "elimination" : "playoff",
    role: ROLES.includes(params.get("role")) ? params.get("role") : d.role,
    teams: list(params.get("teams")),
    min: intIn(params.get("min"), 1, MIN_INNINGS_MAX, d.min),
    hl: intIn(params.get("hl"), 0, MIN_HL_MAX, d.hl),
    quads: list(params.get("quads")).filter((q) => QUADRANTS.includes(q)),
    pitches: params.has("pitch") ? orAll(PITCHES.filter((p) => list(params.get("pitch")).includes(p))) : d.pitches,
    venues: list(params.get("venues")).filter((v) => venueKeys(meta).includes(v)),
  };
}

/** The dashboard URL for these filters and, optionally, a focused player's slug. */
export function filtersHash(f, meta, seasons, player) {
  const d = defaults(meta, seasons);
  const params = new URLSearchParams();
  if (!same(f.comps, d.comps)) params.set("comps", f.comps.join(","));
  if (f.from !== d.from) params.set("from", f.from);
  if (f.to !== d.to) params.set("to", f.to);
  if (f.split !== d.split) params.set("split", f.split);
  if (f.role !== d.role) params.set("role", f.role);
  if (f.teams.length) params.set("teams", f.teams.join(","));
  if (f.min !== d.min) params.set("min", f.min);
  if (f.hl !== d.hl) params.set("hl", f.hl);
  if (f.quads.length && f.quads.length < QUADRANTS.length) params.set("quads", f.quads.join(","));
  if (f.pitches.length < PITCHES.length) params.set("pitch", f.pitches.join(","));
  if (f.venues.length) params.set("venues", f.venues.join(","));
  if (player) params.set("player", player);
  const query = params.toString();
  return `#/${query ? `?${query}` : ""}`;
}

/** Which preset the competitions match, if any. */
export function presetOf(f, meta) {
  return Object.entries(presets(meta)).find(([, comps]) => same(comps, f.comps))?.[0] ?? null;
}

/** Filters set in the panel that differ from the default (for the Filters button's badge). */
export function activeCount(f, meta, seasons) {
  const d = defaults(meta, seasons);
  return [
    !presetOf(f, meta),
    f.from !== d.from || f.to !== d.to,
    f.teams.length > 0,
    f.min !== d.min,
    f.hl !== d.hl,
    f.quads.length > 0 && f.quads.length < QUADRANTS.length,
    f.pitches.length < PITCHES.length,
    f.venues.length > 0,
  ].filter(Boolean).length;
}

/** True when the view covers every competition of a pool, every season, ground and pitch. */
export const fullPool = (f, meta, seasons, pool) =>
  meta.competitions.filter((c) => c.pool === pool).every((c) => f.comps.includes(c.key))
  && f.from === seasons[0] && f.to === seasons.at(-1)
  && !f.venues.length && f.pitches.length === PITCHES.length;
