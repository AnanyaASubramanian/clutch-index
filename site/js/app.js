import { clutchCard } from "./card.js";
import { loadCore, loadMoments, loadMyths } from "./data.js";
import { hideTooltip } from "./tooltip.js";
import { COMP_LABEL, competitionsOf, esc, mainRole, statsFor } from "./util.js";
import { dashboard } from "./views/dashboard.js";
import { methodView } from "./views/method.js";
import { momentsView } from "./views/moments.js";
import { mythsView } from "./views/myths.js";
import { playersView } from "./views/players.js";

const app = document.querySelector("#app");
const input = document.querySelector("#search");
const results = document.querySelector("#search-results");
let core, moments, myths, cleanup, previousRoute, pendingFocus;
let matches = [], active = -1;

function route() {
  const [path, query] = location.hash.slice(1).split("?");
  const params = new URLSearchParams(query);
  const min = Number(params.get("min"));
  return {
    path: path || "/",
    params,
    role: params.get("role") === "bowl" ? "bowl" : "bat",
    split: params.get("split") === "elimination" ? "elimination" : "playoff",
    comp: ["ipl", "icc"].includes(params.get("comp")) ? params.get("comp") : "all",
    // null: each competition uses its own default (meta.defaults.min_knockout_innings).
    min: Number.isInteger(min) && min >= 1 && min <= 999 ? min : null,
  };
}

const TITLES = {
  dashboard: "Dashboard", players: "Player Cards", moments: "Big Moments", myths: "Myth Busters", method: "Method",
};

function empty(title, description) {
  app.innerHTML = `<section class="panel coming"><h1>${title}</h1><p>${description}</p>
    <a href="#/">Dashboard</a></section>`;
}

function playerPage(player, state) {
  const comps = competitionsOf(player);
  const competition = comps.includes(state.comp) ? state.comp : comps[0];
  const own = { ...player, stats: { [competition]: player.stats[competition] } };
  const asked = location.hash.includes("role=") ? state.role : mainRole(own);
  const role = statsFor(player, asked, "playoff", competition) ? asked : mainRole(own);
  const split = state.split;
  const stats = statsFor(player, role, split, competition);
  const switcher = comps.length > 1 ? `<nav class="segmented comp-switch" aria-label="Competition">
    ${comps.map((c) => `<a class="segment" href="#/player/${esc(player.slug)}?comp=${c}&role=${role}&split=${split}"
      ${c === competition ? 'aria-current="true"' : ""}>${COMP_LABEL[c]} knockouts</a>`).join("")}</nav>` : "";
  if (!stats) {
    empty(esc(player.name), "No knockout innings for this role and stage. Try All playoffs.");
    return;
  }
  app.innerHTML = `<div class="player-preview">${switcher}${clutchCard(
    { player, stats, competition, quadrant: stats.quadrant }, { role, split }, core.meta)}</div>`;
}

