// The shell: token, theme, language, the three tabs, the trail and the toast. Screens live in screens/.

import { api, ApiFail, takeToken } from "./api.js";
import { append, clear, h, icon, setCount } from "./dom.js";
import { setLang, t } from "./i18n.js";
import { createRouter } from "./router.js";

const $ = (id) => document.getElementById(id);
const root = document.documentElement;

function applyTheme(theme) {
  root.setAttribute("data-theme", theme);
  const use = $("theme").querySelector("use");
  use.setAttribute("href", `/assets/brand/icons.svg#i-${theme === "dark" ? "sun" : "moon"}`);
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
    applyTheme(next);
  });
}

// --- the toast: one message at a time, with an optional action and a countdown -----------
let toastTimer = 0;
function toast(text, opts) {
  const box = $("toast");
  const o = opts || {};
  clearTimeout(toastTimer);
  clear(box);
  box.hidden = false;
  box.className = "toast" + (o.tone ? " toast-" + o.tone : "");
  append(box, [icon(o.icon || "check"), h("span", { class: "toast-text", text })]);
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

// --- the trail: where you are, each step a link back -------------------------------------
function trail(steps) {
  const nav = clear($("trail"));
  steps.forEach((step, k) => {
    if (k) nav.appendChild(icon("chevron-right", "sep"));
    const last = k === steps.length - 1;
    const kids = [step.icon ? icon(step.icon) : null, h("span", { text: step.label })];
    nav.appendChild(step.href && !last ? h("a", { href: step.href, class: "crumb" }, kids) : h("span", { class: "crumb now", "aria-current": last ? "page" : null }, kids));
  });
}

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
  $("theme").setAttribute("aria-label", t("theme"));
  $("theme").setAttribute("title", t("theme"));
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

  const loaders = {
    decisoes: () => import("./screens/decisoes.js"),
    leitor: () => import("./screens/leitor.js"),
    mapa: () => import("./screens/mapa.js"),
  };
  const router = createRouter($("view"), loaders, ctx, (name) => {
    document.querySelectorAll(".tab").forEach((tab) => {
      const on = tab.getAttribute("data-route") === name;
      tab.classList.toggle("on", on);
      if (on) tab.setAttribute("aria-current", "page"); else tab.removeAttribute("aria-current");
    });
    $("shell").setAttribute("data-route", name);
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
