/* The model: the graph-data contract turned into plain arrays, typed where the
 * drawing loops read them. Everything lives on the view `v`, one per mounted graph.
 * Positions come from the export (lastro.graphview.layout): nothing moves by
 * itself, the same data always give the same map. */

export const FLAG = { always_read: 1, conflict: 2, stale: 4, out_of_force: 8, pending: 16, global: 32, heavy: 64 };
export const CATS = ["rule", "decision", "state", "memory", "reference", "source", "agent", "resolution"];
export const NOTE_CATS = ["rule", "decision", "state", "memory", "reference"];
const CAT_OF_TYPE = { Rule: "rule", Decision: "decision", State: "state", Memory: "memory", Reference: "reference", Group: "reference",
  Source: "source", Agent: "agent", Resolution: "resolution" };
const SHAPE_OF_TYPE = { Source: 1, Resolution: 2, Agent: 3, Group: 4 };
const EDGE_STATE = { normal: 0, conflict: 1, superseded: 2, suspect: 3 };
export const OUT_STATUS = { revoked: 1, superseded: 1, suspended: 1 };
export const PRIO_ORDER = { blocking: 0, important: 1, can_wait: 2 };
export const PRIO_RANK = { can_wait: 1, important: 2, blocking: 3 };
// what still waits for the person: the same rule as the app's queue (open or put off for later)
export const WAITING = { open: 1, deferred: 1 };
export function waits(node) { return WAITING[node.status] === 1 || (node.flags || []).indexOf("pending") >= 0; }
// ETY: what an edge is; a PAIR is the line an open question draws between the notes it is about
const EDGE_TYPE = { LOADS: 1, PAIR: 2, CONFLICTS_WITH: 3, SUPERSEDES: 4, ABOUT: 5, MENTIONED_IN: 6 };
export const EDGE_STYLES = 7;
// the notebook's orb, in layout units; the layout keeps 80 free round it for the orb and its name
export const ORB = 46;
// A note takes the colour of its community: the eight biggest subjects get the eight
// family hues of the brand, in order; a ninth subject goes grey
export const FAMILY_SLOTS = ["fam-1", "fam-2", "fam-3", "fam-4", "fam-5", "fam-6", "fam-7", "fam-8"];
export const FAMILY_OTHER = "c-other";

export function catOf(node) {
  if (CATS.indexOf(node.category) >= 0) return node.category;
  return CAT_OF_TYPE[node.type] || "other";
}
// the name a person reads: a file without its root folder, its hash or its extension
export function humanLabel(n) {
  var text = String(n.label || n.id);
  if (n.type !== "Source") return text;
  return fileName(text);
}
export function fileName(path) {
  var text = String(path).split(" · ")[0].split("#")[0].replace(/\\/g, "/");
  var name = text.slice(text.lastIndexOf("/") + 1).replace(/\.(md|markdown|txt)$/i, "");
  return name.replace(/[-_]+/g, " ").trim() || text;
}

