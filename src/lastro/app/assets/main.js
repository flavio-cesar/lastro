// The shell: token, theme, language, the three tabs, the trail and the toast. Screens live in screens/.

import { api, ApiFail, takeToken } from "./api.js";
import { append, clear, h, icon, iconHref, setCount } from "./dom.js";
import { setLang, t } from "./i18n.js";
import { createRouter } from "./router.js";
import { installTips } from "./tooltip.js";

const $ = (id) => document.getElementById(id);
const root = document.documentElement;

function applyTheme(theme) {
  root.setAttribute("data-theme", theme);
  const use = $("theme").querySelector("use");
  use.setAttribute("href", iconHref(theme === "dark" ? "sun" : "moon"));
  $("theme").setAttribute("aria-pressed", theme === "dark" ? "true" : "false"); // named "Dark theme": pressed = dark
  window.dispatchEvent(new CustomEvent("lastro-theme", { detail: theme }));
}

function startTheme() {
  const url = new URL(location.href);
  let theme = url.searchParams.get("theme");
  if (theme) { url.searchParams.delete("theme"); history.replaceState(null, "", url.pathname + url.search + url.hash); }
  if (theme !== "dark" && theme !== "light") {
    try { theme = localStorage.getItem("lastro-theme"); } catch (e) { theme = null; }
  }
  if (theme !== "dark" && theme !== "light") theme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  applyTheme(theme);
  $("theme").addEventListener("click", () => {
    const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    try { localStorage.setItem("lastro-theme", next); } catch (e) { /* ignore */ }
    swapTheme(next);
  });
}

// The whole screen changes theme in one frame (QA-2026-12-10 F-15). A colour transition on every element
// (QA-2026-12-09-309) let each one cross over on its own clock: an inherited colour restarts the transition of
// every child on every frame, so the deepest parts settled last (the Reader took 960 ms) while the Map's canvas
// had already changed. Now no element runs a colour transition through the change (app.css .theme-swap, on
// for one style pass only), and the one cross-fade, where the browser has it, is of the whole screen at once
// (a view transition: two pictures, nothing per element).
// The class stays on through the first frame painted with the new theme: a part whose style is worked out only
// then (the Map's filter chips) changes with no transition too.
let swapTicket = 0;
function swapTheme(next) {
  const change = () => {
    const mine = ++swapTicket;
    root.classList.add("theme-swap");
    applyTheme(next);
    void document.body.offsetHeight; // the new colours computed now, with every transition off
    requestAnimationFrame(() => requestAnimationFrame(() => { if (mine === swapTicket) root.classList.remove("theme-swap"); }));
  };
  if (!document.startViewTransition) { change(); return; }
  root.classList.add("theme-fade");
  const run = document.startViewTransition(change);
  run.finished.finally(() => root.classList.remove("theme-fade"));
}

// --- the toast: one message at a time, with an optional action and a countdown -----------
// text: a string, or a list of strings and elements (a file's place, kept in one piece: decisoes.js)
let toastTimer = 0;
function toast(text, opts) {
  const box = $("toast");
  const o = opts || {};
  clearTimeout(toastTimer);
  clear(box);
  box.hidden = false;
  box.className = "toast" + (o.tone ? " toast-" + o.tone : "");
  append(box, [icon(o.icon || "check"), h("span", { class: "toast-text" }, [].concat(text))]);
  if (o.action) box.appendChild(h("button", { type: "button", class: "toast-act", on: { click: () => { hideToast(); o.action.run(); } } },
    [icon(o.action.icon || "undo"), h("span", { text: o.action.label })]));
  const ms = o.ms || 3200;
  const bar = h("span", { class: "toast-bar" });
  bar.style.setProperty("--toast-ms", ms + "ms");
  box.appendChild(bar);
  box.classList.remove("toast-in");
  void box.offsetWidth;
  box.classList.add("toast-in");
  toastTimer = setTimeout(hideToast, ms);
}
function hideToast() {
  const box = $("toast");
  box.classList.remove("toast-in");
  box.classList.add("toast-out");
  setTimeout(() => { box.hidden = true; box.classList.remove("toast-out"); }, 200);
}

// --- the trail: where you are inside a screen, each step a way back to that level -----------
// Each screen keeps its own trail; the bar shows the one of the screen in front, and only when it
// goes deeper than the tab itself (three levels or more: a tab, a context, the thing open).
// It lives inside the top bar, in the room beside the tabs: coming and going, it pushes nothing down.
const trails = {};
let front = null;
function trail(route, steps) {
  trails[route] = steps;
  if (route === front) drawTrail();
}
function drawTrail() {
  const steps = trails[front] || [];
  const nav = clear($("trail"));
  const deep = steps.length >= 3;
  nav.hidden = !deep;
  $("shell").toggleAttribute("data-trail", deep);
  if (!deep) return;
  const list = h("ol", { class: "crumbs" });
  steps.forEach((step, k) => {
    const last = k === steps.length - 1;
    const kids = [k ? icon("chevron-right", "sep") : null, step.icon ? icon(step.icon) : null, h("span", { text: step.label })];
    let node;
    if (last) node = h("span", { class: "crumb now", "aria-current": "page" }, kids);
    else if (step.on) node = h("button", { type: "button", class: "crumb", on: { click: step.on } }, kids);
    else node = h("a", { href: step.href || "#/" + front, class: "crumb" }, kids);
    list.appendChild(h("li", null, [node]));
  });
  nav.appendChild(list);
  fitTrail();
}

