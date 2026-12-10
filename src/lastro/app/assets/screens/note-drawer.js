// The note drawer: a note opened beside what you are doing, without leaving it. One component for the
// Decisions screen and the Map: read (rendered, scrolled to the line, the sentence lit), edit with the
// change checked as a diff and saved from the sha256 it was read at, open in the Reader, see on the map.
//
//   const drawer = createNoteDrawer(ctx, { onState })
//   host.appendChild(drawer.el)
//   drawer.open({ path, line, node, notebook, head }, from)   head: optional elements shown above the note; from: the opener
//   drawer.close(); drawer.isOpen(); drawer.state() -> { path, line, node, mode } | null
//
// Opening and closing move nothing that is on the screen: the thing that opened it (a card) is kept at
// the same height while the room beside it changes. It leaves with an exit as it came, Escape closes it
// from anywhere on the page, and the focus goes back to what opened it. Outside Decisions it offers one
// "Decide · N" for the items still open about the note.

import { api } from "../api.js";
import { baseName, clear, h, icon, mapHref, noteDecisionsHref, originLine, readerHref } from "../dom.js";
import { t } from "../i18n.js";
import { isPending } from "../pending.js";
import { problem } from "./decisoes-card.js";
import { changed, diffView, editorArea, saveNote } from "./note-edit.js";
import { fileProblem, openItems, renderNote, sameSentence, showLine } from "./note-view.js";
import { clampWidth, createGrip, readSide, saveSide } from "./side-grip.js";

// Its width and its fold (QA-2026-12-10 F-14), kept per screen: a grip on its left edge, a fold to a strip at
// the side; on a phone it stays the sheet it was. The width goes on the screen around it (--nd-w), which
// Decisions reads to give up that room on its right (drawer.css).
const WIDE = matchMedia("(min-width: 761px)");
const STRIP = 44;
const MIN_W = 320, MAX_W = 900;

const EXIT_MS = 250;
const TYPING = /^(INPUT|SELECT|TEXTAREA)$/;

// Keep `anchor` where it is on the screen across `change` (a layout that gives or takes room): what is above
// it may grow or shrink (a narrower list wraps its cards in more lines), and the scroll makes up for it.
// Near the end of a list the scroll cannot go far enough once the list got shorter (the browser clamps it,
// and the card drops: QA-2026-12-09-005), so the list gets that much room at its end (--keep-room, see
// decisions.css), which it gives back as you scroll up, unseen.
// The room changes over a few frames (Decisions narrows its list with a transition, QA-2026-12-09-205), so the
// anchor is held at its height on every frame until the change has settled; a wheel or a touch lets go.
// Its own lines rewrap as it narrows, so its height grows in steps (a line, a row of answers): what comes
// after it follows its bottom a few pixels a frame instead of jumping (a transform that runs out).
// Returns a promise that settles with it.
const SETTLE_MS = 420;
const FOLLOW_MAX_MS = 900;
function keepInPlace(anchor, change) {
  const scroller = anchor && anchor.isConnected ? anchor.closest(".scroll") : null;
  if (!scroller) { change(); return Promise.resolve(); }
  const before = anchor.getBoundingClientRect().top;
  const hold = () => {
    const want = scroller.scrollTop + anchor.getBoundingClientRect().top - before;
    const short = want - (scroller.scrollHeight - scroller.clientHeight);
    if (short > 0) setRoom(scroller, room(scroller) + Math.ceil(short));
    if (Math.abs(scroller.scrollTop - want) > 0.01) scroller.scrollTop = want;
  };
  // everything after the anchor inside the scroller, in order: its next siblings, then its parents' next siblings
  const after = [];
  for (let n = anchor; n && n !== scroller; n = n.parentElement) for (let s = n.nextElementSibling; s; s = s.nextElementSibling) after.push(s);
  const bottom = () => anchor.getBoundingClientRect().bottom;
  let shown = bottom(); // where the things after it are drawn to start, as the eye last saw them
  const follow = (end) => {
    const real = bottom(), gap = real - shown;
    shown = end || Math.abs(gap) < 0.5 ? real : shown + Math.sign(gap) * Math.min(Math.abs(gap), Math.max(1, Math.abs(gap) * 0.14));
    const off = Math.round((shown - real) * 10) / 10;
    for (const e of after) if (e.isConnected) { if (off) e.style.setProperty("translate", `0 ${off}px`); else e.style.removeProperty("translate"); }
    return !off;
  };
  change();
  hold();
  follow();
  const mine = (scroller.lastroHold || 0) + 1; // a newer hold (the drawer opened again at once) takes over
  scroller.lastroHold = mine;
  return new Promise((done) => {
    const start = performance.now();
    let free = false;
    const letGo = () => { free = true; };
    scroller.addEventListener("wheel", letGo, { passive: true, once: true });
    scroller.addEventListener("touchstart", letGo, { passive: true, once: true });
    const step = (now) => {
      if (scroller.lastroHold !== mine) free = true;
      const going = !free && anchor.isConnected;
      if (going) hold();
      const caught = follow(!going || now - start > FOLLOW_MAX_MS);
      if (going && (now - start < SETTLE_MS || !caught)) { requestAnimationFrame(step); return; }
      scroller.removeEventListener("wheel", letGo);
      scroller.removeEventListener("touchstart", letGo);
      done();
    };
    requestAnimationFrame(step);
  });
}

