// A player-search combobox: a text input with a listbox of suggestions underneath.
// Used by the header search and the dashboard's Clutch vs Choke search.

import { searchPlayers } from "./data.js";
import { COMPETITIONS, esc, latestTeam, mainRole, ROLE_TAG } from "./util.js";

/** "BAT · Royal Challengers Bengaluru · India" */
function describe(player) {
  const teams = [...new Set(COMPETITIONS.map((c) => latestTeam(player, c)).filter(Boolean))];
  return [ROLE_TAG[mainRole(player)], ...teams].filter(Boolean).join(" · ");
}

/**
 * Wire up a combobox. getPlayers() returns the players to search (they may load late);
 * onPick(player) runs when one is chosen by click or Enter.
 */
export function playerCombobox({ input, list, getPlayers, onPick }) {
  let matches = [], active = -1;

  function close() {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
  }

  function open() {
    const players = getPlayers();
    if (!players || !input.value.trim()) return close();
    matches = searchPlayers(players, input.value);
    active = -1;
    input.removeAttribute("aria-activedescendant");
    list.innerHTML = matches.length ? matches.map((p, i) =>
      `<li role="option" id="${list.id}-${i}" aria-selected="false" data-index="${i}">
        <span class="name">${esc(p.name)}</span><span class="meta">${esc(describe(p))}</span></li>`).join("")
      : '<li class="empty" role="option" aria-disabled="true" aria-selected="false">No match</li>';
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
  }

  function pick(index) {
    const player = matches[index];
    if (!player) return;
    close();
    onPick(player);
  }

  function move(step) {
    active = active === -1 && step < 0 ? matches.length - 1 : (active + step + matches.length) % matches.length;
    for (const [i, option] of [...list.children].entries()) option.setAttribute("aria-selected", i === active);
    const option = list.children[active];
    input.setAttribute("aria-activedescendant", option.id);
    option.scrollIntoView({ block: "nearest" });
  }

  input.addEventListener("input", open);
  input.addEventListener("focus", open);
  input.addEventListener("blur", close);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (!list.hidden) {
        event.preventDefault();
        close();
      }
      return;
    }
    if (list.hidden || !matches.length) return;
    if (event.key === "Enter") {
      event.preventDefault();
      pick(Math.max(0, active));
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      move(event.key === "ArrowDown" ? 1 : -1);
    }
  });
  // Keep focus in the input while choosing with the pointer.
  list.addEventListener("pointerdown", (event) => event.preventDefault());
  list.addEventListener("click", (event) => pick(Number(event.target.closest("[data-index]")?.dataset.index)));
  return { close };
}