// Wherever the room beside the tabs is short, at any width (QA-2026-12-09-204: at 1100 the Map's four steps
// were squeezed to 9 px, "studio" to its icon): every step shows its words whole, or cut with an ellipsis and
// never narrower than FLOOR (its whole words when they are shorter); when even that does not fit, the first
// steps give way, one by one, and the last two (the way back and where you are) always stay.
const FLOOR = 36;
function fitTrail() {
  const nav = $("trail"), list = nav.querySelector(".crumbs");
  if (!list || nav.hidden) return;
  const items = [...list.children];
  items.forEach((li) => li.classList.remove("fold"));
  for (const span of list.querySelectorAll(".crumb > span")) span.style.minWidth = Math.min(FLOOR, Math.ceil(span.scrollWidth)) + "px";
  const shown = () => items.filter((li) => !li.classList.contains("fold") && getComputedStyle(li).display !== "none");
  floors(items);
  for (let left = shown(); list.scrollWidth > list.clientWidth + 1 && left.length > 2; left = shown()) { left[0].classList.add("fold"); floors(items); }
}

// A step never narrower than its separator, its icon and its words at their floor: the step itself holds the
// floor, so its words cannot spill out of it and over the next step's separator (QA-2026-12-09-204: at 1100
// "studio" ran over the arrow after it). Again after a fold, which hides the separator of the new first step.
function floors(items) {
  for (const li of items) {
    const crumb = li.querySelector(".crumb"), span = crumb && crumb.querySelector(":scope > span");
    if (!span) continue;
    const cs = getComputedStyle(crumb);
    const kids = [...crumb.children].filter((k) => getComputedStyle(k).display !== "none");
    let w = parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight) + (parseFloat(cs.columnGap) || 0) * Math.max(0, kids.length - 1);
    for (const k of kids) w += k === span ? parseFloat(span.style.minWidth) || 0 : k.getBoundingClientRect().width;
    li.style.minWidth = Math.ceil(w) + "px";
  }
}
window.addEventListener("resize", () => fitTrail());
if (document.fonts) document.fonts.ready.then(() => fitTrail());

function fatal(err) {
  const view = clear($("view"));
  const offline = err instanceof ApiFail && (err.status === 0 || err.status === 403);
  view.appendChild(h("div", { class: "fatal" }, [
    icon("alert", "big"), h("h1", { text: t("errorTitle") }),
    h("p", { text: offline ? t("offline") : String(err && err.message || err) }),
  ]));
}

async function boot() {
  takeToken();
  startTheme();
  let state;
  try {
    state = await api.state();
  } catch (err) {
    setLang(navigator.language && navigator.language.startsWith("pt") ? "pt" : "en");
    fatal(err);
    return;
  }
  setLang(state.lang);
  document.querySelectorAll("[data-t]").forEach((el) => { el.textContent = t(el.getAttribute("data-t")); });
  $("theme").setAttribute("aria-label", t("darkTheme"));
  $("theme").setAttribute("data-tip", t("theme"));
  $("trail").setAttribute("aria-label", t("trail"));
  installTips();
  $("ro").hidden = !state.read_only;
  if (state.demo) { $("brand-tag").hidden = false; $("brand-tag").textContent = t("demo"); }

  const ctx = {
    state,
    toast,
    trail,
    counts(counts) {
      ctx.state.counts = counts;
      const badge = $("badge");
      badge.hidden = !counts.waiting;
      setCount(badge, counts.waiting);
      badge.classList.toggle("hot", counts.blocking > 0);
    },
    async refreshCounts() {
      try { ctx.counts((await api.state()).counts); } catch (e) { /* the next call will say it */ }
    },
  };
  ctx.counts(state.counts);
  window.lastroCtx = ctx; // for tests and tools (tools/app_f3_check.mjs opens the new-rule editor with it)

  const loaders = {
    decisoes: () => import("./screens/decisoes.js"),
    leitor: () => import("./screens/leitor.js"),
    mapa: () => import("./screens/mapa.js"),
  };
  const router = createRouter($("view"), loaders, ctx, (name) => {
    document.querySelectorAll(".tab").forEach((tab) => {
      const route = tab.getAttribute("data-route");
      const on = route === name;
      tab.classList.toggle("on", on);
      if (on) tab.setAttribute("aria-current", "page"); else tab.removeAttribute("aria-current");
      // the Reader's and the Map's tabs go back to where that screen was left (file and line, node)
      if (on && route !== "decisoes") tab.setAttribute("href", location.hash || "#/" + route);
    });
    $("shell").setAttribute("data-route", name);
    front = name;
    drawTrail();
    // tools/shoot_app.py reads this: the page itself must never scroll, only its panels
    setTimeout(() => {
      const page = document.scrollingElement || root;
      root.setAttribute("data-page-scroll", page.scrollHeight > page.clientHeight + 1 || page.scrollWidth > page.clientWidth + 1 ? "1" : "0");
    }, 1500);
  });
  if (!location.hash) history.replaceState(null, "", "#/decisoes");
  await router.start();
  $("shell").removeAttribute("data-booting");
}

boot();
