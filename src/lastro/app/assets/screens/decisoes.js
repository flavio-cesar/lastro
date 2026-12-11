// Decisions: what your agents left for you, most urgent first (cards: decisoes-card.js).
//
// A file under a sentence opens the note in a drawer beside the list: you read the rule you are
// deciding without leaving the decision. An answer confirms the choice, the card slides out and the
// ones below rise on a spring (FLIP); it is sent after a few seconds, so it can be undone, and undoing
// brings the card back the way it left. The toast and its "Undo" follow you to any tab, so the answer is
// sent only when that window ends, wherever you are (or at once when the page goes away), never because
// Decisions went out of sight (QA-2026-12-09-401). "Later" keeps the card, last in its group, marked. The card in
// focus takes keys (A, B, E, D). The screen is kept when you go to another tab, so coming back finds the
// same scroll, filter, open note and card.

import { api } from "../api.js";
import { baseName, clear, h, icon, setCount } from "../dom.js";
import { t } from "../i18n.js";
import { flip, play, spring } from "../motion.js";
import { buildCard, empty, problem, skeleton } from "./decisoes-card.js";
import { FILTERS, drawHead as paintHead, updateCounts as rollCounts } from "./decisoes-head.js";
import { markNote, noteFilter, onNote, readNote } from "./decisoes-note.js";
import { createNoteDrawer } from "./note-drawer.js";

// `lastro scan --app`: the scan reads with no model and judges nothing, so an empty list says that, not "all decided".
export const SCAN_EMPTY = ["lastro scan does not judge: no decisions here.",
  "The full flow (readers, pairs and a judge) builds this queue. The Map and the Reader show what the scan found."];

function scanEmpty() {
  return h("div", { class: "state-box" }, [icon("map", "big"), h("h2", { text: SCAN_EMPTY[0] }), h("p", { text: SCAN_EMPTY[1] }),
    h("div", { class: "state-links" }, [
      h("a", { class: "opt", href: "#/mapa" }, [icon("map"), h("span", { text: t("map") })]),
      h("a", { class: "opt", href: "#/leitor" }, [icon("book"), h("span", { text: t("reader") })]),
    ])]);
}

const UNDO_MS = 6000;
const GROUPS = ["blocking", "important", "can_wait"];

