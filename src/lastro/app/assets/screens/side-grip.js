// The grip on the edge of a side panel (QA-2026-12-10 F-14): drag it, or give it the focus and use the arrow
// keys, to make the panel wider or narrower within its limits; a double click gives the panel its first width.
// The Reader's tree and facts and the note drawer (Decisions, Map) use it; each screen keeps its own widths
// and folds in localStorage ("lastro-side:<name>").
//
//   const grip = createGrip({ name, label, dir, width, limits, set, reset })
//     dir     +1 when moving right widens the panel (a panel on the left), -1 for a panel on the right
//     width() the panel's width now; limits() -> [min, max]
//     set(px, done)   the new width (done: the drag or the key is over, keep it)
//   panel.appendChild(grip.el); grip.sync() after the width changed from elsewhere
//
// While a grip is dragged the page carries `side-dragging` (app.css): the cursor stays a resize cursor and
// the transitions that follow a width wait, so the panel follows the pointer on the same frame.

import { h } from "../dom.js";

const KEY = "lastro-side:";
const STEP = 16;

export function readSide(name) {
  try {
    const value = JSON.parse(localStorage.getItem(KEY + name) || "{}");
    return value && typeof value === "object" ? value : {};
  } catch (e) { return {}; }
}

export function saveSide(name, patch) {
  const value = { ...readSide(name), ...patch };
  for (const k of Object.keys(value)) if (value[k] === null || value[k] === undefined) delete value[k];
  try { localStorage.setItem(KEY + name, JSON.stringify(value)); } catch (e) { /* storage off: this visit only */ }
  return value;
}

export function clampWidth(px, limits) {
  const [min, max] = limits;
  return Math.round(Math.max(min, Math.min(Math.max(min, max), px)));
}

export function createGrip(o) {
  const el = h("div", { class: "side-grip", role: "separator", tabindex: "0", "aria-orientation": "vertical",
    "aria-label": o.label, "data-side": o.name });
  const root = document.documentElement;
  let drag = null, frame = 0, want = 0;

  function sync() {
    const [min, max] = o.limits();
    el.setAttribute("aria-valuemin", String(Math.round(min)));
    el.setAttribute("aria-valuemax", String(Math.round(Math.max(min, max))));
    el.setAttribute("aria-valuenow", String(Math.round(o.width())));
  }
  const put = (px, done) => { o.set(clampWidth(px, o.limits()), done); sync(); };

  el.addEventListener("pointerdown", (ev) => {
    if (ev.button !== 0) return;
    ev.preventDefault();
    el.setPointerCapture(ev.pointerId);
    drag = { x: ev.clientX, w: o.width(), id: ev.pointerId };
    want = drag.w;
    el.classList.add("on");
    root.classList.add("side-dragging");
  });
  el.addEventListener("pointermove", (ev) => {
    if (!drag || ev.pointerId !== drag.id) return;
    want = drag.w + (ev.clientX - drag.x) * o.dir;
    if (!frame) frame = requestAnimationFrame(() => { frame = 0; if (drag) put(want, false); });
  });
  const end = (ev) => {
    if (!drag || ev.pointerId !== drag.id) return;
    cancelAnimationFrame(frame); frame = 0;
    drag = null;
    el.classList.remove("on");
    root.classList.remove("side-dragging");
    put(want, true);
  };
  el.addEventListener("pointerup", end);
  el.addEventListener("pointercancel", end);
  el.addEventListener("lostpointercapture", end);
  el.addEventListener("dblclick", () => { if (o.reset) { o.reset(); sync(); } });
  el.addEventListener("keydown", (ev) => {
    const step = ev.shiftKey ? STEP * 4 : STEP;
    const [min, max] = o.limits();
    let next = null;
    if (ev.key === "ArrowRight") next = o.width() + step * o.dir;
    else if (ev.key === "ArrowLeft") next = o.width() - step * o.dir;
    else if (ev.key === "Home") next = min;
    else if (ev.key === "End") next = max;
    if (next === null) return;
    ev.preventDefault();
    put(next, true);
  });
  return { el, sync };
}
