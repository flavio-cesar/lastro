// A small, safe Markdown renderer for notes.
//
// parse(text) -> blocks, each with the lines it came from (line, end: 1-based, inclusive).
// render(blocks, doc, opts) -> a DocumentFragment built with createElement and text nodes only.
// Nothing from a note is ever parsed as HTML: a <script> in a note shows up as the text "<script>".
//
// Covers what notes use: front matter (folded), ATX headings, paragraphs, emphasis, inline code,
// fenced code, block quotes and Obsidian callouts (> [!note]), lists (nested, ordered, task boxes),
// tables, rules, links ([t](url), <url>, [[wiki|alias]]), images (as their alt text), #tags.

const FENCE = /^(\s{0,3})(`{3,}|~{3,})\s*([\w+-]*)/;
const HEADING = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/;
const RULE = /^\s{0,3}([-*_])(\s*\1){2,}\s*$/;
const ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const TASK = /^\[([ xX])\]\s+(.*)$/;
const TABLE_SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
const CALLOUT = /^\[!([\w-]+)\]([+-]?)\s*(.*)$/;

export function parse(text) {
  const lines = String(text ?? "").replace(/\r\n?/g, "\n").split("\n");
  const blocks = [];
  let i = 0;
  if (lines[0] === "---") {
    const close = lines.indexOf("---", 1);
    if (close > 0) {
      const pairs = lines.slice(1, close).map((l) => {
        const at = l.indexOf(":");
        return at > 0 ? [l.slice(0, at).trim(), l.slice(at + 1).trim()] : ["", l.trim()];
      }).filter((p) => p[0] || p[1]);
      blocks.push({ type: "frontmatter", line: 1, end: close + 1, pairs });
      i = close + 1;
    }
  }
  blocks.push(...parseBlocks(lines, i, lines.length, 0));
  return blocks;
}

function parseBlocks(lines, from, to, offset) {
  const out = [];
  let i = from;
  const lineNo = (k) => k + 1 + offset;
  while (i < to) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    let m;
    if ((m = FENCE.exec(line))) {
      const marker = m[2];
      let j = i + 1;
      while (j < to && !lines[j].trim().startsWith(marker)) j++;
      out.push({ type: "code", lang: m[3] || "", text: lines.slice(i + 1, j).join("\n"), line: lineNo(i), end: lineNo(Math.min(j, to - 1)) });
      i = j + 1;
      continue;
    }
    if ((m = HEADING.exec(line))) {
      out.push({ type: "heading", level: m[1].length, inline: inline(m[2]), line: lineNo(i), end: lineNo(i) });
      i++;
      continue;
    }
    if (RULE.test(line)) {
      out.push({ type: "rule", line: lineNo(i), end: lineNo(i) });
      i++;
      continue;
    }
    if (/^\s{0,3}>/.test(line)) {
      let j = i;
      const inner = [];
      while (j < to && /^\s{0,3}>/.test(lines[j])) { inner.push(lines[j].replace(/^\s{0,3}>\s?/, "")); j++; }
      const call = CALLOUT.exec(inner[0] || "");
      const body = call ? inner.slice(1) : inner;
      const kids = parseBlocks(body, 0, body.length, i + (call ? 1 : 0) + offset);
      out.push(call
        ? { type: "callout", kind: call[1].toLowerCase(), title: inline(call[3] || call[1]), blocks: kids, line: lineNo(i), end: lineNo(j - 1) }
        : { type: "quote", blocks: kids, line: lineNo(i), end: lineNo(j - 1) });
      i = j;
      continue;
    }
    if (line.includes("|") && i + 1 < to && TABLE_SEP.test(lines[i + 1])) {
      const head = cells(line);
      const align = cells(lines[i + 1]).map((c) => (c.startsWith(":") && c.endsWith(":") ? "center" : c.endsWith(":") ? "right" : ""));
      const rows = [];
      let j = i + 2;
      while (j < to && lines[j].includes("|") && lines[j].trim()) { rows.push({ cells: cells(lines[j]).map(inline), line: lineNo(j) }); j++; }
      out.push({ type: "table", head: head.map(inline), align, rows, line: lineNo(i), end: lineNo(j - 1) });
      i = j;
      continue;
    }
    if (ITEM.test(line)) {
      const [list, next] = parseList(lines, i, to, offset);
      out.push(list);
      i = next;
      continue;
    }
    let j = i + 1;
    while (j < to && lines[j].trim() && !startsBlock(lines, j, to)) j++;
    out.push({ type: "paragraph", inline: inline(lines.slice(i, j).map((l) => l.trim()).join("\n")), line: lineNo(i), end: lineNo(j - 1) });
    i = j;
  }
  return out;
}

function startsBlock(lines, j, to) {
  const l = lines[j];
  return FENCE.test(l) || HEADING.test(l) || RULE.test(l) || /^\s{0,3}>/.test(l) || ITEM.test(l)
    || (l.includes("|") && j + 1 < to && TABLE_SEP.test(lines[j + 1]));
}

function cells(row) {
  let s = row.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
  return s.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
}

function parseList(lines, from, to, offset) {
  const first = ITEM.exec(lines[from]);
  const indent = first[1].length;
  const ordered = /\d/.test(first[2]);
  const list = { type: "list", ordered, start: ordered ? parseInt(first[2], 10) : 1, items: [], line: from + 1 + offset, end: from + 1 + offset };
  let i = from;
  while (i < to) {
    const m = ITEM.exec(lines[i]);
    if (!m || m[1].length !== indent) break;
    let text = m[3];
    let task = null;
    const box = TASK.exec(text);
    if (box) { task = box[1] !== " "; text = box[2]; }
    const item = { inline: inline(text), task, line: i + 1 + offset, end: i + 1 + offset, children: [] };
    let j = i + 1;
    const body = [];
    while (j < to) {
      const l = lines[j];
      if (!l.trim()) { if (j + 1 < to && (lines[j + 1].match(/^\s*/)[0].length > indent)) { body.push(l); j++; continue; } break; }
      const sub = ITEM.exec(l);
      if (sub && sub[1].length <= indent) break;
      if (!sub && l.match(/^\s*/)[0].length <= indent) { item.inline = inline(text += "\n" + l.trim()); item.end = j + 1 + offset; j++; continue; }
      body.push(l);
      j++;
    }
    if (body.length) {
      const pad = Math.min(...body.filter((l) => l.trim()).map((l) => l.match(/^\s*/)[0].length));
      item.children = parseBlocks(body.map((l) => l.slice(pad)), 0, body.length, i + 1 + offset);
      item.end = j + offset;
    }
    list.items.push(item);
    list.end = item.end;
    i = j;
  }
  return [list, i];
}

// --- inline ------------------------------------------------------------------------

const INLINE = /(`+)([\s\S]*?[^`])\1(?!`)|!\[([^\]]*)\]\(([^)\s]*)[^)]*\)|\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]|\[([^\]]+)\]\(([^)\s]+)(?:\s+"[^"]*")?\)|<(https?:\/\/[^>\s]+)>|(\*\*|__)(?=\S)([\s\S]*?\S)\10|(\*|_)(?=\S)([\s\S]*?\S)\12(?![\w*])|~~(?=\S)([\s\S]*?\S)~~|(^|[\s(])#([\p{L}][\p{L}\p{N}_/-]*)|\n/u;