function render() {
  if (!core) return;
  cleanup?.();
  cleanup = null;
  hideTooltip();
  const state = route();
  const page = state.path.split("/")[1] || "dashboard";
  document.querySelectorAll("[data-nav]").forEach((link) => {
    if (link.dataset.nav === (page === "player" ? "players" : page)) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  let title = TITLES[page];
  if (state.path === "/") {
    cleanup = dashboard(app, core, moments, myths, state);
  } else if (page === "moments") {
    cleanup = momentsView(app, core, moments, state.params);
  } else if (page === "myths") {
    cleanup = mythsView(app, myths);
  } else if (page === "method") {
    cleanup = methodView(app, core.meta);
  } else if (page === "players") {
    cleanup = playersView(app, core);
  } else if (page === "player") {
    const player = core.bySlug.get(state.path.split("/")[2]);
    title = player ? player.name : "Player unavailable";
    if (!player) empty("Player unavailable", "Search for another player by name.");
    else playerPage(player, state);
  } else {
    title = "Page unavailable";
    empty(title, "Return to the dashboard to continue.");
  }
  document.title = `The Clutch Index — ${title}`;
  if (pendingFocus) {
    app.querySelector(pendingFocus)?.focus({ preventScroll: true });
    pendingFocus = null;
  } else if (previousRoute && previousRoute !== state.path) {
    app.focus();
    window.scrollTo(0, 0);
  }
  previousRoute = state.path;
}

function updateFilter(control, value) {
  const state = { ...route(), [control.dataset.filter]: value };
  const { comp, role, split, min } = state;
  const hash = `#/?${new URLSearchParams({ comp, role, split, ...(min == null ? {} : { min }) })}`;
  if (hash === location.hash) return;
  pendingFocus = `[data-filter="${control.dataset.filter}"]${control.dataset.value ? `[data-value="${control.dataset.value}"]` : ""}`;
  location.hash = hash;
}

app.addEventListener("change", (event) => {
  const control = event.target;
  if (control.dataset.filter !== "min") return;
  if (!control.value) {
    updateFilter(control, null);
    return;
  }
  if (!control.validity.valid) {
    control.value = route().min ?? "";
    return;
  }
  updateFilter(control, control.valueAsNumber);
});

app.addEventListener("click", async (event) => {
  const control = event.target.closest("button");
  if (control?.dataset.filter) updateFilter(control, control.dataset.value);
  if (!control?.dataset.share) return;
  const path = new URL(control.dataset.share, location.href).href;
  const status = control.nextElementSibling;
  status.hidden = false;
  try {
    await navigator.clipboard.writeText(path);
    status.textContent = "Player link copied.";
  } catch {
    status.textContent = "";
    const link = document.createElement("input");
    link.value = path;
    link.readOnly = true;
    link.setAttribute("aria-label", "Player link");
    status.append(link);
    link.select();
  }
});

function closeSearch() {
  results.hidden = true;
  input.setAttribute("aria-expanded", "false");
  input.removeAttribute("aria-activedescendant");
  active = -1;
}

function search() {
  const query = input.value.trim().toLowerCase();
  if (!core || !query) return closeSearch();
  matches = core.players.filter((p) => p.name.toLowerCase().includes(query)).slice(0, 8);
  active = -1;
  input.removeAttribute("aria-activedescendant");
  results.innerHTML = matches.length ? matches.map((p, i) =>
    `<li role="option" id="player-option-${i}" aria-selected="false" data-index="${i}">
      <span>${esc(p.name)}</span><span class="meta">${p.first_season}–${p.last_season}</span></li>`).join("")
    : '<li class="empty" role="option" aria-disabled="true">No matching players</li>';
  results.hidden = false;
  input.setAttribute("aria-expanded", "true");
}

function openPlayer(index) {
  const player = matches[index];
  if (!player) return;
  input.value = "";
  closeSearch();
  location.hash = `#/player/${player.slug}`;
}

input.addEventListener("input", search);
input.addEventListener("focus", search);
input.addEventListener("blur", closeSearch);
input.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeSearch();
  if (results.hidden || !matches.length) return;
  if (event.key === "Enter") {
    event.preventDefault();
    openPlayer(Math.max(0, active));
  }
  if (!["ArrowDown", "ArrowUp"].includes(event.key)) return;
  event.preventDefault();
  active = active === -1 && event.key === "ArrowUp" ? matches.length - 1
    : (active + (event.key === "ArrowDown" ? 1 : -1) + matches.length) % matches.length;
  for (const [i, option] of [...results.children].entries()) option.setAttribute("aria-selected", i === active);
  input.setAttribute("aria-activedescendant", results.children[active].id);
});
results.addEventListener("pointerdown", (event) => event.preventDefault());
results.addEventListener("click", (event) => openPlayer(Number(event.target.closest("[data-index]")?.dataset.index)));
document.querySelector(".skip-link").addEventListener("click", (event) => {
  event.preventDefault();
  app.focus();
});
window.addEventListener("hashchange", render);

try {
  [core, moments, myths] = await Promise.all([
    loadCore(), loadMoments().catch(() => null), loadMyths().catch(() => null),
  ]);
  const updated = core.meta.source.downloaded_at;
  if (updated) {
    document.querySelector("#data-date").textContent =
      `· Data updated ${new Intl.DateTimeFormat("en", { dateStyle: "medium", timeZone: "UTC" }).format(new Date(updated))}`;
  }
  render();
} catch (error) {
  app.innerHTML = '<p class="empty-state" role="alert">The dashboard data could not load. Reload to try again.</p>';
  console.error(error);
}
