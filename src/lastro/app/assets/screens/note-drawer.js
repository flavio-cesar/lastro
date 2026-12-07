// The note drawer: a note opened beside what you are doing, without leaving it. One component for the
// Decisions screen and the Map: read (rendered, scrolled to the line, the sentence lit), edit with the
// change checked as a diff and saved from the sha256 it was read at, open in the Reader, see on the map.
//
//   const drawer = createNoteDrawer(ctx, { onState })
//   host.appendChild(drawer.el)
//   drawer.open({ path, line, node, notebook, head })   head: optional elements shown above the note
//   drawer.close(); drawer.isOpen(); drawer.state() -> { path, line, node, mode } | null

import { api } from "../api.js";
import { baseName, clear, h, icon, mapHref, readerHref } from "../dom.js";
import { t } from "../i18n.js";
import { problem } from "./decisoes-card.js";
import { changed, diffView, editorArea, saveNote } from "./note-edit.js";
import { renderNote, showLine } from "./note-view.js";

export function createNoteDrawer(ctx, opts) {
  const o = opts || {};
  const st = { target: null, note: null, mode: "read", draft: "", ticket: 0 };
  const head = h("header", { class: "nd-head" });
  const extra = h("div", { class: "nd-extra" });
  const bar = h("div", { class: "nd-bar", hidden: true });
  const body = h("div", { class: "nd-body scroll", tabindex: "-1" });
  const el = h("aside", { class: "note-drawer", hidden: true, "aria-label": t("noteDrawer") }, [head, extra, bar, body]);
  el.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && st.mode === "read") { ev.stopPropagation(); close(); } });

  function dirty() { return st.mode !== "read" && st.note && st.draft !== st.note.text; }
  function report() { if (o.onState) o.onState(state()); }
  function state() { return st.target ? { ...st.target, mode: st.mode } : null; }

  async function open(target) {
    if (dirty() && !confirm(t("leave"))) return;
    const same = st.target && st.note && st.target.path === target.path;
    st.target = { ...target };
    st.mode = "read";
    const ticket = ++st.ticket;
    const wasHidden = el.hidden;
    el.hidden = false;
    if (wasHidden) { el.classList.remove("nd-in"); void el.offsetWidth; el.classList.add("nd-in"); }
    clear(extra);
    if (target.head) extra.append(...[].concat(target.head).filter(Boolean));
    drawHead();
    report();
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
      if (ticket === st.ticket) { st.note = null; body.replaceChildren(problem(err)); }
    }
  }

  function close() {
    if (dirty() && !confirm(t("leave"))) return false;
    st.ticket++;
    st.target = null;
    st.note = null;
    st.mode = "read";
    el.hidden = true;
    report();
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
    const holder = h("div", { class: "nd-read" });
    body.replaceChildren(holder);
    const rendered = renderNote(holder, st.note, {});
    requestAnimationFrame(() => showLine(rendered, st.target.line, body));
  }

  async function write() {
    const result = await saveNote(st.note, st.draft, ctx);
    if (result.note) { st.note = result.note; setMode("read"); return; }
    body.prepend(result.alert);
  }

  return { el, open, close, isOpen: () => !el.hidden, state };
}
