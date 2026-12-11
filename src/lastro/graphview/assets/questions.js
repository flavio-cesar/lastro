/* The questions a person asks the map (the presets on the left), the filters
 * behind them, and the key and legend that say how to read the answer.
 * A filter answers in a wave from the centre out, the order the map is read in. */

import { h } from "./dom.js";
import { FLAG, NOTE_CATS, OUT_STATUS, FAMILY_OTHER, catOf } from "./state.js";
import { PRESET_ICONS } from "./strings.js";
import { catVar, tokenOfKey } from "./theme.js";
import { crit, clock, W_FAST } from "./motion.js";

export const PRESETS = ["all", "holds", "always", "heaviest", "conflict", "behind", "pending"];

// a kind, as a neutral glyph (colour belongs to communities): a law is a seal,
// the other notes are points; files, agents and the queue keep their tone
export function kindDot(cat, extra) {
  if (NOTE_CATS.indexOf(cat) >= 0) return h("span", { class: "dot kind-" + cat + (extra ? " " + extra : ""), "aria-hidden": "true" });
  // a file is a hollow sheet and an agent a ringed seal, as on the map (symbols.js)
  if (cat === "source" || cat === "agent") return h("span", { class: "dot " + (cat === "source" ? "file" : "agent") + (extra ? " " + extra : ""), style: "--dc: " + catVar(cat), "aria-hidden": "true" });
  var shape = cat === "resolution" ? " diamond" : "";
  return h("span", { class: "dot" + shape + (extra ? " " + extra : ""), style: "background: " + catVar(cat), "aria-hidden": "true" });
}

