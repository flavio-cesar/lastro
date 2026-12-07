// One tooltip for the whole app, with the brand's look, for every element that has data-tip="...".
//
// It shows fast with the mouse (a short pause so passing over a row does not flash it), at once on
// keyboard focus, and on a long press with a finger (the press then does not click). Escape, leaving,
// scrolling or a click hide it. The text is also the element's accessible name or description:
// aria-describedby points at the tooltip while it shows, and an icon-only button keeps its aria-label.

const DELAY = 160;
const LONG_PRESS = 450;
let tip = null;
let owner = null;
let timer = 0;
let pressTimer = 0;
let pressed = false;

function box() {
  if (!tip) {
    tip = document.createElement("div");
    tip.className = "lt-tip";
    tip.id = "lastro-tip";
    tip.setAttribute("role", "tooltip");
    tip.hidden = true;
    document.body.appendChild(tip);
  }
  return tip;
}

function place(el) {
  const t = box();
  const r = el.getBoundingClientRect();
  const w = t.offsetWidth, h = t.offsetHeight, gap = 8;
  let top = r.top - h - gap;
  let side = "above";
  if (top < 6) { top = r.bottom + gap; side = "below"; }
  let left = r.left + r.width / 2 - w / 2;
  left = Math.max(6, Math.min(left, window.innerWidth - w - 6));
  t.style.setProperty("top", Math.round(top) + "px");
  t.style.setProperty("left", Math.round(left) + "px");
  t.style.setProperty("--tip-x", Math.round(r.left + r.width / 2 - left) + "px");
  t.setAttribute("data-side", side);
}

export function showTip(el) {
  const text = el && el.getAttribute("data-tip");
  if (!text) return;
  const t = box();
  owner = el;
  t.textContent = text;
  t.hidden = false;
  t.classList.remove("tip-in");
  place(el);
  void t.offsetWidth;
  t.classList.add("tip-in");
  el.setAttribute("aria-describedby", t.id);
}

export function hideTip() {
  clearTimeout(timer);
  if (owner) owner.removeAttribute("aria-describedby");
  owner = null;
  if (tip) { tip.hidden = true; tip.classList.remove("tip-in"); }
}

function target(ev) {
  return ev.target instanceof Element ? ev.target.closest("[data-tip]") : null;
}

export function installTips() {
  document.addEventListener("pointerover", (ev) => {
    if (ev.pointerType === "touch") return;
    const el = target(ev);
    if (el === owner) return;
    clearTimeout(timer);
    if (!el) { hideTip(); return; }
    timer = setTimeout(() => showTip(el), owner ? 0 : DELAY);
  });
  document.addEventListener("pointerout", (ev) => {
    if (ev.pointerType === "touch") return;
    const el = target(ev);
    if (el && !el.contains(ev.relatedTarget)) { clearTimeout(timer); if (el === owner) hideTip(); }
  });
  document.addEventListener("focusin", (ev) => {
    const el = target(ev);
    if (el && el.matches(":focus-visible")) showTip(el);
  });
  document.addEventListener("focusout", (ev) => { if (target(ev) === owner) hideTip(); });
  document.addEventListener("pointerdown", (ev) => {
    pressed = false;
    if (ev.pointerType !== "touch") { hideTip(); return; }
    const el = target(ev);
    if (!el) { hideTip(); return; }
    pressTimer = setTimeout(() => { pressed = true; showTip(el); }, LONG_PRESS);
  });
  const cancelPress = () => clearTimeout(pressTimer);
  document.addEventListener("pointerup", cancelPress);
  document.addEventListener("pointercancel", cancelPress);
  // a long press shows the tip: it must not also press the button underneath
  document.addEventListener("click", (ev) => { if (pressed) { ev.preventDefault(); ev.stopPropagation(); pressed = false; } }, true);
  document.addEventListener("contextmenu", (ev) => { if (target(ev)) ev.preventDefault(); });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") hideTip(); });
  window.addEventListener("scroll", hideTip, true);
  window.addEventListener("resize", hideTip);
}
