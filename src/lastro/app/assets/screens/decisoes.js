// Decisions: what your agents left for you, most urgent first (cards: decisoes-card.js).
//
// A file under a sentence opens the note in a drawer beside the list: you read the rule you are
// deciding without leaving the decision. An answer confirms the choice, the card slides out and the
// ones below rise on a spring (FLIP); it is sent after a few seconds, so it can be undone, and undoing
// brings the card back the way it left. "Later" keeps the card, last in its group, marked. The card in
// focus takes keys (A, B, E, D). The screen is kept when you go to another tab, so coming back finds the
// same scroll, filter, open note and card.

import { api } from "../api.js";
import { clear, h, icon, setCount } from "../dom.js";
import { t } from "../i18n.js";
import { flip, play, spring } from "../motion.js";
import { buildCard, empty, problem, skeleton } from "./decisoes-card.js";
import { createNoteDrawer } from "./note-drawer.js";

const UNDO_MS = 6000;
// No "blocking" filter: the blocking cards are the first group, under a title that counts them, and the
// head says how many there are; a third place for the same number is noise (QA-2026-12-09-011).
const FILTERS = [
  ["conflict", "swap", (c) => c.kind === "conflict" || c.kind === "undated"],
  ["replaced", "history", (c) => c.kind === "superseded_cited" || c.kind === "stale_copy"],
  ["duplicate", "copy", (c) => c.kind === "duplicate"],
  ["memory", "brain", (c) => c.kind === "newer_memory"],
];
const GROUPS = ["blocking", "important", "can_wait"];

