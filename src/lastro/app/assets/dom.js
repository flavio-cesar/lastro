// Small DOM helpers. Text always goes in as text nodes: nothing here parses HTML.

// Icons come from the brand sprite (src/lastro/brand/icons.svg, served at /brand/); the few the brand
// does not draw live in assets/icons-extra.svg. The screens use short names; ALIAS maps them.
const SPRITE = "/brand/icons.svg";
const EXTRA_SPRITE = "/assets/icons-extra.svg";
const EXTRA = new Set(["later", "undo", "more", "lock", "sidebar", "info", "globe", "folder", "eye", "notebook"]);
const ALIAS = {
  inbox: "decisions", book: "reader", check: "ok", x: "close", clock: "later", alert: "blocking", diamond: "important",
  swap: "conflict", history: "superseded", copy: "duplicate", brain: "memory", flag: "decision", pin: "state", note: "file",
  open: "open-reader", "arrow-left": "back", sun: "theme-light", moon: "theme-dark", mark: "lastro", pencil: "edit",
  target: "show-map",
};
const SVG = "http://www.w3.org/2000/svg";

export function iconHref(name) {
  const real = ALIAS[name] || name;
  return `${EXTRA.has(real) ? EXTRA_SPRITE : SPRITE}#i-${real}`;
}

export function h(tag, attrs, kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "text") el.textContent = String(value);
    else if (key === "class") el.className = value;
    else if (key === "on") for (const [type, fn] of Object.entries(value)) el.addEventListener(type, fn);
    else if (key === "dataset") Object.assign(el.dataset, value);
    else if (key === "style") for (const [prop, v] of Object.entries(value)) el.style.setProperty(prop, v);
    else el.setAttribute(key, value === true ? "" : String(value));
  }
  append(el, kids);
  return el;
}

export function append(el, kids) {
  for (const kid of [].concat(kids ?? [])) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.appendChild(typeof kid === "string" || typeof kid === "number" ? document.createTextNode(String(kid)) : kid);
  }
  return el;
}

export function icon(name, cls) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("class", "ic" + (cls ? " " + cls : ""));
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  const use = document.createElementNS(SVG, "use");
  use.setAttribute("href", iconHref(name));
  svg.appendChild(use);
  return svg;
}

export function clear(el) {
  while (el.firstChild) el.removeChild(el.firstChild);
  return el;
}

export function button(label, iconName, attrs) {
  const kids = [iconName ? icon(iconName) : null, label ? h("span", { class: "lbl", text: label }) : null];
  return h("button", { type: "button", ...attrs }, kids);
}

export function iconButton(label, iconName, attrs) {
  return h("button", { type: "button", class: "ib", "data-tip": label, "aria-label": label, ...attrs }, [icon(iconName)]);
}

export function link(href, label, iconName, attrs) {
  return h("a", { href, ...attrs }, [iconName ? icon(iconName) : null, label ? h("span", { class: "lbl", text: label }) : null]);
}

// "studio/guide/working-with-agents.md" -> "working-with-agents.md"
// The folder a file really lives in, under its name (QA-2026-12-10 F-17): the whole path, so two
// copies of one note in different agent folders never read as the same file. Wraps, never cut.
export function originLine(origin, cls) {
  if (!origin) return null;
  const folder = origin.replace(/[\\/][^\\/]*$/, "");
  return h("span", { class: "origin " + (cls || ""), title: origin, text: folder || origin });
}

export function baseName(path) {
  const parts = String(path || "").split("/");
  return parts[parts.length - 1];
}

export function readerHref(path, line) {
  const q = new URLSearchParams({ f: path });
  if (line) q.set("l", String(line));
  return "#/leitor?" + q.toString();
}

export function mapHref(node, notebook) {
  const q = new URLSearchParams();
  if (notebook) q.set("nb", notebook);
  if (node) q.set("n", node);
  return "#/mapa?" + q.toString();
}

export function decisionHref(item) {
  return "#/decisoes" + (item ? "?i=" + encodeURIComponent(item) : "");
}

// The decisions about one note, as the drawer and the Reader count them (QA-2026-12-09-110):
//   #/decisoes?nota=<path>[&no=<claim>[,<claim>...]]
// Decisions opens filtered to the cards still open about that note (about those claims, when the note has
// them; see note-view.js openItems), with the focus on the first of them, and a chip to see all again.
export function noteDecisionsHref(path, claims) {
  const q = new URLSearchParams({ nota: path });
  const list = [].concat(claims || []).filter(Boolean);
  if (list.length) q.set("no", list.join(","));
  return "#/decisoes?" + q.toString();
}

// Numbers that change roll into place instead of jumping.
export function setCount(el, value) {
  const text = String(value);
  if (el.textContent === text) return;
  el.textContent = text;
  el.classList.remove("roll");
  void el.offsetWidth;
  el.classList.add("roll");
}

export const CATEGORY_ICON = { rule: "law", decision: "flag", state: "pin", memory: "brain", source: "file", agent: "agent", reference: "book" };
export const KIND_ICON = { conflict: "swap", superseded_cited: "history", stale_copy: "history", newer_memory: "brain", duplicate: "copy", undated: "clock" };
