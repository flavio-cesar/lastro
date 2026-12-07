// Reader: the notes as they read, the line a decision points at lit up, an edit checked as a diff
// before it is written, and beside it what Lastro knows about each line.

import { api } from "../api.js";
import { diffLines, changedCount, hunks } from "../diff.js";
import { CATEGORY_ICON, baseName, clear, decisionHref, h, icon, iconButton, mapHref, readerHref } from "../dom.js";
import { t } from "../i18n.js";
import { problem } from "./decisoes.js";
import { createTree } from "./leitor-tree.js";
import { renderNote, showLine } from "./note-view.js";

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

  function panel(name) { section.setAttribute("data-panel", section.getAttribute("data-panel") === name ? "" : name); }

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
      page.replaceChildren(problem(err));
      clear(facts);
    }
  }

  function trail(path, line) {
    const parts = path.split("/");
    const steps = [{ label: t("reader"), icon: "book", href: "#/leitor" }, { label: parts[0], icon: parts[0] === "global" ? "globe" : "book" }];
    if (parts.length > 2) steps.push({ label: parts.slice(1, -1).join(" / "), icon: "folder" });
    steps.push({ label: parts[parts.length - 1] + (line ? ` · ${t("line")} ${line}` : ""), icon: "file" });
    ctx.trail(steps);
  }

  // --- the bar ----------------------------------------------------------------------------
  function drawBar() {
    clear(bar);
    bar.appendChild(iconButton(t("files"), "sidebar", { class: "ib rd-only-small", on: { click: () => panel("tree") } }));
    const note = st.note;
    bar.appendChild(h("p", { class: "rd-name" }, note ? [icon(note.kind === "memory" ? "brain" : "file"), h("span", { text: baseName(note.path) }),
      note.writable ? null : h("span", { class: "rd-lock", title: t("notWritable") }, [icon("lock")])] : []));
    if (note) {
      const seg = h("div", { class: "seg", role: "group" });
      const modeBtn = (mode, label, iconName, disabled) => h("button", { type: "button", "aria-pressed": st.mode !== "read" === (mode === "edit") ? "true" : "false",
        disabled, title: disabled ? t("notWritable") : null, on: { click: () => setMode(mode) } }, [icon(iconName), h("span", { class: "lbl", text: label })]);
      seg.append(modeBtn("read", t("read"), "eye"), modeBtn("edit", t("edit"), "pencil", !note.writable));
      bar.appendChild(seg);
      if (st.mode === "edit") {
        const n = changedCount(diffLines(note.text, st.draft));
        bar.appendChild(h("span", { class: "rd-changes", text: n ? t("changed", n) : t("unchanged") }));
        bar.appendChild(h("button", { type: "button", class: "opt primary", disabled: !n, on: { click: () => setMode("review") } },
          [icon("save"), h("span", { class: "lbl", text: t("save") })]));
      }
      if (st.mode === "review") {
        bar.appendChild(h("button", { type: "button", class: "opt", on: { click: () => setMode("edit") } }, [icon("arrow-left"), h("span", { class: "lbl", text: t("back") })]));
        bar.appendChild(h("button", { type: "button", class: "opt primary", on: { click: write } }, [icon("check"), h("span", { class: "lbl", text: t("write") })]));
      }
    }
    bar.appendChild(iconButton(t("knows"), "info", { class: "ib rd-only-mid", on: { click: () => panel("facts") } }));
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
    const area = h("textarea", { class: "rd-edit", spellcheck: "false", "aria-label": t("edit") });
    area.value = st.draft;
    area.addEventListener("input", () => { st.draft = area.value; drawBar(); area.focus(); });
    page.replaceChildren(area);
    if (st.line) {
      const before = st.draft.split("\n").slice(0, st.line - 1).join("\n").length + (st.line > 1 ? 1 : 0);
      area.setSelectionRange(before, before);
      area.scrollTop = Math.max(0, (st.line - 6) * 22);
    }
    area.focus({ preventScroll: true });
  }

  function drawReview() {
    const ops = hunks(diffLines(st.note.text, st.draft));
    const rows = ops.map((o) => o.op === "gap"
      ? h("div", { class: "df gap", text: "⋯" })
      : h("div", { class: "df " + o.op }, [h("span", { class: "df-n", text: String(o.op === "add" ? o.b : o.a) }),
        h("span", { class: "df-s", "aria-hidden": "true", text: o.op === "add" ? "+" : o.op === "del" ? "−" : " " }), h("span", { class: "df-t", text: o.text || " " })]));
    page.replaceChildren(h("div", { class: "rd-diff" }, rows));
  }

  async function write() {
    const note = st.note;
    try {
      const saved = await api.save(note.path, st.draft, note.sha256);
      ctx.toast(saved.changed ? t("saved") : t("unchanged"), { icon: "save" });
      const fresh = await api.file(note.path);
      st.note = fresh; st.mode = "read";
      drawBar(); drawRead(); drawFacts();
    } catch (err) {
      const conflict = err.status === 409;
      page.prepend(h("div", { class: "rd-alert" }, [icon("alert"), h("span", { text: conflict ? t("conflictDisk") : err.message }),
        conflict ? h("button", { type: "button", class: "opt", on: { click: () => { st.draft = ""; st.note = null; open(note.path, st.line); } } },
          [icon("undo"), h("span", { text: t("reload") })]) : null]));
    }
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
    facts.appendChild(h("ol", { class: "rd-fact-list" }, known.lines.map((f) => h("li", { class: `fact fact-${f.category}` + (f.items.length ? " item-" + f.items[0].priority : ""), "data-line": String(f.line) }, [
      h("button", { type: "button", class: "fact-go", on: { click: () => { panel(""); st.line = f.line; trail(st.note.path, f.line); if (st.mode === "read") showLine(st.body, f.line, page); } } }, [
        h("span", { class: "fact-line", text: String(f.line) }), icon(CATEGORY_ICON[f.category] || "note"), h("span", { class: "fact-text", text: f.text }),
      ]),
      h("div", { class: "fact-acts" }, [
        h("span", { class: "fact-status st-" + (f.status || "active"), text: f.status ? t("status." + f.status) : "" }),
        f.items.length ? h("a", { class: "chip-link prio-" + f.items[0].priority, href: decisionHref(f.items[0].id), title: t("decide") },
          [icon(f.items[0].priority === "blocking" ? "alert" : "diamond"), h("span", { text: t("decide") + (f.items.length > 1 ? ` · ${f.items.length}` : "") })]) : null,
        h("a", { class: "chip-link", href: mapHref(f.claim, (f.notebooks || []).includes(nb) ? nb : (f.notebooks || [])[0]), title: t("seeOnMap") }, [icon("map")]),
      ]),
    ]))));
  }

  function highlightFact(from, to) {
    for (const li of facts.querySelectorAll(".fact")) {
      const line = +li.getAttribute("data-line");
      li.classList.toggle("lit", line >= from && line <= to);
    }
    const lit = facts.querySelector(".fact.lit");
    if (lit) { lit.scrollIntoView({ block: "nearest", behavior: "smooth" }); if (matchMedia("(max-width: 1099px)").matches) panel("facts"); }
  }

  // --- no file yet: start where something waits ------------------------------------------------
  async function welcome() {
    st.note = null; st.path = null;
    if (tree) tree.select(null);
    ctx.trail([{ label: t("reader"), icon: "book" }]);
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

  start();
  return {
    update(p) { route(p); },
    leave() { return !dirty() || confirm(t("leave")); },
    unmount() {},
  };
}