export function inline(text) {
  const out = [];
  let rest = String(text ?? "");
  while (rest) {
    const m = INLINE.exec(rest);
    if (!m) { out.push({ t: "text", v: rest }); break; }
    let start = m.index;
    if (m[15] !== undefined) start += m[15].length; // a #tag keeps the space before it
    if (start > 0) out.push({ t: "text", v: rest.slice(0, start) });
    if (m[1]) out.push({ t: "code", v: m[2] });
    else if (m[4] !== undefined) out.push({ t: "img", alt: m[3], src: m[4] });
    else if (m[5]) out.push({ t: "wiki", target: m[5].trim(), label: (m[6] || m[5]).trim() });
    else if (m[7]) out.push({ t: "link", href: m[8], c: inline(m[7]) });
    else if (m[9]) out.push({ t: "link", href: m[9], c: [{ t: "text", v: m[9] }] });
    else if (m[10]) out.push({ t: "strong", c: inline(m[11]) });
    else if (m[12]) out.push({ t: "em", c: inline(m[13]) });
    else if (m[14] !== undefined) out.push({ t: "del", c: inline(m[14]) });
    else if (m[16]) out.push({ t: "tag", v: m[16] });
    else out.push({ t: "br" });
    rest = rest.slice(m.index + m[0].length);
  }
  return out;
}

// --- render ------------------------------------------------------------------------

const SAFE_URL = /^(https?:|mailto:)/i;

export function render(blocks, doc, opts) {
  const d = doc || globalThis.document;
  const o = opts || {};
  const frag = d.createDocumentFragment();
  for (const block of blocks) frag.appendChild(renderBlock(block, d, o));
  return frag;
}

function el(d, tag, cls, line, end) {
  const e = d.createElement(tag);
  if (cls) e.setAttribute("class", cls);
  if (line) { e.setAttribute("data-line", String(line)); e.setAttribute("data-end", String(end || line)); }
  return e;
}

