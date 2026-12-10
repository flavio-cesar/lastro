/* The detail panel: one note, said once. Its title (the whole sentence when the
 * label only shortens it), the words of the source with a way to open the file,
 * what it waits for, a few facts as icons, why it weighs what it weighs, its links.
 * An agent shows what it reads at start, as a short list by folder.
 * Also here: the ranking of "which rule weighs most?" (F-11) and the key that opens
 * and closes at any width, remembered (F-10). */

import { h } from "./dom.js";
import { catOf, fileName, humanLabel } from "./state.js";
import { ICONS } from "./strings.js";

function same(a, b) {
  var clean = function (s) { return String(s || "").toLowerCase().replace(/[\s.…:;!]+$/g, "").replace(/\s+/g, " ").trim(); };
  var x = clean(a), y = clean(b).replace(/…$/, "");
  return !!x && !!y && (x === y || x.indexOf(y) === 0 || y.indexOf(x) === 0);
}
const FIRST_GROUPS = 2, FIRST_ITEMS = 4;

const RANK_FIRST = 30, KEY_STORE = "lastro-key";

export function installPanels(v) {
  var T = v.T;
  var PANELS = ["panel", "queue", "rank"];
  v.panelOpen = function () { return PANELS.some(function (p) { var el = v.$(p); return !!el && el.hasAttribute("data-open"); }); };
  v.openPanel = function (id) {
    if (id === "panel" && v.opts.embedded) id = null; // embedded: the host opens its own panel (onSelect)
    PANELS.forEach(function (p) {
      var el = v.$(p), open = p === id;
      if (!el) return;
      if (open) { el.setAttribute("data-open", ""); el.removeAttribute("inert"); el.setAttribute("aria-hidden", "false"); }
      else { el.removeAttribute("data-open"); el.setAttribute("inert", ""); el.setAttribute("aria-hidden", "true"); }
    });
    v.$("btn-queue").setAttribute("aria-expanded", id === "queue" ? "true" : "false");
  };

  v.statusText = function (n) {
    var parts = [T.cat[catOf(n)] || n.type];
    if (n.status && T.status[n.status]) parts.push(T.status[n.status]);
    if ((n.flags || []).indexOf("stale") >= 0) parts.push(T.states.stale.toLowerCase());
    if (n.weight != null && n.type !== "Group" && n.type !== "Agent") parts.push(T.weightOf(n.weight));
    var at = v.byId.get(n.id);
    if (at !== undefined && v.NPR[at] >= 2) parts.push(T.prio[v.NPR[at] === 3 ? "blocking" : "important"].toLowerCase());
    return parts.join(" · ");
  };

  v.nodeButton = function (j, rel, relClass) {
    return h("li", null, [h("button", { type: "button", on: { click: function () { v.select(j, { keyboard: true, fromQueue: v.fromQueue }); } } }, [
      v.noteDot(j, v.FADED[j] ? "faded" : ""), h("span", { class: "txt", text: humanLabel(v.nodes[j]) }),
      rel ? h("span", { class: "rel" + (relClass ? " " + relClass : ""), text: rel }) : null
    ])]);
  };

  // where a sentence comes from: the file and the line, and in the app a link that opens it there
  v.citeRow = function (path, line) {
    var open = v.opts.onOpenFile;
    return h("p", { class: "cite" }, [
      h("span", { class: "glyph", html: v.icon(ICONS.file) }),
      h("span", { class: "path", title: path, text: fileName(path) }),
      line ? h("span", { class: "line", text: T.line + " " + line }) : null,
      open ? h("button", { class: "link", type: "button", "data-open-file": "", on: { click: function () { open(path, line || null); } } },
        [h("span", { text: T.openFile }), h("span", { class: "glyph", html: v.icon(ICONS.open) })]) : null
    ]);
  };

  v.renderPanel = function (i) {
    var n = v.nodes[i], body = v.$("p-body"), title = v.$("p-title");
    v.$("p-kind").replaceChildren(v.noteDot(i, v.FADED[i] ? "faded" : ""), v.statusText(n));
    title.textContent = humanLabel(n);
    title.classList.remove("long");
    body.replaceChildren();
    if (v.fromQueue) body.appendChild(h("p", { class: "back" }, [h("button", { class: "link", type: "button", text: "← " + T.backToQueue, on: { click: v.openQueue } })]));
    if (n.type === "Group") { renderGroup(i, body); return; }
    var holder = h("div", null, [h("p", { class: "loading", text: T.loading })]);
    body.appendChild(holder);
    body.appendChild(renderLinks(i));
    v.ensureGroup(n.group, function (d) {
      if (v.selected !== i) return;
      holder.replaceChildren();
      var det = d && d.nodes ? d.nodes[n.id] : null;
      if (n.type === "Agent") { renderReads(i, holder, det || {}); return; }
      if (!det) holder.appendChild(h("p", { class: "loading-none hint", text: T.noDetail }));
      det = det || {};
      // the title once: the whole sentence when the label only shortens it
      var statement = (det.statement || "").trim();
      if (n.type !== "Source" && statement && same(statement, humanLabel(n))) {
        title.textContent = statement;
        title.classList.toggle("long", statement.length > 110);
      } else if (n.type !== "Source" && statement) holder.appendChild(h("p", { class: "statement", text: statement }));
      if (det.quote && !same(det.quote, title.textContent)) {
        holder.appendChild(h("figure", { class: "quote", style: "--qc: var(" + v.colourVar(n) + ")" }, [
          h("blockquote", { text: det.quote }), det.source ? h("figcaption", null, [v.citeRow(det.source, det.line)]) : null
        ]));
      } else if (det.source) holder.appendChild(v.citeRow(det.source, det.line));
      // what the person has to decide about this note comes before the facts
      var asks = v.queueAbout(i);
      if (asks.length) {
        holder.appendChild(h("h3", { text: T.inQueue + " (" + asks.length + ")" }));
        asks.forEach(function (q) {
          holder.appendChild(h("div", { class: "ask " + (q.priority || "") }, [
            h("p", { class: "top" }, [h("span", { class: "prio " + (q.priority || "") }, [v.prioMark(q.priority), T.prio[q.priority] || ""]),
              q.kind ? h("span", { text: "· " + (T.qkind[q.kind] || q.kind) }) : null]),
            h("p", { class: "proposal", text: q.proposal || "" }),
            v.decideActions(q)
          ]));
        });
      }
      var facts = h("ul", { class: "facts" });
      var fact = function (icon, label, value) {
        if (value) facts.appendChild(h("li", { title: label }, [h("span", { class: "glyph", html: v.icon(icon) }), h("span", { class: "sr-only", text: label + ": " }), value]));
      };
      fact(ICONS.date, T.date, det.date);
      fact(ICONS.person, T.decidedBy, det.decided_by);
      if (n.type !== "Agent") fact(ICONS.eye, T.readBy, (n.agents && n.agents.length ? n.agents.join(", ") : T.none) + (n.read_mode ? " · " + (T.modes[n.read_mode] || n.read_mode).toLowerCase() : ""));
      fact(ICONS.tag, T.subject, v.sectorName(n.sector));
      if (facts.childNodes.length) holder.appendChild(facts);
      if (n.weight != null) {
        holder.appendChild(h("h3", { text: T.whyWeighs(n.weight) }));
        holder.appendChild(h("div", { class: "weight" }, [h("span", { class: "num", text: String(n.weight) }), h("p", { text: det.weight_why || "—" })]));
      }
      if (n.type === "Resolution") {
        var entry = v.queueEntries().filter(function (q) { return q.id === n.id; })[0];
        if (entry) holder.appendChild(v.decideActions(entry));
      }
      if (det.timeline && det.timeline.length) {
        holder.appendChild(h("h3", { text: T.history }));
        holder.appendChild(h("ol", { class: "timeline" }, det.timeline.map(function (step) {
          return h("li", null, [step.date ? h("time", { text: step.date }) : null, step.event + (step.by ? " · " + step.by : "")]);
        })));
      }
    });
  };

  function renderLinks(i) {
    var box = h("div"), rows = [];
    for (var j = v.adjStart[i]; j < v.adjStart[i + 1]; j++) {
      var e = v.adjList[j], out = v.ES[e] === i, other = out ? v.EE[e] : v.ES[e];
      if (v.HIDE[other] || v.isQueue(other)) continue; // the queue items are listed above, with their actions
      if (v.nodes[i].type === "Agent" && v.ETY[e] === 1) continue; // an agent's files are its reading list
      var type = v.edges[e].type, state = v.EST[e];
      var rel = type === "PAIR" ? T.pairedIn : state === 3 ? T.suspect : (out ? T.rel[type] : T.relIn[type]) || type.toLowerCase().replace(/_/g, " ");
      rows.push({ j: other, rel: rel, cls: state === 1 ? "conflict" : "", order: [3, 0, 1, 2][state] * 1e6 - (v.nodes[other].weight || 0) });
    }
    if (!rows.length) return box;
    rows.sort(function (a, b) { return a.order - b.order; });
    box.appendChild(h("h3", { text: T.links + " (" + rows.length + ")" }));
    var list = h("ul", { class: "links" });
    var show = function (from, to) { rows.slice(from, to).forEach(function (r) { list.appendChild(v.nodeButton(r.j, r.rel, r.cls)); }); };
    show(0, 12);
    box.appendChild(list);
    if (rows.length > 12) {
      var more = h("button", { class: "link more", type: "button", text: T.showMore(rows.length - 12), on: { click: function () { show(12, rows.length); more.remove(); } } });
      box.appendChild(more);
    }
    return box;
  }

  function renderGroup(i, body) {
    var n = v.nodes[i], open = v.openGroups.has(n.group), count = n.weight || 0;
    v.ensureGroup(n.group, function (d) {
      if (v.selected !== i) return;
      var det = d && d.nodes ? d.nodes[n.id] : null;
      if (det && det.statement) body.appendChild(h("p", { text: det.statement }));
      if (open) body.appendChild(h("p", { class: "hint", text: T.groupOpen(count) }));
      if (d && d.members) {
        body.appendChild(h("button", { class: "btn" + (open ? "" : " action"), type: "button", text: open ? T.closeGroup : T.openGroup(count),
          on: { click: function () { v.toggleGroup(i); } } }));
      } else body.appendChild(h("p", { class: "hint", text: T.noDetail }));
    });
  }

  // What an agent reads at start: the files it loads (its LOADS links), in load
  // order, grouped by folder, the first folders open and each cut after a few files.
  // The tokens come from the agent's detail ("1. path (N tokens); ...") or the file's.
  function renderReads(i, holder, det) {
    var order = {}, tokens = {}, rank = 0;
    String(det.statement || "").replace(/^[^:]*:\s*/, "").split(/;\s+(?=\d+\.\s)/).forEach(function (part) {
      var m = /^\s*\d+\.\s+(.+?)\s+\((\d+) tokens\)/.exec(part);
      if (m) { order[m[1]] = rank++; tokens[m[1]] = +m[2]; }
    });
    var files = [];
    for (var j = v.adjStart[i]; j < v.adjStart[i + 1]; j++) {
      var e = v.adjList[j];
      if (v.ETY[e] !== 1 || v.ES[e] !== i) continue;
      var t = v.EE[e], path = String(v.nodes[t].label || v.nodes[t].id);
      files.push({ i: t, path: path, order: path in order ? order[path] : 1e6, tok: tokens[path] });
    }
    files.sort(function (a, b) { return a.order - b.order || (a.path < b.path ? -1 : 1); });
    if (!files.length) { holder.appendChild(h("p", { class: "hint", text: T.readsNone })); return; }
    var groups = [], byDir = {};
    files.forEach(function (f) {
      var dir = f.path.replace(/\\/g, "/"), cut = dir.lastIndexOf("/");
      dir = cut > 0 ? dir.slice(0, cut) : "";
      if (!byDir[dir]) { byDir[dir] = { dir: dir, files: [] }; groups.push(byDir[dir]); }
      byDir[dir].files.push(f);
    });
    var total = h("span", { class: "meta" });
    holder.appendChild(h("h3", { class: "with-meta" }, [h("span", { text: T.reads }), total]));
    var cells = [];
    var box = h("div", { class: "reads" });
    groups.forEach(function (g, k) {
      var list = h("ul", { class: "read-list" });
      var show = function (from, to) {
        g.files.slice(from, to).forEach(function (f) {
          var tok = h("span", { class: "tok" });
          cells.push({ f: f, el: tok });
          list.appendChild(h("li", null, [h("button", { class: "read-item", type: "button", title: f.path, on: { click: function () {
            if (v.opts.onOpenFile) v.opts.onOpenFile(f.path, null); else v.select(f.i, { keyboard: true });
          } } }, [h("span", { class: "glyph", html: v.icon(ICONS.file) }), h("span", { class: "txt", text: fileName(f.path) }), tok])]));
        });
        fillTokens();
      };
      show(0, FIRST_ITEMS);
      var section = h("details", { class: "read-group", open: k < FIRST_GROUPS ? true : null }, [
        h("summary", null, [h("span", { class: "glyph", html: v.icon(ICONS.folder) }), h("span", { class: "txt", text: g.dir || v.G.notebook }),
          h("span", { class: "n", text: String(g.files.length) })]),
        list
      ]);
      if (g.files.length > FIRST_ITEMS) {
        var more = h("button", { class: "link more", type: "button", text: T.showMore(g.files.length - FIRST_ITEMS),
          on: { click: function () { more.remove(); show(FIRST_ITEMS, g.files.length); } } });
        section.appendChild(more);
      }
      box.appendChild(section);
    });
    holder.appendChild(box);
    function fillTokens() {
      var sum = 0;
      files.forEach(function (f) { sum += f.tok || 0; });
      total.textContent = T.files(files.length) + (sum ? " · " + T.tokens(sum) + " tokens" : "");
      cells.forEach(function (c) {
        if (c.f.tok == null || c.el.textContent) return;
        c.el.textContent = T.tokens(c.f.tok); c.el.title = T.tokensTitle(c.f.tok);
      });
    }
    // the files' own detail knows the tokens the agent's list did not carry
    var wanted = {};
    files.forEach(function (f) { if (f.tok == null) wanted[v.nodes[f.i].group] = 1; });
    Object.keys(wanted).forEach(function (group) {
      v.ensureGroup(group, function (d) {
        if (!d || !d.nodes || v.selected !== i) return;
        files.forEach(function (f) {
          var fd = f.tok == null && d.nodes[v.nodes[f.i].id], m = fd && /(\d+) tokens/.exec(fd.statement || "");
          if (m) f.tok = +m[1];
        });
        fillTokens();
      });
    });
  }

  // --- "which rule weighs most?": every rule that holds, the heaviest first, its weight beside it (F-11)
  var CLOSE = v.icon("i-close");
  var rank = h("aside", { class: "panel rank", id: v.p + "rank", "aria-labelledby": v.p + "r-title" }, [
    h("div", { class: "panel-head" }, [h("p", { class: "kind", id: v.p + "r-count" }),
      h("button", { class: "icon", type: "button", title: T.close, html: CLOSE + '<span class="sr-only"></span>', on: { click: function () { v.openPanel(null); } } })]),
    h("h2", { class: "panel-title", id: v.p + "r-title", tabindex: "-1", text: T.f2RankTitle }),
    h("ol", { class: "rank-list", id: v.p + "r-items" })
  ]);
  rank.querySelector(".sr-only").textContent = T.close;
  v.root.appendChild(rank);
  v.listen(document, "keydown", function (ev) {
    if (ev.key === "Escape" && rank.hasAttribute("data-open") && (!v.onScreen || v.onScreen())) v.openPanel(null);
  });
  v.openRanking = function () {
    var rows = [];
    for (var i = 0; i < v.N; i++) if (catOf(v.nodes[i]) === "rule" && !v.FADED[i] && !v.HIDE[i]) rows.push(i);
    rows.sort(function (a, b) { return (v.nodes[b].weight || 0) - (v.nodes[a].weight || 0) || (humanLabel(v.nodes[a]) < humanLabel(v.nodes[b]) ? -1 : 1); });
    var list = v.$("r-items");
    list.replaceChildren();
    v.$("r-count").textContent = T.f2RankCount(rows.length);
    var show = function (from, to) {
      rows.slice(from, to).forEach(function (j) {
        list.appendChild(h("li", null, [h("button", { type: "button", on: { click: function () { v.select(j, { keyboard: true }); } } }, [
          v.noteDot(j), h("span", { class: "txt", text: humanLabel(v.nodes[j]) }), h("span", { class: "num", text: String(v.nodes[j].weight || 0) })
        ])]));
      });
    };
    show(0, RANK_FIRST);
    var old = rank.querySelector(".more");
    if (old) old.remove();
    if (rows.length > RANK_FIRST) {
      var more = h("button", { class: "link more", type: "button", text: T.showMore(rows.length - RANK_FIRST), on: { click: function () { more.remove(); show(RANK_FIRST, rows.length); } } });
      rank.appendChild(more);
    }
    v.openPanel("rank");
    v.$("r-title").focus({ preventScroll: true });
  };

  // --- the key: a small button folds and opens it at any width, and the choice is kept (F-10).
  // With no choice yet it is open on a wide map and folded on a phone or a narrow map (camera.js data-key-fold).
  var key = v.$("key"), keyBtn = v.$("key-btn");
  function stored() { try { return localStorage.getItem(KEY_STORE); } catch (e) { return null; } }
  function syncKey() { keyBtn.setAttribute("aria-expanded", key.hasAttribute("data-open") ? "true" : "false"); }
  function keyDefault() {
    var saved = stored();
    key.toggleAttribute("data-open", saved ? saved === "1" : !(v.root.hasAttribute("data-key-fold") || window.innerWidth <= 760));
    syncKey();
  }
  function remember() { try { localStorage.setItem(KEY_STORE, key.hasAttribute("data-open") ? "1" : "0"); } catch (e) { /* storage may be off for files */ } }
  // the button's own toggle (interaction.js) flips data-open; this keeps the choice once it has flipped
  v.listen(keyBtn, "click", function () { setTimeout(function () { if (!v.dead) { remember(); syncKey(); } }, 0); });
  v.toggleKey = function (open) {
    key.toggleAttribute("data-open", open == null ? !key.hasAttribute("data-open") : !!open);
    remember(); syncKey();
    v.kick(); // the names step aside from the key, or take the room back
    return key.hasAttribute("data-open");
  };
  keyDefault();
  if (window.MutationObserver) {
    var fold = new MutationObserver(function () { if (!stored()) { keyDefault(); v.kick(); } });
    fold.observe(v.root, { attributes: true, attributeFilter: ["data-key-fold"] });
    v.addCleanup(function () { fold.disconnect(); });
  }
}