export function installQuestions(v) {
  v.filters = { cats: null, modes: null, agent: "", state: "all", minWeight: 0, pending: false, allLinks: false, context: false };
  v.activePreset = "all";
  var isQueue = v.isQueue, isContext = v.isContext;

  v.colourVar = function (n) { return tokenOfKey(v.colourKey(n)); };
  // one note: its community's colour, and the seal if it is a law
  v.noteDot = function (i, extra) {
    var n = v.nodes[i];
    if (NOTE_CATS.indexOf(catOf(n)) < 0 || n.type === "Group") return kindDot(catOf(n), extra);
    return h("span", { class: "dot" + (n.type === "Rule" ? " seal" : "") + (extra ? " " + extra : ""),
      style: "--dc: var(" + tokenOfKey(v.colourKey(n)) + ")", "aria-hidden": "true" });
  };

  function passes(i) {
    var n = v.nodes[i], f = v.FL[i], filters = v.filters;
    if (isQueue(i)) return false; // an open question is a mark on the notes it is about, not a node of its own
    if (isContext(i) && !filters.context) return false; // files and agents are context, shown when asked for
    if (filters.cats && !filters.cats.has(catOf(n))) return false;
    if (filters.modes && !filters.modes.has(n.read_mode || "none") && !(isContext(i) && n.type === "Agent")) return false;
    if (filters.agent && !(n.type === "Agent" ? n.label === filters.agent : (n.agents || []).indexOf(filters.agent) >= 0)) return false;
    if ((n.weight || 0) < filters.minWeight && n.type !== "Agent" && n.type !== "Group") return false;
    if (filters.pending && !v.NPR[i]) return false;
    var out = (f & FLAG.out_of_force) || OUT_STATUS[n.status];
    switch (filters.state) {
      case "holds": return !v.FADED[i];
      case "out": return !!out;
      case "stale": return !!(f & FLAG.stale);
      case "conflict": return !!(f & FLAG.conflict) || !!v.NPROB[i];
      case "behind": return !!v.FADED[i];
    }
    return true;
  }

  // what leaves goes at once, what arrives comes ring after ring (and, with `sweep`,
  // round the ring from the top, as when a closed group opens). The note in focus
  // brings its neighbours along, whatever the filter hides.
  // what the question asks changes how the map answers: what was left behind is lit and named (F-12);
  // "which rule weighs most?" lights every rule by its weight and lists them (F-11)
  function answerStyle() {
    var behind = v.filters.state === "behind" || v.filters.state === "out" || v.filters.state === "stale", heavy = v.activePreset === "heaviest";
    if (behind !== !!v.askBehind || heavy !== !!v.GLOW) {
      v.askBehind = behind;
      v.GLOW = heavy ? glowByWeight() : null;
      v.computeHubs();
    }
    var rank = v.$("rank");
    if (!heavy && rank && rank.hasAttribute("data-open")) v.openPanel(null);
  }
  function glowByWeight() {
    var glow = new Float32Array(v.N).fill(1), lo = Infinity, hi = -Infinity, i;
    for (i = 0; i < v.N; i++) if (catOf(v.nodes[i]) === "rule") { lo = Math.min(lo, v.nodes[i].weight || 0); hi = Math.max(hi, v.nodes[i].weight || 0); }
    for (i = 0; i < v.N; i++) if (catOf(v.nodes[i]) === "rule") glow[i] = hi > lo ? ((v.nodes[i].weight || 0) - lo) / (hi - lo) : 1;
    return glow;
  }
  // a question with no answer says so in one line, on the map
  var empty = h("p", { class: "empty-ask", role: "status", hidden: true });
  v.$("stage").appendChild(empty);
  function sayEmpty(text) { empty.textContent = text; empty.hidden = !text; }

  v.applyFilters = function (sweep) {
    answerStyle();
    var N = v.N, count = 0, total = 0, ts = clock(), near = new Uint8Array(N), sel = v.selected;
    if (sel >= 0) {
      near[sel] = 1;
      for (var j = v.adjStart[sel]; j < v.adjStart[sel + 1]; j++) { var other = v.other(v.adjList[j], sel); if (!isQueue(other)) near[other] = 1; }
    }
    for (var i = 0; i < N; i++) {
      var g = v.nodes[i].group;
      v.HIDE[i] = v.groupNode.has(g) && v.nodes[i].type !== "Group" && !v.openGroups.has(g) ? 1 : 0;
      var ok = !v.HIDE[i] && (near[i] || passes(i));
      var target = ok ? 1 : 0;
      if (target !== v.VT[i]) {
        v.V0[i] = crit(v.V0[i], v.VT[i], ts - v.VS[i], W_FAST);
        v.VT[i] = target;
        v.VS[i] = ts + (target ? Math.min(v.RING[i], 6) * 0.035 + v.ANG[i] * (sweep || 0.06) : 0);
        v.schedule(v.VS[i] + 0.62);
      }
      var weight = v.noteWeight(i); // notes, as the bar counts them: files and agents shown alongside are not
      total += weight; if (ok) count += weight;
    }
    if (sel >= 0 && !v.VT[sel]) v.clearSelection();
    else v.setEmphasis();
    v.$("showing").textContent = v.T.showing(count, total);
    // the bar counts the notes the same way: a group opened or closed changes both at once
    if (v.summaryNotes !== undefined && v.summaryNotes !== total) v.summarise();
    sayEmpty(!count && v.filters.state === "behind" ? v.T.f2Behind : "");
    v.measureRings();
    v.kick();
  };

  v.setEmphasis = function (delays) {
    var N = v.N, ts = clock(), focus = v.focusActive(), want = new Uint8Array(N), fi = v.focusIndex();
    if (fi >= 0) {
      want[fi] = 1;
      for (var j = v.adjStart[fi]; j < v.adjStart[fi + 1]; j++) { var e = v.adjList[j]; want[v.ES[e]] = 1; want[v.EE[e]] = 1; }
    } else if (v.searchSet) v.searchSet.forEach(function (i) { want[i] = 1; });
    for (var i = 0; i < N; i++) {
      var target = !focus || want[i] ? 1 : 0;
      var delay = delays && delays.has(i) ? delays.get(i) : 0;
      if (target === v.ET[i] && !delay) continue;
      // a neighbour starts dim and lights up when its link reaches it: cause, then reaction
      v.E0[i] = delay ? 0 : crit(v.E0[i], v.ET[i], ts - v.ESS[i], W_FAST);
      v.ET[i] = target;
      v.ESS[i] = ts + delay;
      v.schedule(v.ESS[i] + 0.62);
    }
    v.kick();
  };

  // when a question changes, its lines draw themselves in, a moment after the rest has faded
  v.linesAnswer = function () { var ts = clock(); v.edgesIn = { at: ts + 0.18, len: 0.5 }; v.schedule(ts + 0.75); };

  v.setPreset = function (name) {
    if (PRESETS.indexOf(name) < 0) return;
    v.activePreset = name;
    var hadContext = v.filters.context;
    v.filters = { cats: null, modes: null, agent: "", state: "all", minWeight: 0, pending: false, allLinks: v.filters.allLinks,
      context: name === "always" }; // "what is always read?" is the one question about files and agents
    if (v.selected >= 0) v.clearSelection();
    v.linesAnswer();
    if (name === "holds") v.filters.state = "holds";
    if (name === "always") v.filters.modes = new Set(["always"]);
    if (name === "conflict") v.filters.state = "conflict";
    if (name === "behind") v.filters.state = "behind";
    if (name === "pending") v.filters.pending = true;
    if (name === "heaviest") { v.filters.cats = new Set(["rule"]); v.filters.state = "holds"; }
    syncControls();
    v.applyFilters();
    if (hadContext !== v.filters.context && name !== "all") v.fit(); // the frame follows what is on the map
    if (name === "heaviest") { v.openRanking(); v.fit(); } // every rule, the heaviest first (panels.js)
    else if (name === "pending") { v.openQueue(); v.fit(); } // the map steps aside for the queue
    else if (name === "all") { v.clearSelection(); v.fit(); }
  };

  v.buildControls = function () {
    var catCounts = {}, modeCounts = {}, T = v.T;
    v.nodes.forEach(function (n) {
      var c = catOf(n); catCounts[c] = (catCounts[c] || 0) + (n.type === "Group" ? (n.weight || 0) : 1);
      var m = n.read_mode || "none"; modeCounts[m] = (modeCounts[m] || 0) + 1;
    });
    var hasQueue = v.nodes.some(function (n) { return n.type === "Resolution"; });
    T.presets.forEach(function (p) {
      if (p[0] === "pending" && !hasQueue) return;
      v.$("presets").appendChild(h("button", { type: "button", "data-preset": p[0], "aria-pressed": p[0] === v.activePreset ? "true" : "false",
        on: { click: function () { v.setPreset(p[0]); } } }, [h("span", { html: v.icon(PRESET_ICONS[p[0]]) }), p[1]]));
    });
    NOTE_CATS.concat(["other"]).forEach(function (c) { // files, agents and the queue have their own switches
      if (!catCounts[c]) return;
      v.$("f-kinds").appendChild(h("label", { class: "chip" }, [
        h("input", { type: "checkbox", name: "kind", value: c, checked: true, on: { change: readControls } }), kindDot(c), T.cat[c], h("span", { class: "n", text: String(catCounts[c]) })
      ]));
    });
    ["always", "on_task", "on_demand", "unreached", "none"].forEach(function (m) {
      if (!modeCounts[m]) return;
      v.$("f-modes").appendChild(h("label", { class: "chip" }, [
        h("input", { type: "checkbox", name: "read-mode", value: m, checked: true, on: { change: readControls } }), T.modes[m], h("span", { class: "n", text: String(modeCounts[m]) })
      ]));
    });
    var agents = [];
    v.nodes.forEach(function (n) { if (n.type === "Agent" && agents.indexOf(n.label) < 0) agents.push(n.label); });
    v.nodes.forEach(function (n) { (n.agents || []).forEach(function (a) { if (agents.indexOf(a) < 0) agents.push(a); }); });
    var agentSel = v.$("f-agent");
    agentSel.appendChild(h("option", { value: "", text: T.everyAgent }));
    agents.forEach(function (a) { agentSel.appendChild(h("option", { value: a, text: a })); });
    agentSel.addEventListener("change", readControls);
    var stateSel = v.$("f-state");
    ["all", "holds", "out", "stale", "conflict", "behind"].forEach(function (s) { stateSel.appendChild(h("option", { value: s, text: T.states[s] })); });
    stateSel.addEventListener("change", readControls);
    var maxW = 1;
    v.nodes.forEach(function (n) { if (n.type !== "Group" && (n.weight || 0) > maxW) maxW = n.weight; });
    v.$("f-weight").max = String(maxW);
    v.$("f-weight").addEventListener("input", readControls);
    v.$("f-pending").addEventListener("change", readControls);
    v.$("f-context").addEventListener("change", function () { readControls(); v.fit(); });
    v.filters.allLinks = false; // only the links that mean something, until asked: no hairball
    v.$("f-edges").checked = false;
    v.$("f-edges").addEventListener("change", function () {
      v.filters.allLinks = v.$("f-edges").checked;
      if (v.filters.allLinks) v.linesAnswer(); // the links draw in, not pop
      v.kick();
    });
  };

  function readControls() {
    var cats = new Set(), modes = new Set(), allCats = true, allModes = true, f = v.filters;
    v.$("f-kinds").querySelectorAll("input").forEach(function (el) { if (el.checked) cats.add(el.value); else allCats = false; });
    v.$("f-modes").querySelectorAll("input").forEach(function (el) { if (el.checked) modes.add(el.value); else allModes = false; });
    f.cats = allCats ? null : cats;
    f.modes = allModes ? null : modes;
    f.agent = v.$("f-agent").value;
    f.state = v.$("f-state").value;
    f.minWeight = +v.$("f-weight").value;
    f.pending = v.$("f-pending").checked;
    f.context = v.$("f-context").checked;
    v.$("f-weight-out").textContent = String(f.minWeight);
    v.linesAnswer();
    v.activePreset = null;
    v.root.querySelectorAll("[data-preset]").forEach(function (b) { b.setAttribute("aria-pressed", "false"); });
    v.applyFilters();
  }

  function syncControls() {
    var f = v.filters;
    v.$("f-kinds").querySelectorAll("input").forEach(function (el) { el.checked = !f.cats || f.cats.has(el.value); });
    v.$("f-modes").querySelectorAll("input").forEach(function (el) { el.checked = !f.modes || f.modes.has(el.value); });
    v.$("f-agent").value = f.agent;
    v.$("f-state").value = f.state;
    v.$("f-weight").value = String(f.minWeight);
    v.$("f-weight-out").textContent = String(f.minWeight);
    v.$("f-pending").checked = f.pending;
    v.$("f-context").checked = f.context;
    v.root.querySelectorAll("[data-preset]").forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-preset") === v.activePreset ? "true" : "false"); });
  }

  // the map key, in the map's own corner: what is law, what weighs, what needs you. Each symbol is drawn
  // by the map's own code in a box of one size (F-08)
  var NOTE = "--lt-text-2";
  function sym(specs, w) { return v.symbolBox(specs, w || 20, 18, 4.5); }
  v.buildKey = function () {
    var K = v.T.key, T = v.T, gap = function () { return h("span", { class: "gap" }); };
    var rows = [
      h("p", null, [sym([{ shape: 5, token: NOTE }]), K.law, gap(), sym([{ shape: 0, token: NOTE }]), K.rest]),
      h("p", null, [sym([{ shape: 0, token: "--lt-muted", x: 5, r: 2.2 }, { shape: 0, token: NOTE, x: 17, r: 6.5 }], 26), K.weigh]),
      h("p", null, [sym([{ shape: 0, token: "--lt-fam-1" }]), sym([{ shape: 0, token: "--lt-fam-2" }]), sym([{ shape: 0, token: "--lt-fam-3" }]), K.colour])
    ];
    if (v.nodes.some(function (n) { return n.type === "Resolution"; })) {
      rows.push(h("p", null, [sym([{ shape: 0, token: NOTE, r: 3.5, alert: 3 }]), T.prio.blocking, gap(), sym([{ shape: 0, token: NOTE, r: 3.5, alert: 2 }]), T.prio.important]));
    }
    v.$("key").replaceChildren.apply(v.$("key"), rows);
  };
  v.buildLegend = function () {
    var legend = v.$("legend"), K = v.T.key, T = v.T;
    legend.appendChild(h("li", { class: "lead" }, [h("b", { text: K.lead }), K.leadRest]));
    var row = function (specs, text) {
      legend.appendChild(h("li", null, [h("span", { class: "glyph", "aria-hidden": "true" }, [v.symbolBox(specs, 28, 22, 5.5)]), h("span", { text: text })]));
    };
    row([{ shape: 5, token: NOTE }], K.law);
    row([{ shape: 0, token: NOTE }], K.rest);
    row([{ shape: 0, token: "--lt-muted", x: 5, r: 2.6 }, { shape: 0, token: NOTE, x: 19, r: 7.5 }], K.weigh);
    // the communities that have their own colour, biggest first
    Object.keys(v.familyOf).sort(function (a, b) { return v.familyOf[a] < v.familyOf[b] ? -1 : 1; }).forEach(function (s) {
      if (v.familyOf[s] === FAMILY_OTHER) return;
      row([{ shape: 0, token: "--lt-" + v.familyOf[s] }], v.sectorName(s));
    });
    // files and agents, as they appear when a question or a click shows them: each agent with its logo
    row([{ shape: 1, token: tokenOfKey("c-source"), r: 7 }], T.f2File);
    var agents = [];
    v.nodes.forEach(function (n) { if (n.type === "Agent" && agents.indexOf(n.label) < 0) agents.push(n.label); });
    agents.forEach(function (name) { row([{ shape: 3, token: tokenOfKey("c-agent"), agent: name, r: 8.5 }], name); });
    if (v.nodes.some(function (n) { return n.type === "Resolution"; })) {
      row([{ shape: 0, token: NOTE, r: 4.5, alert: 3 }], T.legend.blocking);
      row([{ shape: 0, token: NOTE, r: 4.5, alert: 2 }], T.legend.important);
    }
    row([{ shape: 0, token: NOTE, r: 5, always: true }], T.legend.ring);
    row([{ shape: 0, token: NOTE, alpha: 0.3 }], T.legend.faded);
    legend.appendChild(h("li", { class: "note", text: T.legend.context }));
  };
}