function renderBlock(b, d, o) {
  switch (b.type) {
    case "frontmatter": {
      const box = el(d, "details", "md-front", b.line, b.end);
      const sum = d.createElement("summary");
      sum.appendChild(d.createTextNode(o.frontmatterLabel || "Properties"));
      box.appendChild(sum);
      const dl = d.createElement("dl");
      for (const [k, v] of b.pairs) {
        const dt = d.createElement("dt"); dt.appendChild(d.createTextNode(k)); dl.appendChild(dt);
        const dd = d.createElement("dd"); dd.appendChild(d.createTextNode(v)); dl.appendChild(dd);
      }
      box.appendChild(dl);
      return box;
    }
    case "heading": return fill(d, el(d, "h" + b.level, "md-h", b.line, b.end), b.inline, o);
    case "paragraph": return fill(d, el(d, "p", "md-p", b.line, b.end), b.inline, o);
    case "rule": return el(d, "hr", "md-hr", b.line, b.end);
    case "code": {
      const pre = el(d, "pre", "md-code", b.line, b.end);
      const code = d.createElement("code");
      if (b.lang) code.setAttribute("data-lang", b.lang);
      code.appendChild(d.createTextNode(b.text));
      pre.appendChild(code);
      return pre;
    }
    case "quote": case "callout": {
      const box = el(d, b.type === "quote" ? "blockquote" : "aside", b.type === "quote" ? "md-quote" : "md-callout", b.line, b.end);
      if (b.type === "callout") {
        box.setAttribute("data-kind", b.kind.replace(/[^a-z-]/g, ""));
        box.appendChild(fill(d, el(d, "p", "md-callout-title"), b.title, o));
      }
      for (const kid of b.blocks) box.appendChild(renderBlock(kid, d, o));
      return box;
    }
    case "list": {
      const list = el(d, b.ordered ? "ol" : "ul", "md-list", b.line, b.end);
      if (b.ordered && b.start !== 1) list.setAttribute("start", String(b.start));
      for (const item of b.items) {
        const li = el(d, "li", item.task === null ? "" : "md-task", item.line, item.end);
        if (item.task !== null) {
          const box = d.createElement("input");
          box.setAttribute("type", "checkbox");
          box.setAttribute("disabled", "");
          if (item.task) box.setAttribute("checked", "");
          box.setAttribute("name", "task-" + item.line); // a field without id or name warns in the console
          li.appendChild(box);
        }
        fill(d, li, item.inline, o);
        for (const kid of item.children) li.appendChild(renderBlock(kid, d, o));
        list.appendChild(li);
      }
      return list;
    }
    case "table": {
      const wrap = el(d, "div", "md-table", b.line, b.end);
      const table = d.createElement("table");
      const thead = d.createElement("thead");
      const hr = el(d, "tr", "", b.line, b.line);
      b.head.forEach((c, k) => { const th = d.createElement("th"); if (b.align[k]) th.setAttribute("data-align", b.align[k]); hr.appendChild(fill(d, th, c, o)); });
      thead.appendChild(hr);
      table.appendChild(thead);
      const tbody = d.createElement("tbody");
      for (const row of b.rows) {
        const tr = el(d, "tr", "", row.line, row.line);
        row.cells.forEach((c, k) => { const td = d.createElement("td"); if (b.align[k]) td.setAttribute("data-align", b.align[k]); tr.appendChild(fill(d, td, c, o)); });
        tbody.appendChild(tr);
      }
      table.appendChild(tbody);
      wrap.appendChild(table);
      return wrap;
    }
    default: return d.createTextNode("");
  }
}

function fill(d, parent, nodes, o) {
  for (const n of nodes) parent.appendChild(renderInline(n, d, o));
  return parent;
}

function renderInline(n, d, o) {
  switch (n.t) {
    case "text": return d.createTextNode(n.v);
    case "br": return d.createElement("br");
    case "code": { const c = d.createElement("code"); c.appendChild(d.createTextNode(n.v)); return c; }
    case "strong": case "em": case "del": return fill(d, d.createElement(n.t === "del" ? "s" : n.t), n.c, o);
    case "tag": { const s = el(d, "span", "md-tag"); s.appendChild(d.createTextNode("#" + n.v)); return s; }
    case "img": { const s = el(d, "span", "md-img"); s.appendChild(d.createTextNode(n.alt || n.src)); return s; }
    case "wiki": {
      const href = o.resolveWiki ? o.resolveWiki(n.target) : null;
      const a = el(d, href ? "a" : "span", "md-wiki");
      if (href) a.setAttribute("href", href);
      a.appendChild(d.createTextNode(n.label));
      return a;
    }
    case "link": {
      const internal = o.resolveLink ? o.resolveLink(n.href) : null;
      const safe = internal || (SAFE_URL.test(n.href) ? n.href : null);
      const a = el(d, safe ? "a" : "span", "md-link");
      if (safe) {
        a.setAttribute("href", safe);
        if (!internal) { a.setAttribute("target", "_blank"); a.setAttribute("rel", "noopener noreferrer"); }
      }
      return fill(d, a, n.c, o);
    }
    default: return d.createTextNode("");
  }
}

// The block element that holds a line, for scrolling to it and lighting it up.
export function blockAt(root, line) {
  let best = null;
  for (const e of root.querySelectorAll("[data-line]")) {
    const a = +e.getAttribute("data-line"), b = +e.getAttribute("data-end");
    if (a <= line && line <= b && (!best || b - a <= +best.getAttribute("data-end") - +best.getAttribute("data-line"))) best = e;
  }
  return best;
}
