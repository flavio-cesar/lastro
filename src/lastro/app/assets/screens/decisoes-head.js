// The head of Decisions: how many wait and how many block, and the filters (all, by kind, and the note the
// list is about when a link asked for one). Counts change in place, rolling, as cards are decided.
//
//   drawHead(head, state, on) / updateCounts(head, state, on)
//   on: { visible() -> the cards shown, pick(key) -> a filter chosen, seeAll() -> the note filter let go }

import { baseName, clear, h, icon, setCount } from "../dom.js";
import { t } from "../i18n.js";

// No "blocking" filter: the blocking cards are the first group, under a title that counts them, and the
// head says how many there are; a third place for the same number is noise (QA-2026-12-09-011).
export const FILTERS = [
  ["conflict", "swap", (c) => c.kind === "conflict" || c.kind === "undated"],
  ["replaced", "history", (c) => c.kind === "superseded_cited" || c.kind === "stale_copy"],
  ["duplicate", "copy", (c) => c.kind === "duplicate"],
  ["memory", "brain", (c) => c.kind === "newer_memory"],
];

export function drawHead(head, state, on) {
  clear(head);
  const waiting = state.items.length;
  const blocking = state.items.filter((c) => c.priority === "blocking").length;
  const num = h("span", { class: "num" });
  num.textContent = String(waiting);
  head.appendChild(h("h1", { class: "dec-sum" }, waiting
    ? [num, h("span", { class: "sum-words", text: " " + t("waiting", waiting).replace(/^\d+\s*/, "") }),
      h("span", { class: "blk", hidden: !blocking }, [h("span", { class: "dot-sep", "aria-hidden": "true", text: "·" }), icon("alert"),
        h("span", { class: "blk-n", text: String(blocking) }), h("span", { class: "blk-w", text: " " + t("blocking", blocking).replace(/^\d+\s*/, "") })])]
    : [icon("check"), t("nothing")]));
  if (!waiting) return;
  head.appendChild(h("p", { class: "dec-items", hidden: !twinned(state), text: itemsLine(state) }));
  const bar = h("div", { class: "dec-chips", role: "toolbar", "aria-label": t("filter") });
  const chip = (key, iconName, label, count) => h("button", {
    type: "button", class: "dec-chip chip-" + key, "aria-pressed": state.filter === key && !state.note ? "true" : "false",
    "data-tip": iconName ? label : null, "aria-label": `${label} ${count}`, "data-label": label,
    on: { click: () => on.pick(key) },
  }, [iconName ? icon(iconName) : h("span", { class: "lbl", text: label }), h("span", { class: "n", text: String(count) })]);
  if (state.note) {
    // the note the cards are about, named by the file you opened (never the place of one card: some cards show
    // the same rule written in another file, and say so: decisoes-note.js), its sentence and whole path in the
    // tooltip. Pressed while it filters, a press shows all again (QA-2026-12-09-206)
    const shown = state.note.ids ? on.visible() : [];
    const label = baseName(state.note.path);
    const sentence = noteName(state.note);
    const where = state.note.path + (state.note.line ? ":" + state.note.line : "");
    const tip = [sentence !== label ? sentence : null, where, t("seeAll")].filter(Boolean).join(" · ");
    const n = state.note.ids ? shown.length : "";
    bar.appendChild(h("button", { type: "button", class: "dec-chip chip-note", "aria-pressed": "true", "data-tip": tip,
      "aria-label": `${t("onlyNote")}: ${label} ${n}. ${t("seeAll")}`, on: { click: () => on.seeAll() } },
    [icon(state.note.icon || "file"), h("span", { class: "lbl", text: label }), h("span", { class: "n", text: String(n) }), icon("x", "chip-x")]));
  }
  bar.appendChild(chip("all", null, t("all"), waiting));
  for (const [key, iconName, test] of FILTERS) {
    const n = state.items.filter(test).length;
    if (n) bar.appendChild(chip(key, iconName, t("filters." + key), n));
  }
  head.appendChild(bar);
}

// the counts change in place, rolling: the head is not rebuilt for one decision
export function updateCounts(head, state, on) {
  const waiting = state.items.length;
  const blocking = state.items.filter((c) => c.priority === "blocking").length;
  const num = head.querySelector(".num");
  if (!num || !waiting) { drawHead(head, state, on); return; }
  setCount(num, waiting);
  head.querySelector(".sum-words").textContent = " " + t("waiting", waiting).replace(/^\d+\s*/, "");
  const blk = head.querySelector(".blk");
  blk.hidden = !blocking;
  setCount(head.querySelector(".blk-n"), blocking);
  // the word follows its number, by key or by click (QA-2026-12-09-103: "1 bloqueantes")
  head.querySelector(".blk-w").textContent = " " + t("blocking", blocking).replace(/^\d+\s*/, "");
  const items = head.querySelector(".dec-items");
  if (items) { items.hidden = !twinned(state); items.textContent = itemsLine(state); }
  head.querySelectorAll(".dec-chip:not(.chip-note)").forEach((chipEl) => {
    const key = [...chipEl.classList].find((c) => c.startsWith("chip-")).slice(5);
    const f = FILTERS.find((x) => x[0] === key);
    const n = f ? state.items.filter(f[2]).length : waiting;
    setCount(chipEl.querySelector(".n"), n);
    chipEl.setAttribute("aria-label", `${chipEl.dataset.label} ${n}`); // the name says the number shown (QA-2026-12-09-017)
  });
  const noteChip = head.querySelector(".chip-note");
  if (noteChip && state.note && state.note.ids) {
    const n = on.visible().length;
    setCount(noteChip.querySelector(".n"), n);
    noteChip.setAttribute("aria-label", `${t("onlyNote")}: ${noteChip.querySelector(".lbl").textContent} ${n}. ${t("seeAll")}`);
  }
}

// The CLI and the map count queue items; a card holds an item and its twins (cards.py), so the head says
// both numbers when they differ: "14 cards · 24 items (3 blocking): twin items share one card"
export function itemCounts(state) {
  let items = 0, blocking = 0;
  for (const c of state.items) {
    const n = 1 + ((c.twins && c.twins.length) || 0);
    items += n;
    if (c.priority === "blocking") blocking += n;
  }
  return { cards: state.items.length, items, blocking };
}
function twinned(state) { const n = itemCounts(state); return n.items !== n.cards; }
export function itemsLine(state) { const n = itemCounts(state); return t("cardsItems", n.cards, n.items, n.blocking); }

function noteName(note) { return note.name || baseName(note.path); }
