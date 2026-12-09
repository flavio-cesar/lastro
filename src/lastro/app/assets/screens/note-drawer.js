// The note drawer: a note opened beside what you are doing, without leaving it. One component for the
// Decisions screen and the Map: read (rendered, scrolled to the line, the sentence lit), edit with the
// change checked as a diff and saved from the sha256 it was read at, open in the Reader, see on the map.
//
//   const drawer = createNoteDrawer(ctx, { onState })
//   host.appendChild(drawer.el)
//   drawer.open({ path, line, node, notebook, head })   head: optional elements shown above the note
//   drawer.close(); drawer.isOpen(); drawer.state() -> { path, line, node, mode } | null
//
// Opening and closing move nothing that is on the screen: the thing that opened it (a card) is kept at
// the same height while the room beside it changes. It leaves with an exit as it came, Escape closes it
// from anywhere on the page, and the focus goes back to what opened it. Outside Decisions it offers one
// "Decide · N" for the items still open about the note.

import { api } from "../api.js";
import { baseName, clear, decisionHref, h, icon, mapHref, readerHref } from "../dom.js";
import { t } from "../i18n.js";
import { problem } from "./decisoes-card.js";
import { changed, diffView, editorArea, saveNote } from "./note-edit.js";
import { fileProblem, openItems, renderNote, sameSentence, showLine } from "./note-view.js";

const EXIT_MS = 250;
const TYPING = /^(INPUT|SELECT|TEXTAREA)$/;

// Keep `anchor` where it is on the screen across `change` (a layout that gives or takes room).
function keepInPlace(anchor, change) {
  const scroller = anchor && anchor.isConnected ? anchor.closest(".scroll") : null;
  const before = scroller ? anchor.getBoundingClientRect().top : 0;
  change();
  if (scroller) scroller.scrollTop += anchor.getBoundingClientRect().top - before;
}

export function createNoteDrawer(ctx, opts) {
  const o = opts || {};
  const st = { target: null, note: null, mode: "read", draft: "", ticket: 0, opener: null, closing: 0 };
  const head = h("header", { class: "nd-head" });
  const extra = h("div", { class: "nd-extra" });
  const bar = h("div", { class: "nd-bar", hidden: true });
  const body = h("div", { class: "nd-body scroll", tabindex: "-1" });
  const el = h("aside", { class: "note-drawer", hidden: true, "aria-label": t("noteDrawer") }, [head, extra, bar, body]);
  el.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && st.mode === "read") { ev.stopPropagation(); close(); } });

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
  function anchor() { const a = st.opener; return a && a.isConnected ? a.closest(".card, .fact, li") || a : null; }

  async function open(target) {
    if (dirty() && !confirm(t("leave"))) return;
    const same = st.target && st.note && st.target.path === target.path;
    const active = document.activeElement;
    if (active && active !== document.body && !el.contains(active)) st.opener = active;
    st.target = { ...target };
    st.mode = "read";
    const ticket = ++st.ticket;
    const wasHidden = el.hidden || !!st.closing;
    if (st.closing) { clearTimeout(st.closing); st.closing = 0; el.classList.remove("nd-out"); }
    clear(extra);
    // the Map's own "Decide" buttons give way to the one counted from the note (drawDecide)
    if (target.head) extra.append(...[].concat(target.head).filter((n) => n && !(n.classList && n.classList.contains("dr-acts"))));
    drawHead();
    keepInPlace(wasHidden ? anchor() : null, () => { el.hidden = false; report(); });
    if (wasHidden) { el.classList.remove("nd-in"); void el.offsetWidth; el.classList.add("nd-in"); }
    if (same) { drawRead(); return; }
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
    keepInPlace(anchor(), () => { el.classList.remove("nd-in"); el.classList.add("nd-out"); report(); });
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
      h("button", { type: "button", class: "ib", "data-tip": t("close"), "aria-label": t("close"), on: { click: close } }, [icon("x")]),
    ]);
    head.append(h("p", { class: "nd-file" }, [icon(note && note.kind === "memory" ? "brain" : "file"),
      h("span", { class: "nd-name", text: tg.path ? baseName(tg.path) : tg.title || "" }),
      tg.line ? h("span", { class: "nd-line", text: String(tg.line) }) : null,
      note && !note.writable ? h("span", { class: "nd-lock", "data-tip": t("notWritable"), "aria-label": t("notWritable"), role: "img" }, [icon("lock")]) : null]), tools);
  }

  // One way to the decisions about this note, counting only the items still open (the server sends
  // the note with them). Not in Decisions, where the note is already beside its decision.
  function drawDecide() {
    for (const old of extra.querySelectorAll(".nd-decide")) old.remove();
    if (!st.note || el.closest(".dec")) return;
    const items = openItems(st.note, st.target.node);
    if (!items.length) return;
    const top = items[0].priority;
    extra.appendChild(h("div", { class: "dr-acts nd-decide" }, [h("a", { class: "opt prio-" + top, href: decisionHref(items[0].id) },
      [icon(top === "blocking" ? "alert" : "diamond"), h("span", { text: t("decide") + (items.length > 1 ? ` · ${items.length}` : "") })])]));
  }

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

  return { el, open, close, isOpen, state };
}
