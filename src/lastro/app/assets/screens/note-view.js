// One note, rendered: Markdown with each block tied to its lines, the lines Lastro knows marked in
// the margin, and the asked line lit up. The reader and the map's drawer both use it.
// Also the small rules both share: what a margin bar means, the facts of a note gathered so none
// repeats, the open items of a note, whether two sentences say the same, and file errors in words.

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

// What the colour of a margin bar says: the kind of each fact on the block and its state, and the
// item waiting on it ("Rule in force · Conflict (blocking)").
export function barTip(facts) {
  const parts = [];
  for (const f of facts) {
    const said = [t("cat." + (f.category || "rule")), f.status ? t("status." + f.status) : null].filter(Boolean).join(" ");
    if (!parts.includes(said)) parts.push(said);
  }
  const item = facts.flatMap((f) => f.items || [])[0];
  if (item) parts.push(`${t("kinds." + item.kind)} (${t("prio." + item.priority).toLowerCase()})`);
  return parts.join(" · ");
}

export function renderNote(el, note, opts) {
  const o = opts || {};
  const blocks = parse(note.text);
  const body = document.createElement("div");
  body.className = "md";
  body.appendChild(render(blocks, document, { frontmatterLabel: t("frontmatter"), ...linkResolvers(note, o.roots) }));
  el.replaceChildren(body);
  const facts = (note.facts && note.facts.lines) || [];
  const onBlock = new Map();
  for (const fact of facts) {
    const block = blockAt(body, fact.line);
    if (!block) continue;
    block.classList.add("has-fact", "fact-" + (fact.category || "rule"));
    if (fact.items && fact.items.length && !block.classList.contains("has-item")) block.classList.add("has-item", "item-" + fact.items[0].priority);
    if (!onBlock.has(block)) onBlock.set(block, []);
    onBlock.get(block).push(fact);
  }
  // the bar of a line says what its colour means: the brand's tooltip on the pointer, the same words for a
  // screen reader, read after the line (QA-2026-12-09-031)
  for (const [block, list] of onBlock) {
    const said = barTip(list);
    const bar = document.createElement("span");
    bar.className = "fact-bar";
    bar.setAttribute("role", "img");
    bar.setAttribute("aria-label", said);
    bar.setAttribute("data-tip", said);
    block.appendChild(bar);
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

const words = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, " ").trim().split(" ").filter(Boolean);

// Two sentences that say the same (one held in the other, or nearly all their words shared).
export function sameSentence(a, b) {
  const x = new Set(words(a)), y = new Set(words(b));
  const small = Math.min(x.size, y.size);
  if (small < 3) return false;
  let shared = 0;
  for (const w of x) if (y.has(w)) shared++;
  return shared / small >= 0.8;
}

// The facts of a note as the Reader's panel shows them: the line, the kind, the state, the decisions.
// The text is beside it already, so it is not repeated; facts that would look the same (the same
// sentence on several lines, or the same kind and state on the same line) become one, with every line.
export function groupFacts(lines) {
  const merged = [];
  const join = (into, f) => {
    for (const n of f.lines) if (!into.lines.includes(n)) into.lines.push(n);
    into.lines.sort((p, q) => p - q);
    if (f.lineEnd > into.lineEnd) into.lineEnd = f.lineEnd;
    for (const c of f.claims) if (!into.claims.includes(c)) into.claims.push(c);
    for (const i of f.items) if (!into.items.some((k) => k.id === i.id)) into.items.push(i);
    for (const nb of f.notebooks) if (!into.notebooks.includes(nb)) into.notebooks.push(nb);
  };
  const pass = (list, keyOf) => {
    const out = [], byKey = new Map();
    for (const f of list) {
      const k = keyOf(f);
      if (byKey.has(k)) join(byKey.get(k), f);
      else { const copy = { ...f, lines: [...f.lines], claims: [...f.claims], items: [...f.items], notebooks: [...f.notebooks] }; byKey.set(k, copy); out.push(copy); }
    }
    return out;
  };
  for (const f of lines || []) merged.push({ lines: [f.line], lineEnd: f.line_end || f.line, category: f.category || "rule", status: f.status || null,
    text: f.text || "", claims: [f.claim], items: [...(f.items || [])], notebooks: [...(f.notebooks || [])] });
  const look = (f) => `${f.category}|${f.status}`;
  const sameText = pass(merged, (f) => `${look(f)}|${words(f.text).join(" ")}`);
  const sameLine = pass(sameText, (f) => `${look(f)}|${f.lines.join(",")}`);
  const rank = { blocking: 0, important: 1, can_wait: 2 };
  for (const f of sameLine) f.items.sort((p, q) => (rank[p.priority] ?? 9) - (rank[q.priority] ?? 9));
  return sameLine;
}

// The items still waiting about a note, from what the server read with it (only open or deferred
// ones come): those about the claim (or claims) when given and the note has it, else all of the note's.
export function openItems(note, claim) {
  const lines = (note && note.facts && note.facts.lines) || [];
  const claims = new Set([].concat(claim || []).filter(Boolean));
  const about = claims.size && lines.some((f) => claims.has(f.claim)) ? lines.filter((f) => claims.has(f.claim)) : lines;
  const seen = new Map();
  // one per card: twins (the same case left by several detectors) are decided together
  for (const f of about) for (const i of f.items || []) { const card = i.card || i.id; if (!seen.has(card)) seen.set(card, { ...i, id: card }); }
  const rank = { blocking: 0, important: 1, can_wait: 2 };
  return [...seen.values()].sort((p, q) => (rank[p.priority] ?? 9) - (rank[q.priority] ?? 9));
}

// A file the server could not give, said in the app's language (the server's title is a fixed code).
const FILE_ERRORS = {
  "no such file": "fileErr.gone", "unknown notebook": "fileErr.notebook", "outside the notebook": "fileErr.outside",
  excluded: "fileErr.excluded", "not a note": "fileErr.notNote", "too large": "fileErr.large", "not UTF-8": "fileErr.encoding",
  "bad path": "fileErr.path", "read only": "fileErr.readOnly", "not a notebook file": "notWritable",
};
export function fileProblem(err) {
  const key = err && err.status ? FILE_ERRORS[err.title] : null;
  if (!key) return err;
  const said = new Error(t(key));
  said.status = err.status;
  said.title = err.title;
  return said;
}
