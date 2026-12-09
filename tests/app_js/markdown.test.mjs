// The app's Markdown renderer, run by Node with a tiny fake DOM (tests/test_app_markdown.py calls this).
// The fake DOM throws on innerHTML/outerHTML/insertAdjacentHTML: the renderer must build nodes, never parse HTML.

import assert from "node:assert/strict";
import { parse, render, inline } from "../../src/lastro/app/assets/markdown.js";

const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" };
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ESC[c]);

class Text { constructor(v) { this.v = v; } html() { return esc(this.v); } }
class Frag {
  constructor() { this.kids = []; }
  appendChild(k) { this.kids.push(k); return k; }
  html() { return this.kids.map((k) => k.html()).join(""); }
}
class El extends Frag {
  constructor(tag) { super(); this.tag = tag; this.attrs = new Map(); }
  setAttribute(k, v) {
    if (/^on/i.test(k)) throw new Error("event handler attribute " + k);
    this.attrs.set(k, String(v));
  }
  getAttribute(k) { return this.attrs.get(k) ?? null; }
  set innerHTML(_) { throw new Error("innerHTML used"); }
  set outerHTML(_) { throw new Error("outerHTML used"); }
  insertAdjacentHTML() { throw new Error("insertAdjacentHTML used"); }
  html() {
    const a = [...this.attrs].map(([k, v]) => ` ${k}="${esc(v)}"`).join("");
    return `<${this.tag}${a}>${super.html()}</${this.tag}>`;
  }
}
const doc = {
  createElement: (t) => new El(t),
  createTextNode: (v) => new Text(v),
  createDocumentFragment: () => new Frag(),
};
const html = (md, opts) => render(parse(md), doc, opts).html();

const tests = {
  "headings, emphasis, code and lines"() {
    const blocks = parse("# Title\n\nSome **bold** and *it* and `x < y`.\n\n## Two");
    assert.equal(blocks[0].type, "heading");
    assert.equal(blocks[0].line, 1);
    assert.equal(blocks[1].line, 3);
    assert.equal(blocks[2].line, 5);
    const out = html("# Title\n\nSome **bold** and *it* and `x < y`.");
    assert.match(out, /<h1 class="md-h" data-line="1" data-end="1">Title<\/h1>/);
    assert.match(out, /<strong>bold<\/strong>/);
    assert.match(out, /<em>it<\/em>/);
    assert.match(out, /<code>x &lt; y<\/code>/);
  },
  "a script in a note comes out as text"() {
    const out = html('<script>alert("x")</script>\n\nHi <img src=x onerror=alert(1)> **<b>bold</b>**');
    assert.ok(!out.includes("<script"), out);
    assert.ok(!out.includes("<img"), out);
    assert.ok(!out.includes("<b>"), out);
    assert.match(out, /&lt;script&gt;alert\(&quot;x&quot;\)&lt;\/script&gt;/);
    assert.match(out, /&lt;img src=x onerror=alert\(1\)&gt;/);
  },
  "links: safe schemes only, internal links resolved"() {
    const out = html("[a](javascript:alert(1)) [b](https://example.org) [c](notes/x.md) [[Other note|alias]]", {
      resolveLink: (h) => (h.endsWith(".md") ? "#/leitor?f=" + h : null),
      resolveWiki: (t) => (t === "Other note" ? "#/leitor?f=n/other.md" : null),
    });
    assert.ok(!out.includes("javascript:"), out);
    assert.match(out, /<span class="md-link">a<\/span>/);
    assert.match(out, /<a class="md-link" href="https:\/\/example.org" target="_blank" rel="noopener noreferrer">b<\/a>/);
    assert.match(out, /<a class="md-link" href="#\/leitor\?f=notes\/x.md">c<\/a>/);
    assert.match(out, /<a class="md-wiki" href="#\/leitor\?f=n\/other.md">alias<\/a>/);
  },
  "lists, nesting and task boxes"() {
    const blocks = parse("- one\n- [x] done\n  - nested\n- [ ] todo\n\n1. first\n2. second");
    assert.equal(blocks[0].type, "list");
    assert.equal(blocks[0].items.length, 3);
    assert.equal(blocks[0].items[1].task, true);
    assert.equal(blocks[0].items[1].children[0].type, "list");
    assert.equal(blocks[0].items[1].children[0].items[0].line, 3);
    assert.equal(blocks[0].items[2].task, false);
    assert.equal(blocks[1].ordered, true);
    const out = html("- [x] done");
    assert.match(out, /<input type="checkbox" disabled="" checked="" name="task-1"><\/input>done/);
  },
  "tables, quotes, callouts, rules and fenced code"() {
    const md = "| a | b |\n|---|--:|\n| 1 | **2** |\n\n> quoted\n\n> [!warning] Careful\n> body\n\n---\n\n```js\nlet x = '<b>';\n```";
    const blocks = parse(md);
    assert.deepEqual(blocks.map((b) => b.type), ["table", "quote", "callout", "rule", "code"]);
    assert.equal(blocks[0].rows[0].line, 3);
    assert.equal(blocks[2].kind, "warning");
    const out = html(md);
    assert.match(out, /<td data-align="right"><strong>2<\/strong><\/td>/);
    assert.match(out, /<aside class="md-callout" data-line="7" data-end="8" data-kind="warning">/);
    assert.match(out, /<code data-lang="js">let x = '&lt;b&gt;';<\/code>/);
  },
  "front matter is folded and kept as text"() {
    const blocks = parse("---\nname: a <b>\ntype: feedback\n---\n# Body");
    assert.equal(blocks[0].type, "frontmatter");
    assert.deepEqual(blocks[0].pairs[0], ["name", "a <b>"]);
    assert.equal(blocks[1].line, 5);
    const out = html("---\nname: a <b>\n---\n", { frontmatterLabel: "Props" });
    assert.match(out, /<details class="md-front" data-line="1" data-end="3"><summary>Props<\/summary>/);
    assert.match(out, /<dd>a &lt;b&gt;<\/dd>/);
  },
  "tags and inline pieces"() {
    const nodes = inline("see #decision and ~~old~~ <https://a.b>");
    assert.deepEqual(nodes.map((n) => n.t), ["text", "tag", "text", "del", "text", "link"]);
  },
};

let failed = 0;
for (const [name, fn] of Object.entries(tests)) {
  try { fn(); console.log("ok   " + name); } catch (err) { failed++; console.log("FAIL " + name + "\n" + err.message); }
}
process.exit(failed ? 1 : 0);