export function mount(el, params, ctx) {
  const state = { items: [], filter: "all", pending: null, open: { can_wait: false }, target: params.i || null, reading: null };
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
      ctx.counts(data.counts);
      draw(true);
    } catch (err) {
      list.replaceChildren(problem(err, load));
    }
  }

  function visible() {
    const f = FILTERS.find((x) => x[0] === state.filter);
    return state.items.filter((c) => !f || f[2](c));
  }

  function drawHead() {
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
    const bar = h("div", { class: "dec-chips", role: "toolbar", "aria-label": t("filter") });
    const chip = (key, iconName, label, count) => h("button", {
      type: "button", class: "dec-chip chip-" + key, "aria-pressed": state.filter === key ? "true" : "false",
      "data-tip": iconName ? label : null, "aria-label": `${label} ${count}`, "data-label": label,
      on: { click: () => { state.filter = key; draw(true); trail(); } },
    }, [iconName ? icon(iconName) : h("span", { class: "lbl", text: label }), h("span", { class: "n", text: String(count) })]);
    bar.appendChild(chip("all", null, t("all"), waiting));
    for (const [key, iconName, test] of FILTERS) {
      const n = state.items.filter(test).length;
      if (n) bar.appendChild(chip(key, iconName, t("filters." + key), n));
    }
    head.appendChild(bar);
  }

  // the counts change in place, rolling: the head is not rebuilt for one decision
  function updateCounts() {
    const waiting = state.items.length;
    const blocking = state.items.filter((c) => c.priority === "blocking").length;
    const num = head.querySelector(".num");
    if (!num || !waiting) { drawHead(); return; }
    setCount(num, waiting);
    head.querySelector(".sum-words").textContent = " " + t("waiting", waiting).replace(/^\d+\s*/, "");
    const blk = head.querySelector(".blk");
    blk.hidden = !blocking;
    setCount(head.querySelector(".blk-n"), blocking);
    head.querySelectorAll(".dec-chip").forEach((chipEl) => {
      const key = [...chipEl.classList].find((c) => c.startsWith("chip-")).slice(5);
      const f = FILTERS.find((x) => x[0] === key);
      const n = f ? state.items.filter(f[2]).length : waiting;
      setCount(chipEl.querySelector(".n"), n);
      chipEl.setAttribute("aria-label", `${chipEl.dataset.label} ${n}`); // the name says the number shown (QA-2026-12-09-017)
    });
  }

  // Cards arrive with a short stagger only when the list is new (first load, a filter).
  function draw(animate) {
    drawHead();
    clear(list);
    list.classList.toggle("enter", !!animate);
    const shown = visible();
    if (!state.items.length) { list.appendChild(empty()); return; }
    const urgent = shown.some((c) => c.priority !== "can_wait");
    for (const group of GROUPS) {
      const cards = shown.filter((c) => c.priority === group);
      if (!cards.length) continue;
      const folded = group === "can_wait" && urgent && !state.open.can_wait && state.filter === "all"
        && !cards.some((c) => c.id === state.target || c.id === state.reading);
      const title = h("h2", { class: "grp-title grp-" + group }, [icon(group === "blocking" ? "alert" : group === "important" ? "diamond" : "clock"),
        h("span", { text: t("groups." + group) }), h("span", { class: "n", text: String(cards.length) })]);
      const box = h("section", { class: "grp", "data-group": group }, [title]);
      if (folded) {
        box.appendChild(h("button", { type: "button", class: "fold", on: { click: () => { state.open.can_wait = true; draw(); } } },
          [icon("chevron-down"), h("span", { text: t("showGroup", cards.length) })]));
      } else cards.forEach((c, k) => box.appendChild(buildCard(c, k, handlers)));
      list.appendChild(box);
    }
    markReading();
    if (state.target) focusTarget();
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
  function openNote(c, s) {
    state.reading = c.id;
    state.readingGroup = c.priority;
    drawer.open({ path: s.path, line: s.line, node: s.claim, notebook: c.notebook });
    markReading();
    const node = cardNode(c.id);
    if (node) requestAnimationFrame(() => node.scrollIntoView({ block: "nearest", behavior: "smooth" }));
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
    const steps = [{ label: t("decisions"), icon: "inbox", on: () => { drawer.close(); if (state.filter !== "all") { state.filter = "all"; draw(true); } } }];
    if (s) {
      const group = state.readingGroup || "important";
      steps.push({ label: t("groups." + group), icon: group === "blocking" ? "alert" : group === "important" ? "diamond" : "clock",
        on: () => { drawer.close(); const g = list.querySelector(`.grp[data-group="${group}"]`); if (g) g.scrollIntoView({ block: "start", behavior: "smooth" }); } });
      steps.push({ label: s.path.split("/").pop() + (s.line ? ` · ${t("line")} ${s.line}` : ""), icon: "file" });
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
    if (state.reading === c.id) { state.reading = null; markReading(); }
    ctx.counts({ ...ctx.state.counts, waiting: ctx.state.counts.waiting - 1,
      blocking: ctx.state.counts.blocking - (c.priority === "blocking" ? 1 : 0) });
    updateCounts();
    // a written answer is kept in the decisions log; the file changes when the owner applies (QA-2026-12-09-003)
    ctx.toast(option.effect === "edit" ? t("textKept") : t("decided", option.label),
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
      if (!state.items.length) draw();
    }, "standard");
    passFocus(heir);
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
      node.focus({ preventScroll: true });
      node.scrollIntoView({ block: "nearest", behavior: "smooth" });
      return;
    }
    ctx.refreshCounts();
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
    node.focus({ preventScroll: true }); // the keyboard finds its place again (QA-2026-12-09-017)
    node.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  function focusCard(id) { const node = cardNode(id); if (node) node.focus({ preventScroll: true }); }

  async function send(keepalive) {
    const p = state.pending;
    if (!p) return;
    clearTimeout(p.timer);
    state.pending = null;
    try {
      const done = await api.decide(p.body, { keepalive });
      ctx.counts(pendingOff(done.counts));
      ctx.version = (ctx.version || 0) + 1; // the map reads the vault again on its next visit
    } catch (err) {
      restore(p);
      state.target = p.c.id;
      draw();
      ctx.toast(t("failed") + ": " + (err.message || err.title), { tone: "bad", icon: "alert", ms: 8000 });
    }
  }

  // the server's counts, less the card still waiting out its undo window (an answer sent earlier can
  // come back after the next one was given)
  function pendingOff(counts) {
    const p = state.pending;
    if (!p || p.later) return counts;
    return { ...counts, waiting: counts.waiting - 1, blocking: counts.blocking - (p.c.priority === "blocking" ? 1 : 0) };
  }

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

  load();
  trail();
  return {
    update(p) { if (p.i) { state.target = p.i; state.filter = "all"; draw(); } },
    show(p) { if (p.i) { state.target = p.i; state.filter = "all"; draw(); } trail(); },
    hide() { flush(); },
    unmount() { flush(); },
  };
}
