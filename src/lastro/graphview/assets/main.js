/* Lastro graph: mount the map of a notebook into an element.
 *
 *   import { mountGraph } from "./main.js";
 *   const graph = mountGraph(el, {
 *     data,        graph-data contract v1 (the skeleton: nodes, edges, notebook)
 *     details,     {group: detail} or (group) => detail | Promise<detail>; omitted on the
 *                  static page, where data/detail-<group>.js come in by script tag
 *     lang,        "pt" | "en" (default: the page's <html lang>)
 *     theme,       "dark" | "light" | null (null follows the system); set as data-theme on the block
 *     icons,       URL of lastro/brand/icons.svg, e.g. "/brand/icons.svg" (default "": the
 *                  page holds the symbols inline, as the static page does)
 *     sectors,     {sector: name a person reads} (optional)
 *     hash,        true on the static page: #node=<id> and #ask=<question> in the URL
 *     embedded,    true inside a host that has its own name, theme switch, questions and note
 *                  panel (lastro app): the block leaves those out and a click only calls onSelect
 *     counts,      {waiting, blocking} the host already counts (the app counts its cards); without
 *                  it the map counts the queue items that still wait (open or deferred)
 *     twins,       {queue item id: id of the item that leads its case}: the queue lists a case once
 *     queue,       [{id, notebook, priority, kind, proposal, about}] every case of the host's queue
 *                  (the app's cards): the queue panel and list show them all, a case of another
 *                  notebook (not on this map) with that notebook's name
 *     onElsewhere(item)        a case of another notebook was picked: the host opens it there
 *     onOpenFile(path, line)   open a file at a line; with it, panels show "open in the file"
 *     onSelect(id)             a note was selected (id), or the selection was cleared (null)
 *     onDecide(item)           a queue item {id, priority, kind, proposal, about, command};
 *                              with it, panels show a "Decide" button
 *     onContextMenu({id, x, y}) the right button (or the menu key) on the map: the note under it (or null)
 *                              and the point on the page; the browser's own menu never opens there
 *   });
 *   graph.focus(id); graph.clear(); graph.setQuestion("conflict"); graph.setTheme("dark"); graph.destroy();
 *   graph.focus(id, {quiet: true});   the note in focus without onSelect (the host opens nothing)
 *   graph.setCover({right, bottom});  the host's own drawer over the map, in px from its edges
 *   graph.glide({ms, ease, anim});    how the host's next change of room moves (its drawer's duration and
 *                                     curve; ease a function of 0..1 or a CSS timing function; anim, the drawer's
 *                                     Animation, to slide on its very clock): the map slides with it
 *   graph.fit(); graph.toggleKey(open?); graph.canToggleKey(); graph.showContext(on); graph.contextShown()
 *
 * Questions: all, holds, always, heaviest, conflict, behind, pending.
 * Canvas 2D by hand, no library, no network. The static page (`lastro graph`) uses
 * this same function: export.py joins these modules into one classic script, so the
 * folder opens from disk with no server. Styles: lastro/brand/tokens.css and
 * fonts/fonts.css, then graph.css (the static page gets the three joined, fonts inline). */

import { STRINGS, iconSvg } from "./strings.js";
import { graphMarkup } from "./dom.js";
import { installState, waits, ORB } from "./state.js";
import { installTheme } from "./theme.js";
import { installCamera } from "./camera.js";
import { installBackground } from "./render/background.js";
import { installEdges } from "./render/edges.js";
import { installNodes } from "./render/nodes.js";
import { installLabels } from "./render/labels.js";
import { installOverlay } from "./render/overlay.js";
import { installFrame } from "./render/frame.js";
import { installQuestions, PRESETS } from "./questions.js";
import { installFocus } from "./focus.js";
import { installPanels } from "./panels.js";
import { installQueue } from "./queue.js";
import { installTree } from "./tree.js";
import { installInteraction } from "./interaction.js";
import { clock, ENTRY } from "./motion.js";

var mounted = 0;

