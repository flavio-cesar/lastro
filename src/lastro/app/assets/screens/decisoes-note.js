// Decisions filtered by one note (#/decisoes?nota=<path>&no=<claims>, dom.js noteDecisionsHref).
//
// The cards are the ones the note's drawer counted: its open items (note-view.js openItems), so "Decide · 3"
// shows those 3 (QA-2026-12-09-110). The chip names the note you came from (on the Map, its sentence; from a
// file, the file), and each card marks the side that is on it: the same claim, or a side written where the
// claim is. A rule written in several files is shown on a card at one of them, so the file alone named a place
// the cards did not cite (QA-2026-12-09-206).
//
//   const want = noteFilter(path, claims)        the filter, before the note is read (name: the file)
//   readNote(want, note)                          fills it from the note the server sent (with its facts)
//   onNote(want, card) -> [side indexes]          the sides of a card on the note
//   markNote(want, node, card)                    marks them on the card's element

import { CATEGORY_ICON, baseName, h } from "../dom.js";
import { t } from "../i18n.js";
import { openItems } from "./note-view.js";

export function noteFilter(path, claims) {
  return { path, claims, ids: null, focus: true, name: baseName(path), icon: "file", about: new Set(), places: new Set() };
}

export function readNote(want, note) {
  want.ids = new Set(openItems(note, want.claims).map((i) => i.id));
  const lines = (note.facts && note.facts.lines) || [];
  const mine = want.claims.length ? lines.filter((f) => want.claims.includes(f.claim)) : lines;
  for (const f of mine) {
    want.about.add(f.claim);
    want.places.add(`${note.path}:${f.line}`);
    for (const at of f.places || []) want.places.add(at); // every place the claim is written (api.facts)
  }
  if (want.claims.length && mine.length && mine[0].text) {
    want.name = mine[0].text;
    want.icon = CATEGORY_ICON[mine[0].category] || "note";
  }
  return want;
}

export function onNote(want, card) {
  if (!want) return [];
  return card.sides.map((s, k) => (want.about.has(s.claim) || (s.path && want.places.has(`${s.path}:${s.line}`)) ? k : -1)).filter((k) => k >= 0);
}

// the side on the note carries the chip's colour on its edge (decisions.css .on-note), and says it to a screen reader
export function markNote(want, node, card) {
  const lis = node.querySelectorAll(".dec-sides > .dec-side");
  for (const k of onNote(want, card)) {
    const li = lis[k];
    if (!li || li.classList.contains("on-note")) continue;
    li.classList.add("on-note");
    li.querySelector(".side-body").prepend(h("span", { class: "sr-only", text: t("onNote") + ": " }));
  }
}
