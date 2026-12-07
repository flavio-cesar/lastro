// One note, rendered: Markdown with each block tied to its lines, the lines Lastro knows marked in
// the margin, and the asked line lit up. The reader and the map's drawer both use it.

import { blockAt, parse, render } from "../markdown.js";
import { readerHref } from "../dom.js";
import { t } from "../i18n.js";

// [[name]] and relative links point at notes of the same workspace when the tree knows them.
export function linkResolvers(note, roots) {
  const byBase = new Map();
  for (const r of roots || []) for (const f of r.files) {
    const base = f.split("/").pop().replace(/\.md$/i, "").toLowerCase();
    if (!byBase.has(base)) byBase.set(base, `${r.root}/${f}`);
  }
  const folder = note.path.split("/").slice(0, -1);
  return {
    resolveWiki(target) {
      const key = target.split("/").pop().replace(/\.md$/i, "").toLowerCase();
      return byBase.has(key) ? readerHref(byBase.get(key)) : null;
    },
    resolveLink(href) {
      if (/^[a-z][a-z0-9+.-]*:/i.test(href) || href.startsWith("#") || !/\.md(#.*)?$/i.test(href)) return null;
      const parts = [...folder];
      for (const bit of href.replace(/#.*$/, "").split("/")) {
        if (bit === "..") { if (parts.length > 1) parts.pop(); else return null; }
        else if (bit && bit !== ".") parts.push(decodeURIComponent(bit));
      }
      return readerHref(parts.join("/"));
    },
  };
}

export function renderNote(el, note, opts) {
  const o = opts || {};
  const blocks = parse(note.text);
  const body = document.createElement("div");
  body.className = "md";
  body.appendChild(render(blocks, document, { frontmatterLabel: t("frontmatter"), ...linkResolvers(note, o.roots) }));
  el.replaceChildren(body);
  const facts = (note.facts && note.facts.lines) || [];
  for (const fact of facts) {
    const block = blockAt(body, fact.line);
    if (!block) continue;
    block.classList.add("has-fact", "fact-" + (fact.category || "rule"));
    if (fact.items && fact.items.length) block.classList.add("has-item", "item-" + fact.items[0].priority);
  }
  return body;
}

// Scroll to a line and light it; the light settles after a moment, a faint mark stays.
export function showLine(body, line, scroller) {
  for (const old of body.querySelectorAll(".is-target")) old.classList.remove("is-target");
  if (!line) return null;
  const block = blockAt(body, line);
  if (!block) return null;
  block.classList.add("is-target");
  const box = scroller || body.parentElement;
  const top = block.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop;
  box.scrollTo({ top: Math.max(0, top - box.clientHeight * 0.3), behavior: "smooth" });
  return block;
}