function room(scroller) { return parseFloat(scroller.style.getPropertyValue("--keep-room")) || 0; }
function setRoom(scroller, px) {
  scroller.style.setProperty("--keep-room", Math.max(0, px) + "px");
  if (scroller.dataset.keepRoom) return;
  scroller.dataset.keepRoom = "1";
  scroller.addEventListener("scroll", () => {
    const spare = scroller.scrollHeight - scroller.clientHeight - scroller.scrollTop;
    const r = room(scroller);
    if (r > 0 && spare > 0) setRoom(scroller, r - spare);
  }, { passive: true });
}

export function createNoteDrawer(ctx, opts) {
  const o = opts || {};
  const st = { target: null, note: null, mode: "read", draft: "", ticket: 0, opener: null, closing: 0, settle: Promise.resolve() };
  const head = h("header", { class: "nd-head" });
  const extra = h("div", { class: "nd-extra" });
  const bar = h("div", { class: "nd-bar", hidden: true });
  const body = h("div", { class: "nd-body scroll", tabindex: "-1" });
  const el = h("aside", { class: "note-drawer", hidden: true, "aria-label": t("noteDrawer") }, [head, extra, bar, body]);
  el.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && st.mode === "read") { ev.stopPropagation(); close(); } });

  // --- width and fold (F-14) ----------------------------------------------------------------------------
  // the screen it lives on names what is kept: Decisions and the Map each remember their own
  const sideName = () => "drawer-" + (el.closest(".dec") ? "decisoes" : "mapa");
  let side = null;
  const kept = () => side || (side = readSide(sideName()));
  const limits = () => {
    const host = el.parentElement, room = host ? host.getBoundingClientRect().width : innerWidth;
    return [MIN_W, Math.min(MAX_W, room - (el.closest(".dec") ? 360 : 320))];
  };
  function applySide() {
    const host = el.parentElement;
    if (!host) return;
    const s = kept();
    const folded = WIDE.matches && !!s.folded;
    el.toggleAttribute("data-folded", folded);
    if (!WIDE.matches) host.style.removeProperty("--nd-w");
    else if (folded) host.style.setProperty("--nd-w", STRIP + "px");
    else if (s.w) host.style.setProperty("--nd-w", clampWidth(s.w, limits()) + "px");
    else host.style.removeProperty("--nd-w");
    grip.sync();
  }
  // the screen around it measures again (the Map its cover) once a frame while the width moves
  let told = 0;
  const tell = () => { if (!told) told = requestAnimationFrame(() => { told = 0; if (isOpen()) report(); }); };
  const grip = createGrip({
    name: "note", dir: -1, label: t("gripNote"),
    width: () => (kept().w ? clampWidth(kept().w, limits()) : 0) || el.getBoundingClientRect().width,
    limits,
    set: (px, done) => {
      kept().w = px;
      if (el.parentElement) el.parentElement.style.setProperty("--nd-w", px + "px");
      if (done) side = saveSide(sideName(), { w: px });
      tell();
    },
    reset: () => { side = saveSide(sideName(), { w: null }); applySide(); tell(); },
  });
  function fold(on) {
    side = saveSide(sideName(), { folded: on });
    const at = document.activeElement;
    // the list beside it takes the room back or gives it up: the card being read stays where it is
    st.settle = keepInPlace(anchor(), () => { applySide(); report(); });
    if (on && at && el.contains(at)) strip.focus({ preventScroll: true });
    else if (!on) { const b = head.querySelector(".nd-fold"); if (b) b.focus({ preventScroll: true }); }
  }
  const strip = h("button", { type: "button", class: "nd-strip nd-unfold", "aria-label": t("unfoldNote"), "data-tip": t("unfoldNote"),
    on: { click: () => fold(false) } }, [icon("sidebar"), icon("file")]);
  el.append(grip.el, strip);
  const onWide = () => { if (!el.hidden) applySide(); };
  WIDE.addEventListener("change", onWide);

  // Escape with the focus anywhere: not while typing in a field, not while a menu or a panel that
  // listens for it is open, not while this drawer's screen is behind another tab
  function onPageKey(ev) {
    if (ev.key !== "Escape" || ev.defaultPrevented || !isOpen() || st.mode !== "read") return;
    if (TYPING.test((ev.target && ev.target.tagName) || "") || (ev.target && ev.target.isContentEditable)) return;
    if (el.closest("[inert], [data-hidden]")) return;
    const screen = el.closest(".screen") || document;
    if (screen.querySelector('[aria-expanded="true"]:is([aria-haspopup], [aria-controls])')) return;
    close();
  }
  document.addEventListener("keydown", onPageKey);

  function dirty() { return st.mode !== "read" && st.note && st.draft !== st.note.text; }
  function report() { if (o.onState) o.onState(state()); }
  function state() { return st.target ? { ...st.target, mode: st.mode } : null; }
  function isOpen() { return !el.hidden && !st.closing; }
  // the thing kept in place: the whole card that opened the note (not the side inside it, whose top moves
  // when the card's title wraps in the narrower list), else the row
  function anchor() { const a = st.opener; return a && a.isConnected ? a.closest(".card") || a.closest(".fact, li") || a : null; }

  // from: the element that opened it, when the caller knows it (a click does not focus a link everywhere)
  async function open(target, from) {
    if (dirty() && !confirm(t("leave"))) return;
    const same = st.target && st.note && st.target.path === target.path;
    const active = document.activeElement;
    if (from && from.isConnected) st.opener = from;
    else if (active && active !== document.body && !el.contains(active)) st.opener = active;
    st.target = { ...target };
    st.mode = "read";
    const ticket = ++st.ticket;
    const wasHidden = el.hidden || !!st.closing;
    if (st.closing) { clearTimeout(st.closing); st.closing = 0; el.classList.remove("nd-out"); }
    clear(extra);
    // the Map's own "Decide" buttons give way to the one counted from the note (drawDecide)
    if (target.head) extra.append(...[].concat(target.head).filter(Boolean));
    drawHead();
    // another note asked for: shown whole, even if the drawer was folded (F-14); the same note keeps the fold
    if (!same && kept().folded) side = saveSide(sideName(), { folded: false });
    st.settle = keepInPlace(wasHidden ? anchor() : null, () => { applySide(); el.hidden = false; report(); });
    if (wasHidden) { el.classList.remove("nd-in"); void el.offsetWidth; el.classList.add("nd-in"); }
    // the same note again (the Map reads its vault again after a decision): shown at once, its facts read
    // again behind it, so "Decide · N" counts what still waits
    if (same) { drawRead(); refreshFacts(); return; }
    if (!target.path) { // a node with no file of its own (an agent): only its head
      st.note = null;
      drawHead();
      body.replaceChildren(h("p", { class: "muted nd-none", text: t("noSource") }));
      return;
    }
    body.replaceChildren(h("div", { class: "sk-doc" }, [h("i"), h("i"), h("i")]));
    try {
      const note = await api.file(target.path);
      if (ticket !== st.ticket) return;
      st.note = note;
      st.draft = note.text;
      drawHead();
      drawRead();
    } catch (err) {
      if (ticket === st.ticket) { st.note = null; body.replaceChildren(problem(fileProblem(err))); }
    }
  }

  function close() {
    if (!isOpen()) return true;
    if (dirty() && !confirm(t("leave"))) return false;
    const focusInside = el.contains(document.activeElement) || document.activeElement === document.body || !document.activeElement;
    st.ticket++;
    st.target = null;
    st.note = null;
    st.mode = "read";
    // out of the layout at once (what was beside it takes the room back, the card stays put), then the exit
    st.settle = keepInPlace(anchor(), () => { el.classList.remove("nd-in"); el.classList.add("nd-out"); report(); });
    st.closing = setTimeout(() => { st.closing = 0; el.hidden = true; el.classList.remove("nd-out"); }, EXIT_MS);
    const back = st.opener;
    if (focusInside && back && back.isConnected && back.getClientRects().length) back.focus({ preventScroll: true });
    if (o.onClose) o.onClose();
    return true;
  }

  function drawHead() {
    clear(head);
    const tg = st.target;
    const note = st.note;
    const tools = h("div", { class: "nd-tools" }, [
      tg.path ? h("a", { class: "ib", href: readerHref(tg.path, tg.line), "data-tip": t("openReaderFull"), "aria-label": t("openReaderFull"), "data-open-reader": "" }, [icon("open")]) : null,
      tg.node ? h("a", { class: "ib", href: mapHref(tg.node, tg.notebook), "data-tip": t("seeOnMap"), "aria-label": t("seeOnMap") }, [icon("target")]) : null,
      note && note.writable ? h("button", { type: "button", class: "ib", "aria-pressed": st.mode !== "read" ? "true" : "false", "data-tip": t("edit"), "aria-label": t("edit"),
        on: { click: () => setMode(st.mode === "read" ? "edit" : "read") } }, [icon("pencil")]) : null,
      h("button", { type: "button", class: "ib nd-fold", "data-tip": t("foldNote"), "aria-label": t("foldNote"), on: { click: () => fold(true) } }, [icon("sidebar")]),
      h("button", { type: "button", class: "ib", "data-tip": t("close"), "aria-label": t("close"), on: { click: close } }, [icon("x")]),
    ]);
    head.append(h("div", { class: "nd-id" }, [h("p", { class: "nd-file" }, [icon(note && note.kind === "memory" ? "brain" : "file"),
      h("span", { class: "nd-name", text: tg.path ? baseName(tg.path) : tg.title || "" }),
      tg.line ? h("span", { class: "nd-line", text: String(tg.line) }) : null,
      note && !note.writable ? h("span", { class: "nd-lock", "data-tip": t("notWritable"), "aria-label": t("notWritable"), role: "img" }, [icon("lock")]) : null]),
      originLine(note && note.origin, "nd-origin")]), tools);
  }

  // One way to the decisions about this note, counting only the items still open (the server sends
  // the note with them), less a decision given and still in its undo window (pending.js, QA-2026-12-09-301).
  // Not in Decisions, where the note is already beside its decision.
  function drawDecide() {
    for (const old of extra.querySelectorAll(".nd-decide")) old.remove();
    if (!st.note || el.closest(".dec")) return;
    const items = openItems(st.note, st.target.node).filter((i) => !isPending(i));
    if (!items.length) return;
    const top = items[0].priority;
    // Decisions opens filtered to these cards, the first one in focus (QA-2026-12-09-110)
    extra.appendChild(h("div", { class: "dr-acts nd-decide" }, [h("a", { class: "opt prio-" + top, href: noteDecisionsHref(st.target.path, st.target.node) },
      [icon(top === "blocking" ? "alert" : "diamond"), h("span", { text: t("decide") + (items.length > 1 ? ` · ${items.length}` : "") })])]));
  }

  // What waits on the note changed (a decision was recorded, on any screen): its facts are read again and
  // "Decide · N" counts anew, without a reload; the note itself stays as it is read (QA-2026-12-09-202)
  async function refreshFacts() {
    if (!st.note || !st.target || !st.target.path) return;
    const ticket = st.ticket, path = st.target.path;
    let fresh;
    try { fresh = await api.file(path); } catch (err) { return; }
    if (ticket !== st.ticket || !st.note || !st.target || st.target.path !== path) return;
    if (JSON.stringify(fresh.facts) === JSON.stringify(st.note.facts)) return;
    st.note.facts = fresh.facts;
    drawDecide();
  }
  window.addEventListener("lastro-decided", refreshFacts);
  window.addEventListener("lastro:pending", () => { if (st.note) drawDecide(); });

  function drawBar() {
    clear(bar);
    bar.hidden = st.mode === "read";
    if (st.mode === "edit") {
      const n = changed(st.note.text, st.draft);
      bar.append(h("span", { class: "rd-changes", text: n ? t("changed", n) : t("unchanged") }),
        h("button", { type: "button", class: "opt primary", disabled: !n, on: { click: () => setMode("review") } }, [icon("save"), h("span", { text: t("save") })]));
    } else if (st.mode === "review") {
      bar.append(h("button", { type: "button", class: "opt", on: { click: () => setMode("edit") } }, [icon("arrow-left"), h("span", { text: t("back") })]),
        h("button", { type: "button", class: "opt primary", on: { click: write } }, [icon("check"), h("span", { text: t("write") })]));
    }
  }

  function setMode(mode) {
    st.mode = mode;
    drawHead();
    drawBar();
    report();
    body.classList.toggle("editing", mode === "edit");
    if (mode === "read") { st.draft = st.note.text; drawRead(); }
    else if (mode === "edit") body.replaceChildren(editorArea(st.draft, st.target.line, (text) => { st.draft = text; drawBar(); }));
    else body.replaceChildren(diffView(st.note.text, st.draft));
  }

  function drawRead() {
    drawBar();
    drawDecide();
    const holder = h("div", { class: "nd-read" });
    body.replaceChildren(holder);
    const rendered = renderNote(holder, st.note, {});
    requestAnimationFrame(() => {
      if (!st.target) return;
      const lit = showLine(rendered, st.target.line, body);
      // a title that only repeats the sentence lit just below it says nothing new
      const title = extra.querySelector(".dr-title");
      if (title) title.hidden = !!lit && sameSentence(title.textContent, lit.textContent);
    });
  }

  async function write() {
    const result = await saveNote(st.note, st.draft, ctx);
    if (result.note) { st.note = result.note; setMode("read"); return; }
    body.prepend(result.alert);
  }

  // settled(): resolves once the room beside the drawer stopped changing (the card it opened from held still)
  return { el, open, close, isOpen, state, settled: () => st.settle };
}
