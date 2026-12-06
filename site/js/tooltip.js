// One shared tooltip, positioned next to the pointer (or the focused element).

const el = () => document.getElementById("tooltip");

export function showTooltip(html, event) {
  const tip = el();
  tip.innerHTML = html;
  tip.hidden = false;
  let x, y;
  if (event && "clientX" in event && event.clientX) {
    x = event.clientX;
    y = event.clientY;
  } else {
    const r = (event?.currentTarget ?? event?.target)?.getBoundingClientRect?.();
    x = r ? r.left + r.width / 2 : 0;
    y = r ? r.top : 0;
  }
  const { width, height } = tip.getBoundingClientRect();
  const pad = 14;
  let left = x + pad;
  let top = y + pad;
  if (left + width > window.innerWidth - 8) left = x - width - pad;
  if (top + height > window.innerHeight - 8) top = y - height - pad;
  tip.style.left = `${Math.max(8, left)}px`;
  tip.style.top = `${Math.max(8, top)}px`;
}

export function hideTooltip() {
  el().hidden = true;
}

/** Tooltip markup: a title and label/value rows (values are already escaped). */
export function tipHtml(title, rows) {
  return (
    `<div class="tt-title">${title}</div>` +
    rows.map(([k, v]) => `<div class="tt-row"><span>${k}</span><b>${v}</b></div>`).join("")
  );
}