export function installState(v) {
  v.nodes = []; v.edges = []; v.byId = new Map(); v.N = 0; v.E = 0;
  v.styles = []; v.styleIndex = new Map(); v.maxSize = 1; v.grid = new Map(); v.CELL = 32;
  v.sectors = []; v.rFit = 1; v.groupNode = new Map(); v.openGroups = new Set(); v.mergedGroups = new Set();
  v.bySize = null; v.normLabels = null; v.familyOf = {}; v.HUB = new Uint8Array(0); v.ALERTS = [];
  v.box = { x0: -ORB, y0: -ORB, x1: ORB, y1: ORB * 1.7 };

  v.isContext = function (i) { var t = v.nodes[i].type; return t === "Source" || t === "Agent"; };
  v.isQueue = function (i) { return v.nodes[i].type === "Resolution"; };
  v.sectorName = function (key) { return v.sectorNames[key] || key; };
  // how many notes a node stands for: a closed group its members, an open one none (its members are on the
  // map themselves), a note one, a file, an agent or a queue item none. The bar, the orb and the spoken
  // "shown" line all count with it, so they say one number.
  v.noteWeight = function (i) {
    var x = v.nodes[i];
    if (x.type === "Group") return v.openGroups.has(x.group) ? 0 : x.weight || 0;
    return !v.HIDE[i] && NOTE_CATS.indexOf(catOf(x)) >= 0 ? 1 : 0;
  };
  v.noteCount = function () {
    var n = 0;
    for (var i = 0; i < v.N; i++) n += v.noteWeight(i);
    return n;
  };
  v.edgeStyleOf = function (e) {
    if (v.ETY[e] !== 2) return v.EST[e];
    var rank = v.EQ[e] >= 0 ? v.NPR[v.EQ[e]] : 1;
    return rank >= 3 ? 4 : rank === 2 ? 5 : 6;
  };
  // which lines the question being asked is about; none when nothing is asked
  v.edgeMode = function () {
    var f = v.filters, p = v.activePreset;
    if (p === "always") return "loads";
    if (p === "conflict" || p === "pending" || f.state === "conflict" || f.pending) return "problems";
    if (p === "behind" || f.state === "behind" || f.state === "out") return "behind";
    return "none";
  };
  v.edgeInMode = function (e, mode) {
    var ty = v.ETY[e];
    return mode === "loads" ? ty === 1 : mode === "problems" ? ty === 2 || ty === 3 : mode === "behind" ? ty === 4 : false;
  };

  v.assignFamilies = function (list) {
    var counts = {};
    list.forEach(function (n) { if (NOTE_CATS.indexOf(catOf(n)) >= 0) counts[n.sector] = (counts[n.sector] || 0) + 1; });
    var ranked = Object.keys(counts).filter(function (s) { return s !== "other"; })
      .sort(function (a, b) { return counts[b] - counts[a] || (a < b ? -1 : 1); });
    v.familyOf = {};
    ranked.forEach(function (s, k) { v.familyOf[s] = FAMILY_SLOTS[k] || FAMILY_OTHER; });
  };
  // Hubs: the notes that carry a label card at rest. The heaviest of the whole
  // notebook, at most two per community so every subject gets its voice, and each
  // community's leader when it weighs enough to lead it.
  // Asked what was left behind, the hubs are among the notes left behind; asked which rule weighs most,
  // they are the heaviest rules, whatever their community (QA-2026-12-10 F-11, F-12).
  v.computeHubs = function () {
    var N = v.N, nodes = v.nodes, HUB = new Uint8Array(N), claims = [], behind = !!v.askBehind, rules = v.activePreset === "heaviest";
    for (var i = 0; i < N; i++) {
      if (NOTE_CATS.indexOf(catOf(nodes[i])) >= 0 && nodes[i].type !== "Group" && !!v.FADED[i] === behind && !v.HIDE[i] &&
          (!rules || catOf(nodes[i]) === "rule")) claims.push(i);
    }
    claims.sort(function (a, b) { return (nodes[b].weight || 0) - (nodes[a].weight || 0) || (nodes[a].id < nodes[b].id ? -1 : 1); });
    if (rules) { claims.slice(0, 8).forEach(function (c) { HUB[c] = 1; }); v.HUB = HUB; v.bySize = null; return; }
    var cap = Math.max(5, Math.min(10, Math.round(Math.sqrt(claims.length) / 1.5))), per = {}, taken = 0;
    claims.forEach(function (c) {
      var s = nodes[c].sector, w = nodes[c].weight || 0;
      if ((per[s] || 0) >= 2) return;
      if (taken < cap || (!per[s] && w >= 7)) { HUB[c] = 1; per[s] = (per[s] || 0) + 1; taken++; }
    });
    v.HUB = HUB;
    v.bySize = null;
  };
  v.colourKey = function (node) {
    var c = catOf(node);
    return NOTE_CATS.indexOf(c) >= 0 && node.type !== "Group" ? (v.familyOf[node.sector] || FAMILY_OTHER) : "c-" + c;
  };
  function styleOf(node) {
    var shape = node.type === "Rule" ? 5 : SHAPE_OF_TYPE[node.type] || 0;
    var key = v.colourKey(node) + "|" + shape;
    if (!v.styleIndex.has(key)) { v.styleIndex.set(key, v.styles.length); v.styles.push({ key: v.colourKey(node), shape: shape, color: "#999" }); }
    return v.styleIndex.get(key);
  }

  v.rebuild = function () {
    var oldVC = v.VC, oldEC = v.EC, oldIndex = new Map(), nodes = v.nodes, edges = v.edges;
    for (var o = 0; o < v.N; o++) oldIndex.set(nodes[o].id, o);
    var N = v.N = nodes.length, E = v.E = edges.length;
    var X = v.X = new Float32Array(N), Y = v.Y = new Float32Array(N), R = v.R = new Float32Array(N), FL = v.FL = new Uint8Array(N);
    var STY = v.STY = new Uint8Array(N), RING = v.RING = new Uint8Array(N), FADED = v.FADED = new Uint8Array(N);
    var VT = v.VT = new Float32Array(N), VC = v.VC = new Float32Array(N), ET = v.ET = new Float32Array(N), EC = v.EC = new Float32Array(N);
    var HIDE = v.HIDE = new Uint8Array(N);
    v.SX = new Float32Array(N); v.SY = new Float32Array(N); v.SR = new Float32Array(N); v.AL = new Float32Array(N);
    var labelW = v.labelW = new Float32Array(N), labelText = v.labelText = new Array(N);
    var V0 = v.V0 = new Float32Array(N), E0 = v.E0 = new Float32Array(N);
    v.VS = new Float64Array(N); v.ESS = new Float64Array(N);
    v.ENT = new Float64Array(N).fill(-1); v.PING = new Float64Array(N).fill(-1);
    var ANG = v.ANG = new Float32Array(N);
    v.byId.clear(); v.groupNode.clear(); v.grid.clear(); v.maxSize = 1;
    for (var i = 0; i < N; i++) {
      var n = nodes[i];
      v.byId.set(n.id, i);
      X[i] = n.x; Y[i] = n.y; R[i] = Math.max(1, n.size); RING[i] = n.ring;
      var f = 0;
      (n.flags || []).forEach(function (name) { f |= FLAG[name] || 0; });
      FL[i] = f;
      STY[i] = styleOf(n);
      FADED[i] = (f & (FLAG.out_of_force | FLAG.stale)) || OUT_STATUS[n.status] ? 1 : 0;
      if (n.type === "Group") v.groupNode.set(n.group, i);
      if (R[i] > v.maxSize) v.maxSize = R[i];
      var prev = oldIndex.has(n.id) ? oldIndex.get(n.id) : -1;
      VC[i] = VT[i] = V0[i] = prev >= 0 ? oldVC[prev] : (oldVC ? 0 : 1);
      EC[i] = ET[i] = E0[i] = prev >= 0 ? oldEC[prev] : 1;
      var turn = Math.atan2(X[i], -Y[i]) / (Math.PI * 2);
      ANG[i] = turn < 0 ? turn + 1 : turn;
      labelW[i] = -1;
      var text = humanLabel(n);
      labelText[i] = text.length > 36 ? text.slice(0, 34).trim() + "…" : text;
    }
    for (i = 0; i < N; i++) {
      var g = nodes[i].group;
      HIDE[i] = v.groupNode.has(g) && nodes[i].type !== "Group" && !v.openGroups.has(g) ? 1 : 0;
    }
    var ES = v.ES = new Int32Array(E), EE = v.EE = new Int32Array(E), EST = v.EST = new Uint8Array(E), ETY = v.ETY = new Uint8Array(E);
    var EQ = v.EQ = new Int32Array(E).fill(-1);
    v.NPR = new Uint8Array(N); v.NPROB = new Uint8Array(N);
    var degree = new Int32Array(N + 1);
    for (var e = 0; e < E; e++) {
      var s = v.byId.get(edges[e].source), t = v.byId.get(edges[e].target);
      if (s === undefined || t === undefined) { ES[e] = -1; continue; }
      ES[e] = s; EE[e] = t; EST[e] = EDGE_STATE[edges[e].state] || 0;
      ETY[e] = EDGE_TYPE[edges[e].type] || 0;
      if (edges[e].queue && v.byId.has(edges[e].queue)) EQ[e] = v.byId.get(edges[e].queue);
      degree[s]++; degree[t]++;
    }
    for (i = 0; i < N; i++) if (FL[i] & FLAG.pending) v.NPR[i] = 1; // waits; its priority comes with the queue's detail
    var adjStart = v.adjStart = new Int32Array(N + 1);
    for (i = 0; i < N; i++) adjStart[i + 1] = adjStart[i] + degree[i];
    var adjList = v.adjList = new Int32Array(adjStart[N]);
    var fill = adjStart.slice(0, N);
    for (e = 0; e < E; e++) {
      if (ES[e] < 0) continue;
      adjList[fill[ES[e]]++] = e;
      adjList[fill[EE[e]]++] = e;
    }
    var CELL = v.CELL = Math.max(24, v.maxSize * 2);
    for (i = 0; i < N; i++) {
      var key = Math.floor(X[i] / CELL) * 65536 + Math.floor(Y[i] / CELL);
      var cell = v.grid.get(key);
      if (cell) cell.push(i); else v.grid.set(key, [i]);
    }
    v.bySize = null; v.normLabels = null;
    v.measureRings();
    v.readColors();
  };

  // The frame of the map is what is on it (the orb, the notes; files and agents
  // only when shown, the queue never), and each community's centre and reach, for
  // its name. "See everything" fills about 84% of the free area with that frame.
  v.measureRings = function () {
    var sec = new Map(), N = v.N, X = v.X, Y = v.Y, R = v.R, nodes = v.nodes;
    var box = v.box = { x0: -ORB, y0: -ORB, x1: ORB, y1: ORB * 1.7 }, rFit = ORB;
    for (var i = 0; i < N; i++) {
      if (v.HIDE[i] || v.isQueue(i) || (v.isContext(i) && !v.filters.context)) continue;
      var r = R[i];
      box.x0 = Math.min(box.x0, X[i] - r); box.x1 = Math.max(box.x1, X[i] + r);
      box.y0 = Math.min(box.y0, Y[i] - r); box.y1 = Math.max(box.y1, Y[i] + r);
      rFit = Math.max(rFit, Math.hypot(X[i], Y[i]) + r);
      if (nodes[i].type === "Agent") continue;
      var s = sec.get(nodes[i].sector) || { name: nodes[i].sector, sx: 0, sy: 0, n: 0, members: [] };
      s.sx += X[i]; s.sy += Y[i]; s.n++; s.members.push(i);
      sec.set(s.name, s);
    }
    v.rFit = rFit;
    v.sectors = Array.from(sec.values()).map(function (s) {
      var x = s.sx / s.n, y = s.sy / s.n, reach = 0;
      s.members.forEach(function (i) { reach = Math.max(reach, Math.hypot(X[i] - x, Y[i] - y) + R[i]); });
      return { name: s.name, x: x, y: y, r: reach, n: s.n, members: s.members };
    });
  };

  // A queue item is not drawn: it becomes a line between the notes it is about
  // (shown only when a question or a click asks for it) and a ring on each of them.
  v.pairLines = function () {
    var types = new Map(), about = new Map();
    v.nodes.forEach(function (n) { types.set(n.id, n.type); });
    v.edges.forEach(function (e) {
      if (e.type !== "ABOUT" || types.get(e.source) !== "Resolution") return;
      if (!about.has(e.source)) about.set(e.source, []);
      about.get(e.source).push(e.target);
    });
    about.forEach(function (ends, rid) {
      for (var k = 1; k < ends.length; k++) {
        v.edges.push({ id: "pair:" + rid + ":" + k, source: ends[0], target: ends[k], type: "PAIR", state: "normal", queue: rid });
      }
    });
  };
  // the other end of an edge seen from a node
  v.other = function (e, i) { return v.ES[e] === i ? v.EE[e] : v.ES[e]; };
}
