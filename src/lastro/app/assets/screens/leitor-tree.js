// The reader's file tree: notebooks first, then the global notebook, then the agents' memories.
// Folders open on demand; the search filters by name across everything.

import { clear, h, icon, readerHref } from "../dom.js";
import { t } from "../i18n.js";

function nest(files) {
  const rootDir = { dirs: new Map(), files: [] };
  for (const rel of files) {
    const parts = rel.split("/");
    let dir = rootDir;
    for (const part of parts.slice(0, -1)) {
      if (!dir.dirs.has(part)) dir.dirs.set(part, { dirs: new Map(), files: [] });
      dir = dir.dirs.get(part);
    }
    dir.files.push(rel);
  }
  return rootDir;
}

function norm(s) {
  return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
}

export function createTree(roots, onPick) {
  const open = new Set();
  let current = null;
  let query = "";
  // it searches the names of the notes (the tree holds no text): the field says so
  const input = h("input", { type: "search", class: "tree-q", name: "q", placeholder: t("searchByName"), "aria-label": t("searchByName"), autocomplete: "off", spellcheck: "false" });
  const list = h("div", { class: "rd-tree-list scroll", role: "tree" });
  const el = h("div", { class: "tree-box" }, [h("label", { class: "rd-tree-search" }, [icon("search"), input]), list]);
  let timer = 0;
  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { query = norm(input.value.trim()); draw(); }, 100); });
  function clearSearch() { input.value = ""; query = ""; draw(); input.focus(); }

  function fileRow(root, rel, depth) {
    const name = rel.split("/").pop();
    const path = `${root}/${rel}`;
    const a = h("a", { class: "tree-file" + (path === current ? " on" : ""), href: readerHref(path), role: "treeitem", style: { "--d": String(depth) },
      "data-tip": path, on: { click: () => onPick && onPick(path) } }, [icon("file"), h("span", { text: name })]);
    if (path === current) a.setAttribute("aria-current", "page");
    return a;
  }

  function dirRows(root, key, label, dir, depth, out) {
    const isOpen = open.has(key) || !!query;
    out.push(h("button", { type: "button", class: "tree-dir", "aria-expanded": isOpen ? "true" : "false", style: { "--d": String(depth) },
      on: { click: () => { if (open.has(key)) open.delete(key); else open.add(key); draw(); } } },
    [icon(isOpen ? "chevron-down" : "chevron-right", "chev"), icon("folder"), h("span", { text: label })]));
    if (!isOpen) return;
    for (const [name, sub] of [...dir.dirs].sort((a, b) => a[0].localeCompare(b[0]))) dirRows(root, `${key}/${name}`, name, sub, depth + 1, out);
    for (const rel of dir.files) out.push(fileRow(root, rel, depth + 1));
  }

  function draw() {
    clear(list);
    if (query && !roots.some((r) => r.files.some((f) => norm(`${r.root}/${f}`).includes(query)))) {
      list.appendChild(h("div", { class: "tree-none" }, [h("p", { class: "muted", text: t("searchNone") }),
        h("button", { type: "button", class: "opt", on: { click: clearSearch } }, [icon("x"), h("span", { text: t("clearSearch") })])]));
      return;
    }
    for (const r of roots) {
      const files = query ? r.files.filter((f) => norm(`${r.root}/${f}`).includes(query)) : r.files;
      if (query && !files.length) continue;
      const tree = nest(files);
      const key = r.root;
      const isOpen = open.has(key) || !!query;
      list.appendChild(h("button", { type: "button", class: "tree-root", "aria-expanded": isOpen ? "true" : "false",
        on: { click: () => { if (open.has(key)) open.delete(key); else open.add(key); draw(); } } },
      [icon(isOpen ? "chevron-down" : "chevron-right", "chev"), icon(r.kind === "memory" ? "brain" : r.root === "global" ? "globe" : "book"),
        h("span", { class: "tree-root-name", text: r.root }), h("span", { class: "n", text: String(files.length) })]));
      if (!isOpen) continue;
      const rows = [];
      for (const [name, sub] of [...tree.dirs].sort((a, b) => a[0].localeCompare(b[0]))) dirRows(r.root, `${key}/${name}`, name, sub, 1, rows);
      for (const rel of tree.files) rows.push(fileRow(r.root, rel, 1));
      rows.forEach((row) => list.appendChild(row));
    }
  }

  function select(path) {
    current = path;
    if (path) {
      const parts = path.split("/");
      for (let k = 1; k < parts.length; k++) open.add(parts.slice(0, k).join("/"));
    }
    draw();
    const on = list.querySelector(".tree-file.on");
    if (on) on.scrollIntoView({ block: "nearest" });
  }

  if (roots.length) open.add(roots[0].root);
  draw();
  // open one notebook (or memory) in the tree and bring it into view
  function reveal(root) {
    open.add(root);
    draw();
    const head = [...list.querySelectorAll(".tree-root")].find((b) => b.querySelector(".tree-root-name").textContent === root);
    if (head) { head.scrollIntoView({ block: "start", behavior: "smooth" }); head.focus({ preventScroll: true }); }
  }

  return { el, select, reveal, focusSearch: () => { input.focus(); input.select(); } };
}
