/* The queue: what waits for the person's decision. Each open question lands on
 * the notes it is about, as the ring they wear; the panel lists them, most urgent
 * first, one line each. Deciding happens in the app (onDecide); the static page
 * only points there. */

import { h } from "./dom.js";
import { PRIO_ORDER, PRIO_RANK, waits } from "./state.js";
import { ICONS } from "./strings.js";

const PROBLEM_KINDS = { conflict: 1, duplicate: 1, newer_memory: 1 };

export function installQueue(v) {
  var T = v.T;
  // how urgent, as the brand's alert icon (red blocks, amber matters); what can wait keeps a quiet diamond
  v.prioMark = function (priority) {
    return h("span", { class: "prio-mark", html: v.icon(priority === "blocking" ? ICONS.blocking : priority === "important" ? ICONS.important : ICONS.wait) });
  };
  // The queue as the person reads it: one line per case. The host may say which items are twins
  // of one case (opts.twins: {item id: id of the item that leads its case}); `all` keeps the twins,
  // for the rings, which every waiting item puts on its notes.
  // a twin: a queue item another item leads, so the person sees its case once (the static page has none)
  v.isTwin = function (i) {
    var twins = v.opts.twins, id = v.nodes[i].id;
    return !!twins && v.isQueue(i) && !!twins[id] && twins[id] !== id;
  };
  v.queueEntries = function (all) {
    var seen = {}, list = [], DETAILS = v.DETAILS, twins = v.opts.twins || {};
    if (!all) Object.keys(twins).forEach(function (id) { if (twins[id] !== id) seen[id] = 1; });
    // the detail lists every item ever raised; only those still on the map (still waiting) are the queue
    Object.keys(DETAILS).forEach(function (g) {
      (DETAILS[g].queue || []).forEach(function (q) { if (!seen[q.id] && v.byId.has(q.id)) { seen[q.id] = 1; list.push(q); } });
    });
    v.nodes.forEach(function (n) {
      if (n.type === "Resolution" && !seen[n.id]) { seen[n.id] = 1; list.push({ id: n.id, proposal: n.label }); }
    });
    return list.sort(function (a, b) {
      var pa = a.priority in PRIO_ORDER ? PRIO_ORDER[a.priority] : 3, pb = b.priority in PRIO_ORDER ? PRIO_ORDER[b.priority] : 3;
      return pa - pb || (a.id < b.id ? -1 : 1);
    });
  };

  v.queueAbout = function (i) {
    var near = {};
    for (var j = v.adjStart[i]; j < v.adjStart[i + 1]; j++) {
      var other = v.other(v.adjList[j], i);
      if (v.isQueue(other)) near[v.nodes[other].id] = 1;
    }
    return v.queueEntries().filter(function (q) { return near[q.id] || (q.about || []).indexOf(v.nodes[i].id) >= 0; });
  };

  // In the app: a button that hands the item to the host. On the static page: a quiet
  // link that says where deciding happens, and says it only when asked.
  v.decideActions = function (q) {
    var decide = v.opts.onDecide;
    if (decide) {
      return h("div", { class: "actions" }, [h("button", { class: "btn action", type: "button", "data-decide": q.id,
        on: { click: function () { decide(q); } } }, [h("span", { html: v.icon(ICONS.decide) }), T.decide])]);
    }
    var hint = h("p", { class: "hint decide-hint", text: T.decideHint, hidden: true });
    return h("div", { class: "actions quiet" }, [
      h("a", { class: "link subtle", href: "#", "data-decide-in-app": q.id, on: { click: function (ev) { ev.preventDefault(); hint.hidden = !hint.hidden; } } }, [T.decideInApp]),
      hint
    ]);
  };

  v.renderQueue = function () {
    var list = v.$("q-items"), entries = v.queueEntries();
    list.replaceChildren();
    if (!entries.length) { list.appendChild(h("li", { class: "hint", text: T.queueEmpty })); return; }
    entries.forEach(function (q) {
      var about = h("ul", { class: "about links" });
      (q.about || []).forEach(function (id) { if (v.byId.has(id)) about.appendChild(v.nodeButton(v.byId.get(id), null)); });
      // the item is not on the map: it lives on the notes it is about, so a click goes to the first of them
      var self = (q.about || []).map(function (id) { return v.byId.get(id); }).filter(function (x) { return x !== undefined; })[0];
      var text = q.proposal || (self !== undefined ? v.nodes[self].label : q.id);
      list.appendChild(h("li", null, [
        h("div", { class: "top" }, [
          h("span", { class: "prio " + (q.priority || "") }, [v.prioMark(q.priority), T.prio[q.priority] || ""]),
          q.kind ? h("span", { text: "· " + (T.qkind[q.kind] || q.kind) }) : null
        ]),
        self !== undefined
          ? h("button", { class: "summary-line", type: "button", title: text, text: text, on: { click: function () { v.select(self, { keyboard: true, fromQueue: true }); } } })
          : h("p", { class: "summary-line", title: text, text: text }),
        about,
        v.decideActions(q)
      ]));
    });
  };

  v.openQueue = function () {
    v.selected = -1;
    v.setEmphasis();
    v.openPanel("queue");
    v.renderQueue();
    v.$("q-title").focus({ preventScroll: true });
    var groups = new Set();
    v.nodes.forEach(function (n) { if (n.type === "Resolution") groups.add(n.group); });
    var left = groups.size;
    groups.forEach(function (g) { v.ensureGroup(g, function () { if (--left === 0 && v.$("queue").hasAttribute("data-open")) v.renderQueue(); }); });
  };

  // the priority of each queue item lands on the notes it is about, as the ring they wear
  v.applyQueue = function () {
    v.queueEntries(true).forEach(function (q) {
      var r = v.byId.get(q.id), rank = PRIO_RANK[q.priority] || 1;
      var ends = (q.about || []).map(function (id) { return v.byId.get(id); }).filter(function (x) { return x !== undefined; });
      if (r !== undefined) {
        v.NPR[r] = Math.max(v.NPR[r], rank);
        for (var j = v.adjStart[r]; j < v.adjStart[r + 1]; j++) ends.push(v.other(v.adjList[j], r));
      }
      ends.forEach(function (a) {
        if (a === r) return;
        v.NPR[a] = Math.max(v.NPR[a], rank);
        if (PROBLEM_KINDS[q.kind]) v.NPROB[a] = 1;
      });
    });
    v.ALERTS = [];
    for (var x = 0; x < v.N; x++) if (v.NPR[x] >= 2 && !v.isQueue(x)) v.ALERTS.push(x);
    v.summarise();
    v.buildTree(); // the folders show what blocks first, with its ring
    if (v.filters.pending || v.filters.state === "conflict") v.applyFilters();
    v.kick();
  };

  v.summarise = function () {
    var waiting = 0, blocking = 0, host = v.opts.counts;
    if (host && typeof host.waiting === "number") { // the app counts its cards: the map says the same numbers
      waiting = host.waiting; blocking = host.blocking || 0;
    } else {
      v.nodes.forEach(function (n, i) {
        if (n.type !== "Resolution" || !waits(n)) return;
        waiting++;
        if (v.NPR[i] === 3) blocking++;
      });
    }
    // the numbers are the words that matter in the sentence: they carry the weight
    var part = function (n, key) { return h("span", null, [h("b", { text: String(n) }), T.parts[key][n === 1 ? 0 : 1]]); };
    var summary = v.$("summary");
    summary.replaceChildren(part(v.noteCount(), "notes"));
    if (waiting) summary.append(h("span", { class: "sep", "aria-hidden": "true", text: "·" }), part(waiting, "waiting"));
    if (blocking) summary.append(h("span", { class: "warn" }, [h("b", { text: String(blocking) }), T.parts.blocking[blocking === 1 ? 0 : 1]]));
    v.$("queue-count").textContent = String(waiting);
  };
}
