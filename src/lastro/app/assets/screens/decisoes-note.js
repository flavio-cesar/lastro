// Decisions filtered by one note (#/decisoes?nota=<path>&no=<claims>, dom.js noteDecisionsHref).
//
// The cards are the ones the note's drawer counted: its open items (note-view.js openItems), so "Decide · 3"
// shows those 3 (QA-2026-12-09-110): a card whose side is the note's rule, or is written where that rule is.
// The chip names the file you opened. Each card says honestly how it is about that file (QA-2026-12-09-206):
//   "On this note"                 the side written in that very file, on one of its lines
//   "Same rule in another file"    no side in the file: the side that is the same rule, written elsewhere
// A side that only shares a line with a copy of the rule elsewhere (often the very decision against it)
// carries no label.
//
//   const want = noteFilter(path, claims)        the filter, before the note is read
//   readNote(want, note)                          fills it from the note the server sent (with its facts)
//   onNote(want, card) -> [side indexes]          the sides that bring a card into the filter
//   noteMarks(want, card) -> [[index, "note" | "rule"]]   the label each side carries
//   markNote(want, node, card)                    marks them on the card's element

import { CATEGORY_ICON, baseName, h, icon } from "../dom.js";
import { t } from "../i18n.js";
import { openItems } from "./note-view.js";

export function noteFilter(path, claims) {
  return { path, claims, ids: null, focus: true, name: baseName(path), icon: "file", about: new Set(), places: new Set(), lines: 0, line: null };
}

export function readNote(want, note) {
  want.ids = new Set(openItems(note, want.claims).map((i) => i.id));
  want.lines = String(note.text || "").split("\n").length;
  const lines = (note.facts && note.facts.lines) || [];
  const mine = want.claims.length ? lines.filter((f) => want.claims.includes(f.claim)) : lines;
  for (const f of mine) {
    want.about.add(f.claim);
    want.places.add(`${note.path}:${f.line}`);
    for (const at of f.places || []) want.places.add(at); // every place the claim is written (api.facts)
  }
  if (want.claims.length && mine.length && mine[0].text) {
    want.name = mine[0].text;
    want.line = mine[0].line || null;
    want.icon = CATEGORY_ICON[mine[0].category] || "note";
  }
  return want;
}

// the server's rule for a note's items (api.py _shows): the count of the drawer and of the chip agree
export function onNote(want, card) {
  if (!want) return [];
  return card.sides.map((s, k) => (want.about.has(s.claim) || (s.path && want.places.has(`${s.path}:${s.line}`)) ? k : -1)).filter((k) => k >= 0);
}

// written in the note itself: the same file, on one of its lines
function inFile(want, s) {
  return !!s.path && s.path === want.path && (!s.line || !want.lines || (s.line >= 1 && s.line <= want.lines));
}

export function noteMarks(want, card) {
  if (!want || !want.ids) return [];
  const here = card.sides.map((s, k) => (inFile(want, s) ? k : -1)).filter((k) => k >= 0);
  if (here.length) return here.map((k) => [k, "note"]);
  const same = card.sides.map((s, k) => (want.about.has(s.claim) ? k : -1)).filter((k) => k >= 0);
  return (same.length ? same : onNote(want, card)).map((k) => [k, "rule"]);
}

// the side in the note carries the chip's colour on its edge (decisions.css .on-note); the same rule elsewhere
// a quiet edge (.on-rule). Each with a short label that says what its edge means: words, never a button
export function markNote(want, node, card) {
  const lis = node.querySelectorAll(".dec-sides > .dec-side");
  for (const [k, kind] of noteMarks(want, card)) {
    const li = lis[k];
    if (!li || li.classList.contains("on-note") || li.classList.contains("on-rule")) continue;
    li.classList.add(kind === "note" ? "on-note" : "on-rule");
    li.querySelector(".side-body").prepend(h("span", { class: "side-on" },
      [icon(kind === "note" ? want.icon || "file" : "copy"), h("span", { text: t(kind === "note" ? "onNote" : "sameRule") })]));
  }
}
