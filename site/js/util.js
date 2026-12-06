// Small shared helpers: escaping, number formats, labels.

const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ESC[c]);

const MINUS = "−";

/** Signed percentage from a probability change: 0.042 -> "+4.2%". */
export function pct(v, digits = 1) {
  if (v == null || Number.isNaN(v)) return "n/a";
  const x = v * 100;
  const s = Math.abs(x).toFixed(digits);
  if (Number(s) === 0) return `${(0).toFixed(digits)}%`;
  return `${x > 0 ? "+" : MINUS}${s}%`;
}

/** Plain percentage from a probability: 0.42 -> "42%". */
export function prob(v) {
  if (v == null) return "n/a";
  const x = v * 100;
  if (x > 0 && x < 1) return "<1%";
  if (x < 100 && x > 99) return ">99%";
  return `${Math.round(x)}%`;
}

/** Signed relative change: 0.071 -> "+7%". */
export function rel(v) {
  if (v == null) return "n/a";
  const x = Math.round(v * 100);
  return x === 0 ? "0%" : `${x > 0 ? "+" : MINUS}${Math.abs(x)}%`;
}

export const num = (v, digits = 1) => (v == null ? "n/a" : Number(v).toFixed(digits));
export const signClass = (v) => (v > 0 ? "pos" : v < 0 ? "neg" : "");

export function ordinal(n) {
  const s = ["th", "st", "nd", "rd"];
  const v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}

export function initials(name) {
  const parts = String(name).replace(/\./g, " ").split(/\s+/).filter(Boolean);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

export const ROLE = { bat: "Batter", bowl: "Bowler" };
export const ROLE_PLURAL = { bat: "Batters", bowl: "Bowlers" };
export const ROLE_TAG = { bat: "BAT", bowl: "BOWL" };

export const QUADRANT_TEXT = {
  big_game_hunter: "Above average in league games, and in knockouts too.",
  rise_to_the_occasion: "Below average in league games, but above average when it's knockout or bust.",
  flat_track_bully: "Above average in league games, but below average in knockouts.",
  quiet_in_big_games: "Below average in league games, and in knockouts too.",
};

export const QUADRANT_COLOR = {
  big_game_hunter: "var(--q-big_game_hunter)",
  rise_to_the_occasion: "var(--q-rise_to_the_occasion)",
  flat_track_bully: "var(--q-flat_track_bully)",
  quiet_in_big_games: "var(--q-quiet_in_big_games)",
};

export function oversText(balls) {
  return `${Math.floor(balls / 6)}${balls % 6 ? `.${balls % 6}` : ""}`;
}

export function debounce(fn, ms) {
  let t;
  return (...args) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...args), ms);
  };
}

/** The player's stats for one role and split (playoff, elimination, league, all). */
export const statsFor = (player, role, split, competition = "ipl") => player?.stats?.[competition]?.[role]?.[split] ?? null;

export const roles = (player) => ["bat", "bowl"].filter((r) => player.stats.ipl[r]);

/** The role with more knockout innings: the one a player is best known for in big games. */
export function mainRole(player) {
  const rs = roles(player);
  return rs.sort((a, b) => (statsFor(player, b, "playoff")?.innings ?? 0) - (statsFor(player, a, "playoff")?.innings ?? 0))[0];
}

/** Possessive of a team name: "Mumbai Indians" -> "Mumbai Indians’", "Gujarat Lions" -> "Gujarat Lions’". */
export const possessive = (name) => `${name}${/s$/.test(name) ? "’" : "’s"}`;
