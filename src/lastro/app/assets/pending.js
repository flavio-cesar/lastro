// Decisions given but still in their undo window (QA-2026-12-09-301). Decisions sends them only when the
// window ends, so the server still counts them as open; every screen that counts what waits on a note counts
// them as taken already. Decisions announces each one on `window`:
//
//   lastro:pending  { items: [card id, ...twin ids], undone: false }   given
//   lastro:pending  { items: [...], undone: true }                     undone, or refused by the server
//
//   isPending(item)   an open item of a note (note-view.js openItems: { id, card }) already decided here
//
// A recorded decision stays in the set: the server stops listing its items, and keeping them avoids counting
// one again for the moment between the answer and a note's facts read anew.

const taken = new Set();

window.addEventListener("lastro:pending", (ev) => {
  const d = ev.detail || {};
  for (const id of d.items || []) {
    if (d.undone) taken.delete(id);
    else taken.add(id);
  }
});

export function isPending(item) {
  return !!item && (taken.has(item.id) || (!!item.card && taken.has(item.card)));
}

// every card and twin id decided here and still taken (the Map leaves them out of its queue and counts)
export function pendingIds() { return [...taken]; }
