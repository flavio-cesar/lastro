// Reader: the notes as they read, the line a decision points at lit up, an edit checked as a diff
// before it is written, and beside it what Lastro knows about each line.

import { api } from "../api.js";
import { CATEGORY_ICON, baseName, clear, h, icon, iconButton, mapHref, noteDecisionsHref, originLine, readerHref } from "../dom.js";
import { t } from "../i18n.js";
import { isPending } from "../pending.js";
import { problem } from "./decisoes-card.js";
import { changed, diffView, editorArea, saveNote } from "./note-edit.js";
import { createTree } from "./leitor-tree.js";
import { fileProblem, groupFacts, openItems, renderNote, showLine } from "./note-view.js";
import { clampWidth, createGrip, readSide, saveSide } from "./side-grip.js";

// The side columns (QA-2026-12-10 F-14): their first widths (screens.css), their limits, and the least the
// note keeps between them
const SIDES = {
  tree: { first: () => (matchMedia("(max-width: 1099px)").matches ? 260 : 280), min: 200, max: 480, dir: 1, prop: "--rd-tree-w" },
  facts: { first: () => 330, min: 260, max: 520, dir: -1, prop: "--rd-facts-w" },
};
const NOTE_MIN = 420;

export function mount(el, params, ctx) {
  const st = { roots: [], note: null, mode: "read", draft: "", path: null, line: null, body: null, token: 0 };
  const treeSlot = h("aside", { class: "rd-tree", "aria-label": t("files") });
  const bar = h("div", { class: "rd-bar" });
  const page = h("div", { class: "rd-page scroll", tabindex: "-1" });
  const facts = h("aside", { class: "rd-facts scroll", "aria-label": t("knows") });
  const shade = h("div", { class: "rd-shade", on: { click: () => panel("") } });
  const section = h("section", { class: "rd", "data-panel": "" }, [treeSlot, h("article", { class: "rd-doc" }, [bar, page]), facts, shade]);
  el.appendChild(section);
  let tree = null;

  function panel(name, keep) {
    const was = section.getAttribute("data-panel");
    const next = !keep && was === name ? "" : name;
    section.setAttribute("data-panel", next);
    // closed from inside (a fact, a file picked): the focus goes back to the page, not to nowhere
    const at = document.activeElement;
    shut();
    if (at && ((facts.inert && facts.contains(at)) || (treeSlot.inert && treeSlot.contains(at)))) page.focus({ preventScroll: true });
  }

  async function start() {
    try {
      st.roots = (await api.tree()).roots;
      tree = createTree(st.roots, () => panel(""));
      treeSlot.replaceChildren(tree.el);
    } catch (err) {
      treeSlot.replaceChildren(problem(err));
    }
    route(params);
  }

  function route(p) {
    if (p.f) open(p.f, p.l ? parseInt(p.l, 10) : null);
    else welcome();
  }

  function dirty() { return st.mode !== "read" && st.note && st.draft !== st.note.text; }

  async function open(path, line) {
    if (st.note && st.note.path === path && !dirty()) {
      st.line = line;
      trail(path, line);
      if (st.mode === "read") showLine(st.body, line, page);
      return;
    }
    if (dirty() && !confirm(t("leave"))) return;
    const ticket = ++st.token;
    st.path = path; st.line = line; st.mode = "read";
    if (tree) tree.select(path);
    trail(path, line);
    page.replaceChildren(h("div", { class: "sk-doc" }, [h("i"), h("i"), h("i"), h("i")]));
    try {
      const note = await api.file(path);
      if (ticket !== st.token) return;
      st.note = note;
      st.draft = note.text;
      drawBar();
      drawRead();
      drawFacts();
    } catch (err) {
      if (ticket !== st.token) return;
      st.note = null;
      drawBar();
      page.replaceChildren(problem(fileProblem(err)));
      clear(facts);
    }
  }

  // Reader › notebook › folder: the trail ends where the file lives; the file and its line are named once,
  // in the bar above the note (QA-2026-12-09-107). The notebook step opens the tree at that notebook.
  function trail(path, line) {
    const parts = path.split("/");
    const steps = [
      { label: t("reader"), icon: "book", href: "#/leitor" },
      { label: parts[0], icon: parts[0] === "global" ? "globe" : "book", on: () => { if (tree) tree.reveal(parts[0]); if (matchMedia("(max-width: 760px)").matches) panel("tree", true); } },
    ];
    if (parts.length > 2) steps.push({ label: parts.slice(1, -1).join("/"), icon: "folder" });
    ctx.trail("leitor", steps);
    const at = bar.querySelector(".rd-line");
    if (at) { at.textContent = line ? String(line) : ""; at.hidden = !line; if (line) at.setAttribute("aria-label", `${t("line")} ${line}`); }
  }

  // --- the bar ----------------------------------------------------------------------------
  function drawBar() {
    clear(bar);
    // the tree's and the facts' buttons: on a phone (and the facts below 1100) they slide the panel in, as before;
    // where the panel is a column they fold it and open it again (QA-2026-12-10 F-14)
    bar.appendChild(iconButton(t("files"), "sidebar", { class: "ib rd-only-small rd-fold-tree", "aria-expanded": shown("tree") ? "true" : "false",
      on: { click: () => (narrow.tree.matches ? panel("tree") : fold("tree")) } }));
    const note = st.note;
    bar.appendChild(h("div", { class: "rd-id" }, [h("p", { class: "rd-name" }, note ? [icon(note.kind === "memory" ? "brain" : "file"), h("span", { text: baseName(note.path) }),
      h("span", { class: "rd-line", text: st.line ? String(st.line) : "", hidden: !st.line, "aria-label": st.line ? `${t("line")} ${st.line}` : null }),
      note.writable ? null : h("span", { class: "rd-lock", "data-tip": t("notWritable"), "aria-label": t("notWritable"), role: "img" }, [icon("lock")])] : []),
      originLine(note && note.origin, "rd-origin")]));
    if (note) {
      const seg = h("div", { class: "seg", role: "group" });
      const modeBtn = (mode, label, iconName, disabled) => h("button", { type: "button", "aria-pressed": st.mode !== "read" === (mode === "edit") ? "true" : "false",
        disabled, "data-tip": disabled ? t("notWritable") : null, on: { click: () => setMode(mode) } }, [icon(iconName), h("span", { class: "lbl", text: label })]);
      seg.append(modeBtn("read", t("read"), "eye"), modeBtn("edit", t("edit"), "pencil", !note.writable));
      bar.appendChild(seg);
      if (st.mode === "edit") {
        const n = changed(note.text, st.draft);
        bar.appendChild(h("span", { class: "rd-changes", text: n ? t("changed", n) : t("unchanged") }));
        bar.appendChild(h("button", { type: "button", class: "opt primary", disabled: !n, on: { click: () => setMode("review") } },
          [icon("save"), h("span", { class: "lbl", text: t("save") })]));
      }
      if (st.mode === "review") {
        bar.appendChild(h("button", { type: "button", class: "opt", on: { click: () => setMode("edit") } }, [icon("arrow-left"), h("span", { class: "lbl", text: t("back") })]));
        bar.appendChild(h("button", { type: "button", class: "opt primary", on: { click: write } }, [icon("check"), h("span", { class: "lbl", text: t("write") })]));
      }
    }
    bar.appendChild(iconButton(t("knows"), "info", { class: "ib rd-only-mid rd-fold-facts", "aria-expanded": shown("facts") ? "true" : "false",
      on: { click: () => (narrow.facts.matches ? panel("facts") : fold("facts")) } }));
  }

  function setMode(mode) {
    st.mode = mode;
    drawBar();
    if (mode === "read") drawRead();
    else if (mode === "edit") drawEdit();
    else drawReview();
  }

  // --- read, edit, review -------------------------------------------------------------------
  function drawRead() {
    st.draft = st.note.text;
    const holder = h("div", { class: "rd-read" });
    page.replaceChildren(holder);
    if (!st.note.text.trim()) holder.appendChild(h("p", { class: "muted", text: t("empty") }));
    st.body = renderNote(holder, st.note, { roots: st.roots });
    st.body.addEventListener("click", (ev) => {
      const block = ev.target.closest(".has-fact");
      if (block) highlightFact(+block.getAttribute("data-line"), +block.getAttribute("data-end"));
    });
    requestAnimationFrame(() => showLine(st.body, st.line, page));
  }

  function drawEdit() {
    page.replaceChildren(editorArea(st.draft, st.line, (text) => { st.draft = text; drawBar(); }));
  }

  function drawReview() {
    page.replaceChildren(diffView(st.note.text, st.draft));
  }

  async function write() {
    const note = st.note;
    const result = await saveNote(note, st.draft, ctx);
    if (result.note) { st.note = result.note; st.mode = "read"; drawBar(); drawRead(); drawFacts(); return; }
    if (result.conflict) result.alert.appendChild(h("button", { type: "button", class: "opt", on: { click: () => { st.draft = ""; st.note = null; open(note.path, st.line); } } },
      [icon("undo"), h("span", { text: t("reload") })]));
    page.prepend(result.alert);
  }

  // --- what Lastro knows ----------------------------------------------------------------------
  function drawFacts() {
    clear(facts);
    const known = st.note.facts || { readers: [], lines: [] };
    facts.appendChild(h("h2", { class: "pane-title" }, [icon("eye"), h("span", { text: t("readers") })]));
    facts.appendChild(known.readers.length
      ? h("ul", { class: "readers" }, known.readers.map((r) => h("li", { class: "mode-" + r.mode }, [icon("agent"), h("span", { class: "who", text: r.agent }),
        h("span", { class: "how", text: t("side." + r.mode) })])))
      : h("p", { class: "muted", text: t("nobodyReads") }));
    facts.appendChild(h("h2", { class: "pane-title" }, [icon("target"), h("span", { text: t("knows") })]));
    if (!known.lines.length) { facts.appendChild(h("p", { class: "muted", text: t("noFacts") })); return; }
    const nb = st.note.notebook || (known.lines[0].notebooks || [])[0];
    // the sentence is beside it, in the note: the panel says what the note does not (line, kind, state,
    // decisions), and facts that would read the same are one, with all their lines
    facts.appendChild(h("ol", { class: "rd-fact-list" }, groupFacts(known.lines).map((f) => {
      const where = f.lines.length > 3 ? `${f.lines.slice(0, 3).join(", ")}…` : f.lines.join(", ");
      const kind = t("cat." + f.category), status = f.status ? t("status." + f.status) : "";
      // the cards still open about these lines, counted as Decisions shows them (twins once), and the way
      // to see just those (QA-2026-12-09-110)
      const open = openItems(st.note, f.claims).filter((i) => !isPending(i)); // a decision in its undo window is taken (QA-2026-12-09-301)
      return h("li", { class: `fact fact-${f.category}` + (f.items.length ? " item-" + f.items[0].priority : ""), "data-line": String(f.lines[0]), "data-lines": f.lines.join(" ") }, [
        h("button", { type: "button", class: "fact-go", "aria-label": `${t("line")} ${where}: ${[kind, status].filter(Boolean).join(", ")}`,
          on: { click: () => { panel(""); st.line = f.lines[0]; trail(st.note.path, f.lines[0]); if (st.mode === "read") showLine(st.body, f.lines[0], page); } } }, [
          h("span", { class: "fact-line", text: where }), icon(CATEGORY_ICON[f.category] || "note"), h("span", { class: "fact-kind", text: kind }),
          status ? h("span", { class: "fact-status st-" + (f.status || "active"), text: status }) : null,
        ]),
        h("div", { class: "fact-acts" }, [
          open.length ? h("a", { class: "chip-link prio-" + open[0].priority, href: noteDecisionsHref(st.note.path, f.claims), "data-tip": t("decide") },
            [icon(open[0].priority === "blocking" ? "alert" : "diamond"), h("span", { text: t("decide") + (open.length > 1 ? ` · ${open.length}` : "") })]) : null,
          h("a", { class: "chip-link", href: mapHref(f.claims[0], f.notebooks.includes(nb) ? nb : f.notebooks[0]), "data-tip": t("seeOnMap"), "aria-label": t("seeOnMap") }, [icon("map")]),
        ]),
      ]);
    })));
  }

  function highlightFact(from, to) {
    for (const li of facts.querySelectorAll(".fact")) {
      const lines = (li.getAttribute("data-lines") || li.getAttribute("data-line")).split(" ").map(Number);
      li.classList.toggle("lit", lines.some((line) => line >= from && line <= to));
    }
    const lit = facts.querySelector(".fact.lit");
    if (lit) { lit.scrollIntoView({ block: "nearest", behavior: "smooth" }); if (matchMedia("(max-width: 1099px)").matches) panel("facts"); }
  }

  // --- no file yet: start where something waits ------------------------------------------------
  async function welcome() {
    st.note = null; st.path = null;
    if (tree) tree.select(null);
    ctx.trail("leitor", [{ label: t("reader"), icon: "book" }]);
    drawBar();
    clear(facts);
    const box = h("div", { class: "state-box" }, [icon("book", "big"), h("h2", { text: t("noFile") })]);
    page.replaceChildren(box);
    try {
      const { items } = await api.queue();
      const seen = new Map();
      for (const item of items) for (const s of item.sides) if (s.path && !seen.has(s.path)) seen.set(s.path, { line: s.line, priority: item.priority });
      if (!seen.size) return;
      box.appendChild(h("p", { text: t("noFileHint") }));
      box.appendChild(h("div", { class: "starts" }, [...seen].slice(0, 6).map(([path, info]) => h("a", { class: "start prio-" + info.priority, href: readerHref(path, info.line) },
        [icon(info.priority === "blocking" ? "alert" : "file"), h("span", { class: "start-name", text: baseName(path) }), h("span", { class: "start-root", text: path.split("/")[0] })]))));
    } catch (err) { /* the tree is still there */ }
  }

  // "/" goes to the search, as on the Map: only while the Reader is in front and nothing is being typed
  function onKey(ev) {
    if (ev.key !== "/" || ev.ctrlKey || ev.metaKey || ev.altKey || !tree || el.hasAttribute("data-hidden")) return;
    if (/^(INPUT|SELECT|TEXTAREA)$/.test((ev.target && ev.target.tagName) || "") || (ev.target && ev.target.isContentEditable)) return;
    ev.preventDefault();
    if (matchMedia("(max-width: 760px)").matches) panel("tree", true);
    tree.focusSearch();
  }
  document.addEventListener("keydown", onKey);

  // a decision recorded on another screen: the panel counts again what waits on this note (QA-2026-12-09-202)
  async function onDecided() {
    const note = st.note;
    if (!note) return;
    let fresh;
    try { fresh = await api.file(note.path); } catch (err) { return; }
    if (st.note !== note || fresh.sha256 !== note.sha256) return;
    note.facts = fresh.facts;
    drawFacts();
  }
  window.addEventListener("lastro-decided", onDecided);
  const onPending = () => { if (st.note) drawFacts(); };
  window.addEventListener("lastro:pending", onPending);

  // A side panel that is closed is out of the screen: out of the Tab order and of a screen reader too
  // (QA-2026-12-09-308). The facts slide in below 1100 px, the tree below 761; wider, both are columns.
  const narrow = { facts: matchMedia("(max-width: 1099px)"), tree: matchMedia("(max-width: 760px)") };
  // A column folded with its button is out of reach the same way.
  function shut() {
    const open = section.getAttribute("data-panel");
    facts.inert = narrow.facts.matches ? open !== "facts" : !!sides.facts.folded;
    treeSlot.inert = narrow.tree.matches ? open !== "tree" : !!sides.tree.folded;
    for (const name of ["tree", "facts"]) {
      const b = bar.querySelector(".rd-fold-" + name);
      if (b) b.setAttribute("aria-expanded", shown(name) ? "true" : "false");
    }
  }

  // --- the side columns: a grip on the inner edge of each, a fold in the bar, kept per column (F-14) ----------
  function shown(name) {
    const panelName = section.getAttribute("data-panel");
    return narrow[name].matches ? panelName === name : !sides[name].folded;
  }
  function limits(name) {
    const s = SIDES[name], other = name === "tree" ? "facts" : "tree";
    const otherW = narrow[other].matches || sides[other].folded ? 0 : (name === "tree" ? facts : treeSlot).getBoundingClientRect().width;
    return [s.min, Math.min(s.max, section.getBoundingClientRect().width - otherW - NOTE_MIN)];
  }
  function applySides() {
    for (const name of ["tree", "facts"]) {
      const s = SIDES[name], side = sides[name], column = !narrow[name].matches;
      const folded = column && !!side.folded;
      section.toggleAttribute("data-fold-" + name, folded);
      if (folded) section.style.setProperty(s.prop, "0px");
      else if (column && side.w) section.style.setProperty(s.prop, clampWidth(side.w, limits(name)) + "px");
      else section.style.removeProperty(s.prop);
      grips[name].sync();
    }
    shut();
  }
  function fold(name) {
    sides[name] = saveSide("leitor-" + name, { folded: !sides[name].folded });
    const panelEl = name === "tree" ? treeSlot : facts;
    const at = document.activeElement;
    applySides();
    if (sides[name].folded && at && panelEl.contains(at)) page.focus({ preventScroll: true });
  }
  const sides = { tree: readSide("leitor-tree"), facts: readSide("leitor-facts") };
  const grips = {};
  for (const name of ["tree", "facts"]) {
    const s = SIDES[name], panelEl = name === "tree" ? treeSlot : facts;
    grips[name] = createGrip({
      name, dir: s.dir, label: t(name === "tree" ? "gripTree" : "gripFacts"),
      width: () => (sides[name].w ? clampWidth(sides[name].w, limits(name)) : 0) || panelEl.getBoundingClientRect().width || s.first(), // the width asked for, not one caught mid-transition
      limits: () => limits(name),
      set: (px, done) => {
        sides[name].w = px;
        section.style.setProperty(s.prop, px + "px");
        if (done) sides[name] = saveSide("leitor-" + name, { w: px });
      },
      reset: () => { sides[name] = saveSide("leitor-" + name, { w: null }); applySides(); },
    });
    section.appendChild(grips[name].el);
  }
  narrow.facts.addEventListener("change", applySides);
  narrow.tree.addEventListener("change", applySides);
  window.addEventListener("resize", applySides);
  applySides();

  start();
  return {
    update(p) { route(p); },
    // back from another tab: the same file at the same place; a link with another file opens it
    show(p, changedQuery) { if (changedQuery && p.f) route(p); else if (st.path) trail(st.path, st.line); },
    unmount() {
      document.removeEventListener("keydown", onKey); window.removeEventListener("lastro-decided", onDecided); window.removeEventListener("lastro:pending", onPending);
      narrow.facts.removeEventListener("change", applySides); narrow.tree.removeEventListener("change", applySides); window.removeEventListener("resize", applySides);
    },
  };
}
