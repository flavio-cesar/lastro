/* The hand on the map: pointer, touch (drag, pinch), wheel, keys, and the small
 * tip by the pointer. The tip never repeats a card: when the note under the
 * pointer already wears its card, the tip stays hidden. */

import { h, clamp } from "./dom.js";
import { ORB, humanLabel } from "./state.js";
import { TILT } from "./camera.js";

export function installInteraction(v) {
  var canvas = v.canvas, tip = v.$("tip"), pointers = new Map(), drag = null, pinch = null, searchTimer = 0, treeTimer = 0;
  v.tipNode = -1; v.tipPoint = null;

  function hitTest(px, py) {
    var cam = v.cam, k = cam.k, wx = (px - v.W / 2) / k + cam.x, wy = (py - v.H / 2) / (k * TILT) + cam.y;
    var tol = 5 / k, reach = v.maxSize + tol + 2 / k, CELL = v.CELL;
    var c0 = Math.floor((wx - reach) / CELL), c1 = Math.floor((wx + reach) / CELL);
    var r0 = Math.floor((wy - reach) / CELL), r1 = Math.floor((wy + reach) / CELL);
    var best = -1, bestD = Infinity;
    for (var cx = c0; cx <= c1; cx++) for (var cy = r0; cy <= r1; cy++) {
      var cell = v.grid.get(cx * 65536 + cy);
      if (!cell) continue;
      for (var j = 0; j < cell.length; j++) {
        var i = cell[j];
        if (v.VT[i] < 0.5 || v.HIDE[i]) continue;
        var d = Math.hypot(v.X[i] - wx, (v.Y[i] - wy) * TILT) - Math.max(v.R[i], 1.6 / k) - tol;
        if (d <= 0 && d < bestD) { bestD = d; best = i; }
      }
    }
    return best;
  }
  v.hitTest = hitTest;

  // --- the tip -------------------------------------------------------------------
  function showTip(i, p) {
    var n = v.nodes[i];
    tip.replaceChildren(h("b", { text: humanLabel(n) }), h("span", { text: n.type === "Group" ? v.T.groupHint : v.statusText(n) }));
    tip.hidden = false;
    tip.style.left = "0px"; tip.style.top = "0px"; // measured where nothing squeezes it
    // small and just above the pointer, so the notes around stay in sight; never over a card (the
    // selected note's first): the corners round the pointer in turn, the first that is free and on screen
    var w = tip.offsetWidth, hh = tip.offsetHeight, cards = v.cardRects.slice(), best = null;
    if (v.selected >= 0) { var sr = v.SR[v.selected] + 6; cards.push({ x: v.SX[v.selected] - sr, y: v.SY[v.selected] - sr, w: sr * 2, h: sr * 2 }); } // and off the selected note
    var spots = [[p.x + 12, p.y - hh - 10], [p.x - w - 12, p.y - hh - 10], [p.x + 12, p.y + 16], [p.x - w - 12, p.y + 16]], more = [];
    cards.forEach(function (c) { // a card in the way: just above it or just below it, nearest the pointer first
      [c.y - hh - 6, c.y + c.h + 6].forEach(function (y) { if (Math.abs(y + hh / 2 - p.y) < 120) more.push([p.x + 12, y], [p.x - w - 12, y]); });
    });
    more.sort(function (a, b) { return Math.abs(a[1] + hh / 2 - p.y) - Math.abs(b[1] + hh / 2 - p.y); });
    spots = spots.concat(more);
    var inside = function (s) { return s[0] >= 6 && s[0] + w <= v.W - 6 && s[1] >= 6 && s[1] + hh <= v.H - 6; };
    var clear = function (s) {
      return cards.every(function (c) { return s[0] + w <= c.x || c.x + c.w <= s[0] || s[1] + hh <= c.y || c.y + c.h <= s[1]; });
    };
    for (var k = 0; k < spots.length && !best; k++) if (inside(spots[k]) && clear(spots[k])) best = spots[k];
    if (!best) { // no free corner: keep at least off the selected note's card
      var mine = v.selected >= 0 ? cards.filter(function (c) { return c.id === v.nodes[v.selected].id; }) : [];
      best = spots.filter(function (s) {
        return inside(s) && mine.every(function (c) { return s[0] + w <= c.x || c.x + c.w <= s[0] || s[1] + hh <= c.y || c.y + c.h <= s[1]; });
      })[0] || [clamp(spots[0][0], 6, v.W - w - 6), clamp(spots[0][1] < 6 ? spots[2][1] : spots[0][1], 6, v.H - hh - 6)];
    }
    tip.style.left = best[0] + "px"; tip.style.top = best[1] + "px";
  }
  v.hideTip = function () { tip.hidden = true; };
  // one of the two, never both: the card when the note has one, else the tip
  v.syncTip = function () {
    var i = v.tipNode;
    if (i < 0 || i !== v.hovered || !v.tipPoint || v.hasCard(i)) { v.hideTip(); return; }
    // nothing selected: the note under the pointer is about to be focused and wear its card,
    // so the tip waits out the short hover intent instead of flashing before the card
    if (v.selected < 0 && i !== v.hoverI && !v.isQueue(i)) { v.hideTip(); return; }
    showTip(i, v.tipPoint);
  };

  // --- pointer -------------------------------------------------------------------
  function point(ev) { var r = canvas.getBoundingClientRect(); return { x: ev.clientX - r.left, y: ev.clientY - r.top }; }
  v.listen(canvas, "pointerdown", function (ev) {
    canvas.setPointerCapture(ev.pointerId);
    pointers.set(ev.pointerId, point(ev));
    if (pointers.size === 1) { var p = point(ev); drag = { x: p.x, y: p.y, cx: v.cam.x, cy: v.cam.y, moved: 0 }; }
    else if (pointers.size === 2) {
      var pts = Array.from(pointers.values()), cam = v.cam;
      var mx = (pts[0].x + pts[1].x) / 2, my = (pts[0].y + pts[1].y) / 2;
      pinch = { d: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1, k: cam.k, wx: (mx - v.W / 2) / cam.k + cam.x, wy: (my - v.H / 2) / (cam.k * TILT) + cam.y };
      drag = null;
    }
  });
  v.listen(canvas, "pointermove", function (ev) {
    var p = point(ev), cam = v.cam, tgt = v.tgt;
    if (pointers.has(ev.pointerId)) pointers.set(ev.pointerId, p);
    if (pinch && pointers.size >= 2) {
      var pts = Array.from(pointers.values());
      var d = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
      var mx = (pts[0].x + pts[1].x) / 2, my = (pts[0].y + pts[1].y) / 2, base = v.fitK();
      v.camV.x = v.camV.y = v.camV.z = 0;
      cam.k = tgt.k = clamp(pinch.k * d / pinch.d, base * 0.5, base * 60);
      cam.x = tgt.x = pinch.wx - (mx - v.W / 2) / cam.k;
      cam.y = tgt.y = pinch.wy - (my - v.H / 2) / (cam.k * TILT);
      v.userMoved = true; v.kick();
      return;
    }
    if (drag) {
      var dx = p.x - drag.x, dy = p.y - drag.y, para = v.para;
      drag.moved = Math.max(drag.moved, Math.abs(dx) + Math.abs(dy));
      if (drag.moved > 4) {
        canvas.classList.add("dragging");
        cam.x = tgt.x = drag.cx - dx / cam.k; cam.y = tgt.y = drag.cy - dy / (cam.k * TILT); v.camV.x = v.camV.y = v.camV.z = 0;
        para.tx = clamp(para.tx - (p.x - (drag.lx || p.x)) * 0.9, -12, 12); para.ty = clamp(para.ty - (p.y - (drag.ly || p.y)) * 0.9, -12, 12);
        drag.lx = p.x; drag.ly = p.y;
        v.userMoved = true; v.tipNode = -1; v.hideTip(); v.kick();
      }
      return;
    }
    var hit = hitTest(p.x, p.y), changed = hit !== v.hovered;
    if (changed) {
      v.hovered = hit; canvas.classList.toggle("over", hit >= 0); v.kickOverlay(); v.hoverIntent(hit);
      if (v.selected >= 0) v.kick(); // with a note selected, the one under the pointer gets its card in the next drawing
    }
    v.tipNode = hit; v.tipPoint = p;
    // the card of the note under the pointer comes with the next drawing, which decides
    // between card and tip; deciding here would show the tip for the one frame before the
    // card is drawn. Once decided, a tip (only where no card fits) follows the pointer.
    if (hit >= 0 && v.selected >= 0 && !changed) v.syncTip(); else v.hideTip();
  });
  function endPointer(ev) {
    var wasDrag = drag, p = point(ev);
    pointers.delete(ev.pointerId);
    if (pointers.size < 2) pinch = null;
    if (pointers.size !== 0) return;
    canvas.classList.remove("dragging");
    drag = null;
    if (!(wasDrag && wasDrag.moved <= 4 && ev.type === "pointerup")) return;
    var hit = hitTest(p.x, p.y), cam = v.cam;
    var onOrb = Math.hypot(p.x - (v.W / 2 - cam.x * cam.k), p.y - (v.H / 2 - cam.y * cam.k)) < ORB * 0.9 * cam.k;
    if (hit >= 0) v.select(hit, { focus: true });
    else if (onOrb) v.setPreset("all"); // the notebook itself: back to everything
    else { v.clearSelection(); if (v.$("queue").hasAttribute("data-open")) v.openPanel(null); }
    v.$("side").removeAttribute("data-open");
  }
  v.listen(canvas, "pointerup", endPointer);
  v.listen(canvas, "pointercancel", endPointer);
  v.listen(canvas, "pointerleave", function () {
    if (drag) return;
    var had = v.hovered >= 0;
    v.hovered = -1; v.tipNode = -1; v.hideTip(); v.kickOverlay(); v.hoverIntent(-1);
    if (had && v.selected >= 0) v.kick();
  });
  v.listen(canvas, "wheel", function (ev) {
    ev.preventDefault();
    var p = point(ev), unit = ev.deltaMode === 1 ? 16 : ev.deltaMode === 2 ? v.H : 1;
    v.zoomAt(p.x, p.y, Math.exp(-ev.deltaY * unit * 0.0016));
  }, { passive: false });
  v.listen(canvas, "dblclick", function (ev) { var p = point(ev); v.zoomAt(p.x, p.y, 2); });
  v.listen(canvas, "keydown", function (ev) {
    var step = 80 / v.cam.k, tgt = v.tgt, W = v.W, H = v.H;
    if (ev.key === "ArrowLeft") tgt.x -= step;
    else if (ev.key === "ArrowRight") tgt.x += step;
    else if (ev.key === "ArrowUp") tgt.y -= step;
    else if (ev.key === "ArrowDown") tgt.y += step;
    else if (ev.key === "+" || ev.key === "=") { v.zoomAt(W / 2, H / 2, 1.4); return; }
    else if (ev.key === "-") { v.zoomAt(W / 2, H / 2, 1 / 1.4); return; }
    else if (ev.key === "0") { v.fit(); return; }
    else return;
    ev.preventDefault(); v.userMoved = true; v.kick();
  });

  // --- buttons, search, keys ---------------------------------------------------------
  var $ = v.$;
  v.listen($("z-in"), "click", function () { v.zoomAt(v.W / 2, v.H / 2, 1.5); });
  v.listen($("z-out"), "click", function () { v.zoomAt(v.W / 2, v.H / 2, 1 / 1.5); });
  v.listen($("z-fit"), "click", function () { v.userMoved = false; v.fit(); });
  v.listen($("p-close"), "click", function () { v.clearSelection(); canvas.focus({ preventScroll: true }); });
  v.listen($("q-close"), "click", function () { v.openPanel(null); $("btn-queue").focus(); });
  v.listen($("btn-queue"), "click", function () { if ($("queue").hasAttribute("data-open")) v.openPanel(null); else v.openQueue(); });
  v.listen($("btn-side"), "click", function () {
    var side = $("side"), open = !side.hasAttribute("data-open");
    if (open) side.setAttribute("data-open", ""); else side.removeAttribute("data-open");
    $("btn-side").setAttribute("aria-expanded", open ? "true" : "false");
  });
  v.listen($("key-btn"), "click", function () {
    var open = !$("key").hasAttribute("data-open");
    $("key").toggleAttribute("data-open", open);
    $("key-btn").setAttribute("aria-expanded", open ? "true" : "false");
    v.kick(); // the names step aside from the key, or take the room back
  });
  v.listen($("btn-theme"), "click", function () { v.setTheme(v.isDark() ? "light" : "dark", true); });
  if (window.matchMedia) v.listen(window.matchMedia("(prefers-color-scheme: dark)"), "change", function () { v.systemChanged(); });
  var q = $("q");
  v.listen(q, "input", function () { clearTimeout(searchTimer); searchTimer = setTimeout(v.runSearch, 110); });
  v.listen(q, "keydown", function (ev) {
    if (ev.key === "ArrowDown") { ev.preventDefault(); v.moveSearch(1); }
    else if (ev.key === "ArrowUp") { ev.preventDefault(); v.moveSearch(-1); }
    else if (ev.key === "Enter") { ev.preventDefault(); v.searchPick(); }
    else if (ev.key === "Escape") { q.value = ""; v.runSearch(); }
  });
  v.listen(q, "blur", function () { setTimeout(function () { $("q-list").hidden = true; q.setAttribute("aria-expanded", "false"); q.removeAttribute("aria-activedescendant"); }, 120); });
  v.listen($("tree-q"), "input", function () { clearTimeout(treeTimer); treeTimer = setTimeout(v.filterTree, 120); });
  // page keys, only while this graph is on screen: "/" goes to the search, Escape steps back.
  // A host may keep the graph in a screen it hides (visibility, inert) behind another tab: not on screen.
  function onScreen() {
    var root = v.root;
    if (!root.isConnected || !root.offsetParent || root.closest("[inert]")) return false;
    return !root.checkVisibility || root.checkVisibility({ visibilityProperty: true });
  }
  v.onScreen = onScreen;
  v.listen(document, "keydown", function (ev) {
    if (!onScreen()) return;
    var typing = /^(INPUT|SELECT|TEXTAREA)$/.test((ev.target && ev.target.tagName) || "");
    if (ev.key === "/" && !typing) { ev.preventDefault(); q.focus(); return; }
    if (ev.key === "Escape" && !typing) {
      if ($("queue").hasAttribute("data-open")) { v.openPanel(null); $("btn-queue").focus(); }
      else if (v.selected >= 0) { v.clearSelection(); canvas.focus({ preventScroll: true }); }
      else if ($("side").hasAttribute("data-open")) $("side").removeAttribute("data-open");
    }
  });
  v.addCleanup(function () { clearTimeout(searchTimer); clearTimeout(treeTimer); });
}