export function mountGraph(el, opts) {
  opts = opts || {};
  var html = document.documentElement;
  var lang = opts.lang === "pt" || opts.lang === "en" ? opts.lang : /^pt/i.test(html.lang || "") ? "pt" : "en";
  var v = { el: el, opts: opts, LANG: lang, T: STRINGS[lang], p: "lg" + (++mounted) + "-", dead: false, sectorNames: opts.sectors || {} };
  var cleanups = [], ids = {}, sprite = typeof opts.icons === "string" ? opts.icons : "";
  v.icon = function (icon, cls) { return iconSvg(sprite, icon, cls); };
  el.innerHTML = graphMarkup(v.p, v.icon, !!opts.embedded); // constant markup, no data in it
  v.root = el.firstElementChild;
  v.$ = function (id) { return ids[id] || (ids[id] = v.root.querySelector("#" + v.p + id)); };
  v.listen = function (target, type, fn, o) { target.addEventListener(type, fn, o); cleanups.push(function () { target.removeEventListener(type, fn, o); }); };
  v.addCleanup = function (fn) { cleanups.push(fn); };
  v.announce = function (text) { var live = v.$("live"); live.textContent = ""; setTimeout(function () { live.textContent = text; }, 30); };
  function message(text) { var box = v.$("message"); box.hidden = false; box.replaceChildren(document.createTextNode(text)); }
  var T = v.T;

  v.root.querySelectorAll("[data-t]").forEach(function (node) {
    var value = T[node.getAttribute("data-t")];
    if (typeof value === "string") node.textContent = value;
  });
  [["btn-theme", T.theme], ["z-in", T.zoomIn], ["z-out", T.zoomOut], ["z-fit", T.fit], ["p-close", T.close], ["q-close", T.close], ["btn-side", T.filters], ["key-btn", T.howToRead]]
    .forEach(function (pair) { v.$(pair[0]).setAttribute("title", pair[1]); });
  v.$("q").setAttribute("placeholder", T.searchPh);
  v.$("tree-q").setAttribute("placeholder", T.treeFilter);
  v.$("q-kicker").textContent = opts.onDecide ? T.queueKickerApp : T.queueKicker;
  if (opts.embedded) { // the host shows these itself: never two of them on screen
    v.root.querySelector(".brand").hidden = true;
    v.$("btn-theme").hidden = true;
    v.$("h-ask").parentNode.hidden = true;
    v.root.setAttribute("data-embedded", "");
    v.$("stage").setAttribute("aria-label", T.mapRegion);
  }
  // the theme is always a data-theme on the block; with none given it follows the system
  v.followSystem = !(opts.theme === "dark" || opts.theme === "light");
  v.root.setAttribute("data-theme", v.followSystem ? (window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light") : opts.theme);

  var G = v.G = opts.data;
  v.canvas = v.$("map"); v.overlay = v.$("overlay"); v.labelCanvas = v.$("labels");
  v.ctx = v.canvas.getContext && v.canvas.getContext("2d");
  var api = { focus: function () {}, clear: function () {}, setQuestion: function () {}, setTheme: function () {}, setCover: function () {}, glide: function () {},
    fit: function () {}, toggleKey: function () { return false; }, canToggleKey: function () { return false; }, showContext: function () {}, contextShown: function () { return false; },
    destroy: function () { el.replaceChildren(); } };
  if (!G || !Array.isArray(G.nodes) || !Array.isArray(G.edges)) { message(T.noData); return api; }
  if (!v.ctx) { message(T.noCanvas); return api; }
  v.octx = v.overlay.getContext("2d"); v.lctx = v.labelCanvas.getContext("2d");

  [installState, installTheme, installCamera, installBackground, installEdges, installNodes, installLabels, installOverlay,
    installFrame, installQuestions, installFocus, installPanels, installQueue, installTree, installInteraction].forEach(function (install) { install(v); });

  // --- start -----------------------------------------------------------------
  // a queue item already decided is history, not the queue: it neither counts nor rings a note
  var decided = new Set();
  v.nodes = G.nodes.filter(function (n) { if (n.type === "Resolution" && !waits(n)) { decided.add(n.id); return false; } return true; });
  v.edges = G.edges.filter(function (e) { return !decided.has(e.source) && !decided.has(e.target); });
  v.pairLines();
  v.assignFamilies(v.nodes);
  v.rebuild();
  v.computeHubs();
  var N = v.N;
  v.rich = N <= 4000; // a giant map starts flat: one fill per note, no sprites
  html.setAttribute("data-quality", v.rich ? "rich" : "flat");
  for (var i0 = 0; i0 < N; i0++) { v.VT[i0] = v.V0[i0] = v.VC[i0] = v.HIDE[i0] ? 0 : 1; }
  v.openPanel(null);
  v.buildControls();
  v.buildLegend();
  v.buildKey();
  v.applyFilters();
  v.buildTree();
  for (i0 = 0; i0 < N; i0++) { v.V0[i0] = v.VC[i0] = v.VT[i0]; v.VS[i0] = 0; } // the opening below does the arriving

  // the opening: the map opens from the notebook outwards, the orb first, then each
  // note by its distance from it; then the names. No line until a question asks for one.
  var t0s = v.entryT0 = clock();
  for (i0 = 0; i0 < N; i0++) {
    var reachOf = Math.hypot(v.X[i0], v.Y[i0]) / Math.max(1, v.rFit);
    v.ENT[i0] = t0s + 0.08 + Math.min(1, reachOf) * 0.7 + v.ANG[i0] * 0.06;
  }
  v.entranceEnd = t0s + 0.08 + 0.7 + 0.06 + 0.62;
  v.edgesIn = { at: t0s + ENTRY.edgesAt, len: ENTRY.edgesFor };
  v.labelsAt = t0s + Math.min(ENTRY.labelsAt, v.entranceEnd - t0s - 0.2);
  v.schedule(Math.max(v.entranceEnd, v.labelsAt + 0.3));

  v.$("notebook").textContent = G.notebook;
  if (opts.hash) document.title = "Lastro · " + G.notebook;
  v.summarise();
  // embedded, the host shows the questions in its top bar; on the static page they are in the left column
  v.canvas.setAttribute("aria-label", (opts.embedded ? T.canvasLabelApp : T.canvasLabel)(v.noteCount()));
  // the queue's detail is small and says what blocks: it comes at once, not on a click
  var queueGroups = new Set();
  v.nodes.forEach(function (n) { if (n.type === "Resolution") queueGroups.add(n.group); });
  queueGroups.forEach(function (g) { v.ensureGroup(g, v.applyQueue); });

  v.resize();
  v.cam.k = v.tgt.k * 0.88; // the camera arrives with the rings and settles on its spring
  var t0 = performance.now();
  v.updateValues(t0 / 1000);
  v.draw(t0);
  html.setAttribute("data-draw-ms", (performance.now() - t0).toFixed(1));
  html.setAttribute("data-first-draw-ms", String(Math.round(performance.now())));
  html.setAttribute("data-nodes", String(N));
  html.setAttribute("data-edges", String(v.E));
  if (performance.memory) html.setAttribute("data-js-heap-mb", (performance.memory.usedJSHeapSize / 1048576).toFixed(1));
  v.kick();
  // the brand fonts may arrive after the first drawing: measure the names again then
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { if (!v.dead) { v.labelW.fill(-1); v.kick(); } });
  if (window.ResizeObserver) {
    var ro = new ResizeObserver(function () { if (!v.dead) v.resize(); });
    ro.observe(v.$("stage"));
    cleanups.push(function () { ro.disconnect(); });
  } else v.listen(window, "resize", v.resize);

  function fromHash() {
    var ask = /^#ask=([a-z]+)$/.exec(location.hash || ""); // a link to a question: #ask=pending
    if (ask && PRESETS.indexOf(ask[1]) >= 0) { v.setPreset(ask[1]); return; }
    var m = /^#node=(.+)$/.exec(location.hash || "");
    if (!m) return;
    var i = v.byId.get(decodeURIComponent(m[1]));
    if (i !== undefined && i !== v.selected) v.select(i, { focus: true });
  }
  if (opts.hash) { v.listen(window, "hashchange", fromHash); fromHash(); }

  return {
    focus: function (id, o) { var i = v.byId.get(id); if (i !== undefined && !v.dead) v.select(i, { focus: true, quiet: !!(o && o.quiet) }); },
    // the whole map in view, on the same trip as a note (QA-2026-12-10 F-02, F-03)
    fit: function () { if (!v.dead) v.fitAll(); },
    // the key (legend) shown or put away, when the block can (panels.js gives v.toggleKey)
    toggleKey: function (open) { if (v.dead || typeof v.toggleKey !== "function") return false; v.toggleKey(open); return true; },
    canToggleKey: function () { return typeof v.toggleKey === "function"; },
    // files and agents on the map, as the filter's own switch does
    showContext: function (on) {
      var box = v.$("f-context");
      if (v.dead || !box || box.checked === !!on) return;
      box.checked = !!on;
      box.dispatchEvent(new Event("change"));
    },
    contextShown: function () { return !!v.filters.context; },
    glide: function (timing) { if (!v.dead) v.glide(timing); },
    clear: function () { if (!v.dead) v.clearSelection(); },
    setQuestion: function (q) { if (!v.dead) v.setPreset(q); },
    setTheme: function (t) { if (!v.dead) v.setTheme(t); },
    destroy: function () {
      if (v.dead) return;
      v.dead = true;
      if (v.raf) cancelAnimationFrame(v.raf);
      v.stopHover();
      cleanups.forEach(function (fn) { fn(); });
      el.replaceChildren();
    },
    // the host's own drawer over the map, in px from the map's right and bottom edges: the camera keeps
    // the selected note in the part left in view and no card goes under it
    setCover: function (cover) { if (!v.dead) v.setCover(cover || {}); },
    // for tests: what is on screen now (cards drawn, the hover card marked, the layers)
    inspect: function () {
      var cam = v.cam;
      return {
        cards: v.cardRects.slice(), selected: v.selected >= 0 ? v.nodes[v.selected].id : null,
        hovered: v.hovered >= 0 ? v.nodes[v.hovered].id : null,
        marked: v.marked >= 0 ? v.nodes[v.marked].id : null, // the note the overlay marks as under the pointer
        blocked: v.blocked.slice(), // what no card may cover: the controls, the panels, the host's drawer
        // the notes tied to the selected one: a hover card covers their names only when every place would
        tied: v.selected < 0 ? [] : Array.from({ length: v.adjStart[v.selected + 1] - v.adjStart[v.selected] }, function (_, k) {
          return v.nodes[v.other(v.adjList[v.adjStart[v.selected] + k], v.selected)].id; }),
        size: { w: v.W, h: v.H }, cover: { right: v.cover.right, bottom: v.cover.bottom },
        orb: { x: v.W / 2 - cam.x * cam.k, y: v.H / 2 - cam.y * cam.k, r: ORB * 0.4 * cam.k },
        layers: Array.from(v.$("stage").querySelectorAll("canvas")).map(function (c) { return c.className; }),
        alerts: v.ALERTS.map(function (i) { return { id: v.nodes[i].id, rank: v.NPR[i] }; }),
        queue: v.queueEntries().map(function (q) { return q.id; }),
        lit: Array.from({ length: v.N }, function (_, i) { return i; }).filter(function (i) { return v.nodeBucket[i] >= 0 && v.AL[i] > 0.2 && v.EC[i] > 0.5; })
          .map(function (i) { return { id: v.nodes[i].id, x: v.SX[i], y: v.SY[i], r: v.SR[i] }; }),
        // every point drawn, lit or stepped back: what a card must leave in sight
        dots: Array.from({ length: v.N }, function (_, i) { return i; }).filter(function (i) { return v.nodeBucket[i] >= 0 && v.AL[i] > 0.02; })
          .map(function (i) { return { id: v.nodes[i].id, x: v.SX[i], y: v.SY[i], r: v.SR[i] }; })
      };
    },
    // for tests: where a note is on the canvas, in pixels from its top left corner
    where: function (id) { var i = v.byId.get(id); return i === undefined ? null : { x: v.SX[i], y: v.SY[i], r: v.SR[i] }; }
  };
}