export function mount(el, params, ctx) {
  const state = { items: [], filter: "all", pending: null, open: { can_wait: false }, target: params.i || null, reading: null, note: null, loaded: false };
  const head = h("header", { class: "dec-head" });
  const list = h("div", { class: "dec-list scroll", tabindex: "-1" });
  const drawer = createNoteDrawer(ctx, { onState: onDrawer });
  const section = h("section", { class: "dec" }, [h("div", { class: "dec-main" }, [head, list]), drawer.el]);
  el.append(section);
  const readOnly = ctx.state.read_only;
  const handlers = { readOnly, grouped: true, decide, openNote, later: (c) => later(c) };
  el.lastroDecisions = { state, drawer }; // for tests and tools

  async function load() {
    list.replaceChildren(skeleton());
    try {
      const data = await api.queue();
      state.items = data.items;
      state.loaded = true;
      ctx.counts(data.counts);
      draw(true);
    } catch (err) {
      list.replaceChildren(problem(err, load));
    }
  }

  function visible() {
    const f = FILTERS.find((x) => x[0] === state.filter);
    const ids = state.note && state.note.ids;
    // only cards with a side on the note: the server counts the same way (api.facts)
    return state.items.filter((c) => (!f || f[2](c)) && (!ids || (ids.has(c.id) && onNote(state.note, c).length)));
  }

  // --- only the cards about one note (decisoes-note.js): the first one in focus, a chip to see all again ----
  async function filterByNote(p) {
    const want = noteFilter(p.nota, (p.no || "").split(",").filter(Boolean));
    state.note = want;
    state.filter = "all";
    state.target = null;
    if (state.loaded) draw(true);
    try {
      const note = await api.file(p.nota);
      if (state.note !== want) return;
      readNote(want, note);
    } catch (err) {
      if (state.note === want) state.note = null;
    }
    if (state.loaded) draw(true);
  }

  function seeAll() {
    state.note = null;
    state.filter = "all";
    if (/[?&]nota=/.test(location.hash)) location.hash = "#/decisoes"; // the address says what is shown
  }

  // the head (decisoes-head.js): the count, the filters and the note chip
  const headOn = { visible, pick: (key) => { if (state.note) seeAll(); state.filter = key; draw(true); trail(); },
    seeAll: () => { seeAll(); draw(true); trail(); } };
  function drawHead() {
    paintHead(head, state, headOn);
    if (ctx.state.source === "scan" && !state.items.length) clear(head); // no "Nothing waits for you": the scan never decided
  }
  function updateCounts() { rollCounts(head, state, headOn); }

  // Cards arrive with a short stagger only when the list is new (first load, a filter).
  function draw(animate) {
    drawHead();
    clear(list);
    list.classList.toggle("enter", !!animate);
    const shown = visible();
    if (!state.items.length) { list.appendChild(ctx.state.source === "scan" ? scanEmpty() : empty()); return; }
    if (state.note && !state.note.ids) { list.appendChild(skeleton()); return; }
    if (state.note && !shown.length) { // every card about the note is decided
      list.appendChild(h("div", { class: "state-box" }, [icon("check", "big"), h("h2", { text: t("noteDone") }),
        h("button", { type: "button", class: "opt", on: { click: () => { seeAll(); draw(true); trail(); } } }, [icon("inbox"), h("span", { text: t("seeAll") })])]));
      return;
    }
    const urgent = shown.some((c) => c.priority !== "can_wait");
    for (const group of GROUPS) {
      const cards = shown.filter((c) => c.priority === group);
      if (!cards.length) continue;
      const folded = group === "can_wait" && urgent && !state.open.can_wait && state.filter === "all" && !state.note
        && !cards.some((c) => c.id === state.target || c.id === state.reading);
      const title = h("h2", { class: "grp-title grp-" + group }, [icon(group === "blocking" ? "alert" : group === "important" ? "diamond" : "clock"),
        h("span", { text: t("groups." + group) }), h("span", { class: "n", text: String(cards.length) })]);
      const box = h("section", { class: "grp", "data-group": group }, [title]);
      if (folded) {
        box.appendChild(h("button", { type: "button", class: "fold", on: { click: () => { state.open.can_wait = true; draw(); } } },
          [icon("chevron-down"), h("span", { text: t("showGroup", cards.length) })]));
      } else cards.forEach((c, k) => { const node = buildCard(c, k, handlers); if (state.note) markNote(state.note, node, c); box.appendChild(node); });
      list.appendChild(box);
    }
    markReading();
    if (state.target) focusTarget();
    else if (state.note && state.note.focus) {
      state.note.focus = false;
      const first = list.querySelector(".card");
      list.scrollTop = 0;
      if (first) { first.focus({ preventScroll: true }); first.classList.remove("flash"); void first.offsetWidth; first.classList.add("flash"); }
    }
  }

  function cardNode(id) { return list.querySelector(`[data-item="${CSS.escape(id)}"]`); }

  function focusTarget() {
    const node = cardNode(state.target);
    state.target = null;
    if (!node) return;
    node.scrollIntoView({ block: "center" });
    node.classList.remove("flash"); void node.offsetWidth; node.classList.add("flash");
  }

  // --- the note beside the card -----------------------------------------------------------
  // The card stays where it was clicked (the drawer keeps its top, QA-2026-12-09-005); the list scrolls only
  // when the card would be gone from view, by the least that brings its top back, gently.
  function openNote(c, s, from) {
    state.reading = c.id;
    state.readingGroup = c.priority;
    drawer.open({ path: s.path, line: s.line, node: s.claim, notebook: c.notebook }, from);
    markReading();
    const node = cardNode(c.id);
    if (!node) return;
    // once the list has narrowed (a transition: QA-2026-12-09-205) and the card's height is final
    drawer.settled().then(() => {
      if (!node.isConnected || state.reading !== c.id) return;
      const r = node.getBoundingClientRect(), l = list.getBoundingClientRect();
      const keep = 96; // this much of the card in view is enough to see which one it is
      const dy = r.top > l.bottom - keep ? r.top - (l.bottom - keep) : r.bottom < l.top + keep ? r.bottom - (l.top + keep) : 0;
      if (dy) list.scrollBy({ top: dy, behavior: "smooth" });
    });
  }

  function markReading() {
    list.querySelectorAll(".card.reading").forEach((n) => n.classList.remove("reading"));
    const node = state.reading && drawer.isOpen() ? cardNode(state.reading) : null;
    if (node) node.classList.add("reading");
  }

  function onDrawer(s) {
    section.toggleAttribute("data-drawer", !!s);
    if (!s) state.reading = null;
    markReading();
    trail();
  }

  function trail() {
    const s = drawer.state();
    const steps = [{ label: t("decisions"), icon: "inbox", on: () => { drawer.close(); if (state.filter !== "all" || state.note) { seeAll(); draw(true); } } }];
    if (s) {
      const group = state.readingGroup || "important";
      steps.push({ label: t("groups." + group), icon: group === "blocking" ? "alert" : group === "important" ? "diamond" : "clock",
        on: () => { drawer.close(); const g = list.querySelector(`.grp[data-group="${group}"]`); if (g) g.scrollIntoView({ block: "start", behavior: "smooth" }); } });
      // where the note lives: its file and line are named once, in the drawer's head (QA-2026-12-09-107)
      const folder = s.path.split("/").slice(0, -1);
      steps.push({ label: folder.join("/"), icon: folder.length > 1 ? "folder" : folder[0] === "global" ? "globe" : "book" });
    }
    ctx.trail("decisoes", steps);
  }

  // --- deciding: confirm, slide out, the list closes the gap on a spring --------------------
  async function decide(c, option, button, text) {
    flush();
    const node = cardNode(c.id);
    const at = state.items.indexOf(c);
    state.items.splice(at, 1);
    const place = node ? { box: node.parentElement, next: node.nextElementSibling, boxNext: node.parentElement.nextElementSibling } : null;
    const heir = node && node.contains(document.activeElement) ? neighbour(node) : null;
    state.pending = { c, at, node, place, body: { item: c.id, effect: option.effect, text: text || null }, timer: setTimeout(() => send(), UNDO_MS) };
    announce(c, false);
    if (state.reading === c.id) { state.reading = null; markReading(); }
    menuFromList();
    updateCounts();
    // a written answer is kept in the decisions log; the file changes when the owner applies, at the place
    // the card names (QA-2026-12-09-003)
    ctx.toast(option.effect === "edit" ? keptWhere(c) : t("decided", option.label),
      { ms: UNDO_MS, icon: "check", action: { label: t("undo"), icon: "undo", run: undo } });
    if (!node) { draw(); return; }
    delete node.dataset.back;
    node.classList.add("leaving");
    if (button) button.classList.add("chosen");
    // the choice is confirmed (the answer fills, the check lands), then the card goes
    const exits = state.pending.exits = [];
    const confirm = play(node, [{ transform: "scale(1)" }, { transform: "scale(0.985)" }, { transform: "scale(1)" }], { duration: 200, easing: "ease-out" });
    exits.push(confirm);
    await confirm.finished.catch(() => null);
    if (node.dataset.back) return; // undone while it was confirming
    const out = play(node, [{ opacity: 1, transform: "translateX(0)" }, { opacity: 0, transform: "translateX(64px)" }],
      { duration: 240, easing: "cubic-bezier(0.4, 0, 1, 1)" });
    exits.push(out);
    await out.finished.catch(() => null);
    if (node.dataset.back) return; // undone while it was leaving
    const movers = [...list.querySelectorAll(".card, .grp-title, .fold")].filter((n) => n !== node);
    await flip(movers, () => {
      const box = node.parentElement;
      node.remove();
      if (box) {
        const left = box.querySelectorAll(".card").length;
        const n = box.querySelector(".grp-title .n");
        if (n) setCount(n, left);
        if (!left && !box.querySelector(".fold")) box.remove();
      }
      if (!state.items.length || (state.note && !visible().length)) draw();
    }, "standard");
    passFocus(heir);
  }

  // where `lastro apply` puts a written answer: the file and line the server read from apply's rules
  // (cards.edit_place); both sides when the card cannot tell which one changes. Each place is its own
  // element, kept whole by the toast (QA-2026-12-09-201)
  function keptWhere(c) {
    const at = (p) => h("span", { class: "toast-place", text: `${baseName(p.path)}${p.line ? ":" + p.line : ""}` });
    const places = (c.edit_at || []).filter((p) => p.path);
    if (places.length === 1) return words(places[0].below ? "textKeptBelow" : "textKeptAt", at(places[0]));
    if (places.length > 1) return words("textKeptEither", at(places[0]), at(places[1]));
    return t("textKept");
  }

  // a sentence of i18n.js with elements where its arguments go
  function words(key, ...parts) {
    return t(key, ...parts.map((_, k) => `\u0000${k}\u0000`)).split(/\u0000(\d+)\u0000/).map((bit, k) => (k % 2 ? parts[+bit] : bit)).filter((bit) => bit !== "");
  }

  // "Later": the card stays in view, moves to the end of its group with the "Later" mark, and still
  // counts as waiting, in the head and in the menu alike (QA-2026-12-09-013). It is sent after the
  // undo window, like any answer.
  async function later(c) {
    flush();
    const at = state.items.indexOf(c);
    const prev = c.status;
    state.items.splice(at, 1);
    let end = -1;
    state.items.forEach((x, k) => { if (x.priority === c.priority) end = k; });
    state.items.splice(end + 1, 0, c);
    c.status = "deferred";
    const node = cardNode(c.id);
    const place = node ? { box: node.parentElement, next: node.nextElementSibling } : null;
    const heir = node && node.contains(document.activeElement) ? neighbour(node) : null;
    state.pending = { c, at, prev, node, place, later: true, body: { item: c.id, effect: "defer", text: null }, timer: setTimeout(() => send(), UNDO_MS) };
    ctx.toast(t("deferred"), { ms: UNDO_MS, icon: "clock", action: { label: t("undo"), icon: "undo", run: undo } });
    if (!node) { draw(); return; }
    markLater(node, true);
    const movers = [...list.querySelectorAll(".card, .grp-title, .fold")];
    await flip(movers, () => node.parentElement.appendChild(node), "standard");
    if (heir !== node) passFocus(heir);
  }

  function markLater(node, on) {
    const mark = node.querySelector(".lb-later");
    if (on && !mark) node.querySelector(".card-label").appendChild(h("span", { class: "lb-later" }, [icon("clock"), t("later")]));
    if (!on && mark) mark.remove();
  }

  // the card that takes the place of one leaving, so the keyboard keeps its place in the list
  function neighbour(node) {
    const all = [...list.querySelectorAll(".card")];
    const k = all.indexOf(node);
    return all[k + 1] || all[k - 1] || null;
  }

  function passFocus(heir) {
    if (!heir || !heir.isConnected) return;
    const at = document.activeElement;
    if (!at || at === document.body || !at.isConnected || (list.contains(at) && at.closest(".card") !== heir)) heir.focus({ preventScroll: true });
  }

  // the item back where it was in the list, as it was
  function restore(p) {
    const k = state.items.indexOf(p.c);
    if (k >= 0) state.items.splice(k, 1);
    if (p.later) p.c.status = p.prev;
    state.items.splice(Math.min(p.at, state.items.length), 0, p.c);
  }

  // undo: the gap opens on a spring, and the card slides back in the way it left; the focus goes back to it
  async function undo() {
    const p = state.pending;
    if (!p) return;
    clearTimeout(p.timer);
    state.pending = null;
    restore(p);
    const node = p.node;
    if (p.later) {
      if (!node || !node.isConnected) { draw(); return; }
      if (p.prev !== "deferred") markLater(node, false);
      const movers = [...list.querySelectorAll(".card, .grp-title, .fold")];
      await flip(movers, () => p.place.box.insertBefore(node, p.place.next && p.place.next.isConnected && p.place.next !== node ? p.place.next : null), "standard");
      if (offScreen()) return;
      node.focus({ preventScroll: true });
      node.scrollIntoView({ block: "nearest", behavior: "smooth" });
      return;
    }
    announce(p.c, true);
    menuFromList();
    if (!node || !p.place || node.isConnected === false && !p.place.box) { draw(); focusCard(p.c.id); return; }
    node.dataset.back = "1";
    (p.exits || []).forEach((a) => a.cancel()); // a removed card keeps its last frame until told otherwise
    node.getAnimations().forEach((a) => a.cancel());
    node.classList.remove("leaving");
    node.querySelectorAll(".dec-opt.chosen").forEach((b) => b.classList.remove("chosen"));
    node.style.setProperty("opacity", "0");
    const movers = [...list.querySelectorAll(".card, .grp-title, .fold")];
    await flip(movers, () => {
      if (!node.isConnected) {
        if (!p.place.box.isConnected) list.insertBefore(p.place.box, p.place.boxNext && p.place.boxNext.isConnected ? p.place.boxNext : null);
        p.place.box.insertBefore(node, p.place.next && p.place.next.isConnected ? p.place.next : null);
        const n = p.place.box.querySelector(".grp-title .n");
        if (n) setCount(n, p.place.box.querySelectorAll(".card").length);
      }
      updateCounts();
    }, "standard");
    node.style.removeProperty("opacity");
    const { easing, duration } = spring("gentle");
    node.animate([{ opacity: 0, transform: "translateX(64px)" }, { opacity: 1, transform: "translateX(0)" }], { duration, easing });
    if (offScreen()) return; // undone from another tab: the card waits in its place for your return
    node.focus({ preventScroll: true }); // the keyboard finds its place again (QA-2026-12-09-017)
    node.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  // Decisions hidden behind another tab (router.js): kept, laid out, but not where the focus can go
  function offScreen() { return el.hasAttribute("data-hidden"); }

  function focusCard(id) { const node = cardNode(id); if (node) node.focus({ preventScroll: true }); }

  async function send(keepalive) {
    const p = state.pending;
    if (!p) return;
    clearTimeout(p.timer);
    state.pending = null;
    try {
      const done = await api.decide(p.body, { keepalive });
      menuFromList();
      ctx.version = (ctx.version || 0) + 1; // the map reads the vault again on its next visit
      // and every open note counts what still waits on it (the drawers, the Reader's panel: QA-2026-12-09-202)
      window.dispatchEvent(new CustomEvent("lastro-decided", { detail: { items: done.items || [done.item] } }));
    } catch (err) {
      restore(p);
      menuFromList();
      if (!p.later) announce(p.c, true); // not recorded: the card waits again, on every screen
      state.target = p.c.id;
      draw();
      ctx.toast(t("failed") + ": " + (err.message || err.title), { tone: "bad", icon: "alert", ms: 8000 });
    }
  }

  // The menu's number counts the list this screen shows, as the title does (QA-2026-12-09-501): answers from
  // the server come back out of order around an undo, so none of them sets it; the list already says what
  // waits, the card in its undo window left out.
  function menuFromList() {
    if (!state.loaded) return;
    const items = state.items, n = (prio) => items.filter((c) => c.priority === prio).length;
    ctx.counts({ ...ctx.state.counts, waiting: items.length, blocking: n("blocking"), important: n("important") });
  }

  // A decision counts as taken the moment it is given, on every screen (the Map's queue, the drawers' "Decide
  // · N"), though it is sent only when its undo window ends (QA-2026-12-09-301): the card and its twins, which
  // are decided with it. Undone (or refused by the server), they wait again. "Later" is no decision: no word.
  function announce(c, undone) {
    window.dispatchEvent(new CustomEvent("lastro:pending", { detail: { items: [c.id, ...(c.twins || [])], undone } }));
  }

  // a decision still in its window is sent at once only when the page goes away (closed, reloaded) or a new
  // answer takes its place; going to another tab keeps the window, and its "Undo", open (QA-2026-12-09-401)
  function flush(keepalive) { if (state.pending) send(keepalive); }
  window.addEventListener("pagehide", () => flush(true));
  el.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && drawer.isOpen()) drawer.close(); });

  // keys on the card in focus (QA-2026-12-09-030): A, B, E and D, as each button's tooltip shows; never
  // while typing, and never with a modifier (the browser's own shortcuts stay)
  list.addEventListener("keydown", (ev) => {
    if (ev.ctrlKey || ev.metaKey || ev.altKey || ev.repeat || readOnly) return;
    const from = ev.target;
    if (!(from instanceof Element) || from.closest("textarea, input, select, [contenteditable]")) return;
    const node = from.closest(".card");
    if (!node || node.classList.contains("leaving")) return;
    const key = ev.key.length === 1 ? ev.key.toUpperCase() : "";
    const btn = key === "D" ? node.querySelector(".card-tools .later")
      : "ABE".includes(key) && key ? node.querySelector(`.dec-opt[data-key="${key}"]`) : null;
    if (!btn || btn.disabled) return;
    ev.preventDefault();
    btn.click();
  });

  // a link with a note filters by it; a link with an item shows that card among all; a bare #/decisoes
  // (the tab) finds the screen as it was left, but never a note's filter: that one lives only in the
  // address, so the tab, a reload and the count beside the tab all show every card (QA-2026-12-09-302)
  function route(p) {
    if (p.nota) filterByNote(p);
    else if (p.i) { state.note = null; state.target = p.i; state.filter = "all"; draw(); }
    else if (state.note) { state.note = null; state.filter = "all"; if (state.loaded) draw(true); trail(); }
  }

  load();
  if (params.nota) filterByNote(params);
  trail();
  return {
    update(p) { route(p); },
    show(p) { route(p); trail(); },
    hide() { /* the undo window stays open on the other tab: QA-2026-12-09-401 */ },
    unmount() { flush(); },
  };
}
