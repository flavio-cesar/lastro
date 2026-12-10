/* Focus: a click keeps a note, the pointer takes a quick look. The sequence of a
 * click: the note pulses and the camera sets off; each link grows out of the note;
 * the neighbour at its end lights up and swells a little. Also where a group's
 * detail comes from (a script tag on the static page, the host in the app). */

import { clock } from "./motion.js";
import { catOf } from "./state.js";

const GROUP_NAME = /^[a-z0-9][a-z0-9-]*$/;

export function installFocus(v) {
  v.selected = -1; v.hovered = -1; v.hoverI = -1; v.focusT = 0; v.selT = -1;
  v.searchSet = null; v.searchList = []; v.fromQueue = false;
  var loading = {}, missing = {}, hoverTimer = 0;
  var given = v.opts.details;
  // where details live: the host's object or function in the app, window.LASTRO_DETAILS on the static page
  v.DETAILS = given && typeof given === "object" ? given : typeof given === "function" ? {}
    : (window.LASTRO_DETAILS = window.LASTRO_DETAILS || {});

  v.ensureGroup = function (group, done) {
    var DETAILS = v.DETAILS;
    if (DETAILS[group]) { done(DETAILS[group]); return; }
    if (missing[group] || !GROUP_NAME.test(group) || (given && typeof given === "object")) { done(null); return; }
    if (loading[group]) { loading[group].push(done); return; }
    loading[group] = [done];
    var finish = function () {
      var waiting = loading[group];
      delete loading[group];
      if (v.dead) return;
      if (!DETAILS[group]) missing[group] = true;
      waiting.forEach(function (fn) { fn(DETAILS[group] || null); });
    };
    if (typeof given === "function") { // the app hands a group over, at once or later
      Promise.resolve().then(function () { return given(group); })
        .then(function (d) { if (d) DETAILS[group] = d; finish(); }, finish);
      return;
    }
    var script = document.createElement("script");
    script.src = "data/detail-" + group + ".js";
    script.onload = script.onerror = function () { script.remove(); finish(); };
    document.head.appendChild(script);
  };

  // when the link to the n-th neighbour starts growing, after the camera has set off
  v.linkStart = function (order) { return v.focusT + (v.selected >= 0 ? 0.12 : 0.04) + Math.min(order, 10) * (v.selected >= 0 ? 0.035 : 0.02); };
  v.ping = function (i, at) { v.PING[i] = at; if (at + 0.8 > v.pingUntil) v.pingUntil = at + 0.8; v.schedule(at + 0.8); };

  // Hover works like a quick look: after a short intent (so passing over the map
  // does not flicker), the note under the pointer and its neighbours stay lit,
  // their links grow out, and the rest steps back. A click keeps it; leaving
  // lets everything come back on the same spring.
  // The note under the pointer wears its card once that intent has passed (labels.js), selected
  // note or not, so the card and the quick look arrive in the same frame.
  // `now`: the pointer came straight from another note (QA-2026-12-09-407): no intent to wait out. Leaving a
  // note for the empty map, its card stays for the same 160 ms the quick look does, then both go.
  v.hoverCard = -1; v.marked = -1;
  v.hoverIntent = function (i, now) {
    clearTimeout(hoverTimer);
    var land = function () {
      if (v.dead) return;
      if (i >= 0 && i === v.hovered && v.hoverCard !== i) { v.hoverCard = i; v.kick(); }
      if (i < 0 && v.hovered < 0 && v.hoverCard >= 0) { v.hoverCard = -1; v.kick(); v.kickOverlay(); }
      setHover(i);
    };
    if (now) land(); else hoverTimer = setTimeout(land, i >= 0 ? 70 : 160);
  };
  function setHover(i) {
    if (v.selected >= 0 || i === v.hoverI || (i >= 0 && v.isQueue(i))) return;
    v.hoverI = i;
    v.focusT = clock();
    var delays = new Map();
    if (i >= 0) {
      for (var j = v.adjStart[i]; j < v.adjStart[i + 1]; j++) {
        var other = v.other(v.adjList[j], i);
        if (!delays.has(other)) delays.set(other, v.linkStart(j - v.adjStart[i]) + 0.12 - v.focusT);
      }
    }
    v.setEmphasis(delays);
  }
  v.setHover = setHover;
  v.stopHover = function () { clearTimeout(hoverTimer); };

  v.select = function (i, opts) {
    opts = opts || {};
    if (i < 0 || i >= v.N) return;
    v.selected = i;
    v.hovered = -1; v.hoverCard = -1;
    v.pulse = { i: i, t: performance.now() };
    v.selT = clock(); v.focusT = v.selT; v.hoverI = -1; clearTimeout(hoverTimer);
    if (v.searchSet) { v.searchSet = null; v.searchList = []; }
    var delays = new Map();
    v.ping(i, v.selT);
    for (var j = v.adjStart[i]; j < v.adjStart[i + 1]; j++) {
      var other = v.other(v.adjList[j], i);
      var reach = v.linkStart(j - v.adjStart[i]) + 0.2;
      if (!delays.has(other)) { delays.set(other, reach - v.selT); v.ping(other, reach); }
    }
    v.applyFilters(); // its neighbours come onto the map, files included
    v.setEmphasis(delays);
    v.fromQueue = !!opts.fromQueue;
    // embedded, the host shows the note in its own drawer: the block's panel stays shut, so it is not filled
    // either (a hidden panel laid out, and a detail fetched, on every click: QA-2026-12-10 F-05)
    if (!v.opts.embedded) v.renderPanel(i);
    v.openPanel("panel");
    if (opts.focus !== false) v.focusNode(i); // after the panel opens, so the note lands beside it
    if (opts.keyboard) v.$("p-title").focus({ preventScroll: true });
    if (v.opts.hash) { try { history.replaceState(null, "", "#node=" + encodeURIComponent(v.nodes[i].id)); } catch (e) { /* file urls may refuse */ } }
    v.announce(v.T.cat[catOf(v.nodes[i])] + ": " + v.nodes[i].label);
    // quiet: the note and its neighbours in focus without the host opening it (the map's "focus on the
    // neighbours", QA-2026-12-10 F-02)
    if (v.opts.onSelect && !opts.quiet) v.opts.onSelect(v.nodes[i].id);
    v.kick();
  };

  v.clearSelection = function () {
    if (v.selected < 0 && !v.$("panel").hasAttribute("data-open")) return;
    var had = v.selected >= 0;
    v.selected = -1;
    if (v.$("panel").hasAttribute("data-open")) v.openPanel(null);
    v.applyFilters(); // the neighbours it brought along go back
    if (v.opts.hash) { try { history.replaceState(null, "", location.pathname + location.search); } catch (e) { /* ignore */ } }
    if (had && v.opts.onSelect) v.opts.onSelect(null);
  };

  v.toggleGroup = function (gi) {
    var name = v.nodes[gi].group;
    if (v.openGroups.has(name)) {
      v.openGroups.delete(name);
      v.applyFilters();
      v.renderPanel(gi);
      return;
    }
    v.ensureGroup(name, function (d) {
      if (!d || !d.members) return;
      if (!v.mergedGroups.has(name)) {
        v.mergedGroups.add(name);
        var keepId = v.nodes[gi].id;
        d.members.nodes.forEach(function (m) { if (!v.byId.has(m.id)) v.nodes.push(m); });
        d.members.edges.forEach(function (m) { v.edges.push(m); });
        v.rebuild();
        v.selected = v.byId.get(keepId);
        v.hovered = -1; v.hoverCard = -1; v.searchSet = null; v.searchList = [];
        v.applyQueue(); // the rings and the alert list follow the new indices
        v.computeHubs();
      }
      v.openGroups.add(name);
      v.applyFilters(0.45); // the notes arrive round the outer ring, from the top
      v.renderPanel(v.selected);
      if (!v.userMoved || v.cam.k < v.fitK() * 1.2) v.fit();
    });
  };
}
