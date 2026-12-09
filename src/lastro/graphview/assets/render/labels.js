/* Names, on their own canvas above the notes, the links and the focus rings, so a
 * word is never behind a point. Cards first, by importance (the note in focus,
 * then the neighbours by weight, then the hubs): when two would collide, the
 * lighter one is left out, and it shows on hover.
 * The note under the pointer always wears a card of its own, fixed right by it
 * (never further than HOVER_REACH px off its edge), with its whole name and state:
 * of the places round it, the one that covers the fewest points and cards. It may
 * cover a neighbour while the pointer is there, as any tip does, but never the
 * selected note (with its ring), its card, a control or a panel; between places that
 * cover as much, the one that touches the fewest points. With a note selected it comes last,
 * so no card already placed moves for a hover; a note that already wears a card
 * shows that same card, whole. Every point on screen that is not stepped back is
 * an obstacle for the other cards, tested as the circle it is (for the plain names,
 * every point drawn); nothing sits on the orb, the zoom buttons, the key or a panel.
 * A grid of screen cells keeps this cheap. */

import { ORB } from "../state.js";
import { ramp } from "../motion.js";
import { TILT } from "../camera.js";
import { cardText, paintCard } from "./cards.js";

const OCC = 40;
const SOLID = 0.2; // a point this visible is an obstacle for every card and name
// where a card may go round its note, as directions on the screen (degrees, 0 = right, 90 = down),
// and how far beyond its note's edge, ring by ring
const ANGLES = [0, 30, 60, 90, 120, 150, 180, -150, -120, -90, -60, -30];
const RINGS = [0, 16, 36, 60, 90];
const HOVER_RINGS = 2; // a hover card stays right by its note: the first two rings only
// the selected note and its ring (overlay.js), this far beyond its edge: no other card covers it (QA-2026-12-09-403)
const SEL_RING = 10;
const TOUCH = 3; // a card nearer than this to another note's edge touches it (QA-2026-12-09-404)
const THIN_MAX = 200; // the narrowest a hover card goes when nothing wider finds room
const DEG = Math.PI / 180;
function angleGap(a, b) { var d = Math.abs(a - b) % 360; return d > 180 ? 360 - d : d; }

export function installLabels(v) {
  var occRects = [], occGrid = new Map(), labelled = new Int32Array(0), carded = new Int32Array(0), labelPass = 0, hoverSpot = null, hoverMemo = null;
  v.cardRects = [];

  function occCells(x, y, w, hgt, visit) {
    var c1 = Math.floor((x + w) / OCC), r0 = Math.floor(y / OCC), r1 = Math.floor((y + hgt) / OCC);
    for (var c = Math.floor(x / OCC); c <= c1; c++) for (var r = r0; r <= r1; r++) if (visit(c * 8192 + r) === false) return false;
    return true;
  }
  function occAdd(x, y, w, hgt, round) { // round: 0 for a box, else 1 + the community of the circle in it
    var id = occRects.length;
    occRects.push(x, y, w, hgt, round || 0);
    occCells(x, y, w, hgt, function (key) { var cell = occGrid.get(key); if (cell) cell.push(id); else occGrid.set(key, [id]); });
  }
  function fits(x, y, w, hgt, own) { // own: circles of this community (1 + its number) do not count
    return occCells(x, y, w, hgt, function (key) {
      var cell = occGrid.get(key);
      if (!cell) return true;
      for (var q = 0; q < cell.length; q++) {
        var p = cell[q], ox = occRects[p], oy = occRects[p + 1], ow = occRects[p + 2], oh = occRects[p + 3];
        if (!(x < ox + ow && x + w > ox && y < oy + oh && y + hgt > oy)) continue;
        if (!occRects[p + 4]) return false;
        if (occRects[p + 4] === own) continue;
        // a circle: the nearest point of the rectangle to its centre must stay outside it
        var r = ow / 2, cx = ox + r, cy = oy + r;
        var nx = cx < x ? x : cx > x + w ? x + w : cx, ny = cy < y ? y : cy > y + hgt ? y + hgt : cy;
        if ((nx - cx) * (nx - cx) + (ny - cy) * (ny - cy) < r * r) return false;
      }
      return true;
    });
  }
  function occNode(n) { var r = v.SR[n] + 2; occAdd(v.SX[n] - r, v.SY[n] - r, r * 2, r * 2, 1 + (frame.ids[v.nodes[n].sector] || 0)); }
  // the line from a note to a card further out crosses no card and no point of another community
  function clearLine(x0, y0, x, y, w, hgt, own) {
    var x1 = Math.min(Math.max(x0, x), x + w), y1 = Math.min(Math.max(y0, y), y + hgt);
    var steps = Math.ceil(Math.hypot(x1 - x0, y1 - y0) / 5);
    for (var q = 0; q < steps; q++) {
      var px = x0 + (x1 - x0) * q / steps, py = y0 + (y1 - y0) * q / steps;
      if (!fits(px - 0.5, py - 0.5, 1, 1, own)) return false;
    }
    return true;
  }
  // the direction (degrees on the screen) that leads from a note out of its community
  var frame = { cx: 0, cy: 0, k: 1, sectors: {} };
  function outward(n) {
    var sec = frame.sectors[v.nodes[n].sector], ox = frame.cx, oy = frame.cy;
    if (sec) { ox = frame.cx + sec.x * frame.k; oy = frame.cy + sec.y * frame.k * TILT; }
    var dx = v.SX[n] - ox, dy = v.SY[n] - oy;
    if (dx * dx + dy * dy < 16) { dx = v.SX[n] - frame.cx; dy = v.SY[n] - frame.cy; }
    return dx || dy ? Math.atan2(dy, dx) / DEG : 0;
  }
  v.hasCard = function (i) { return i >= 0 && i < carded.length && carded[i] === labelPass; };
  v.blocked = []; // what no card may cover, the hover card included: the controls, the panels, the host's drawer
  function block(x, y, w, hgt) { v.blocked.push({ x: x, y: y, w: w, h: hgt }); occAdd(x, y, w, hgt); }

  v.drawLabels = function (ts, cx, cy, k, focus, entering, focusing) {
    var g = v.lctx, W = v.W, H = v.H, N = v.N, nodes = v.nodes, AL = v.AL, SR = v.SR, SX = v.SX, SY = v.SY, HUB = v.HUB;
    g.setTransform(v.DPR, 0, 0, v.DPR, 0, 0);
    g.clearRect(0, 0, W, H);
    v.cardRects = []; v.blocked = [];
    frame.cx = cx; frame.cy = cy; frame.k = k; frame.sectors = {}; frame.ids = {};
    v.sectors.forEach(function (s, at) { frame.sectors[s.name] = s; frame.ids[s.name] = at + 1; });
    if (labelled.length !== N) { labelled = new Int32Array(N); carded = new Int32Array(N); }
    labelPass++;
    occRects.length = 0; occGrid.clear();
    // the zoom buttons, the key and its button, where they are on the stage (the canvas fills it), with a margin
    ["zoom", "key", "key-btn"].forEach(function (id) {
      var el = id === "zoom" ? v.zoomEl || (v.zoomEl = v.$("stage").querySelector(".zoom")) : v.$(id);
      if (el && el.offsetWidth) block(el.offsetLeft - 6, el.offsetTop - 6, el.offsetWidth + 12, el.offsetHeight + 12);
    });
    if (v.panelOpen() && W > 760) { // under the side panel, left of the host's drawer
      var pw = Math.min(400, W - v.cover.right - 24);
      block(W - v.cover.right - pw - 24, 0, pw + 24, H);
    }
    var sheet = v.sheetH();
    if (sheet) block(0, H - sheet, W, sheet); // under the bottom sheet (or the host's drawer from below)
    if (v.cover.right) block(W - v.cover.right, 0, v.cover.right, H); // under the host's drawer on the right
    var orbR = ORB * 0.86 * k; occAdd(cx - orbR, cy - orbR, orbR * 2, orbR * 2); // labels keep off the orb
    g.textBaseline = "middle"; g.lineJoin = "round";
    if (!focusing) orbName(g, cx, cy, k, ts, entering, false);
    var namesIn = ts < v.labelsAt + 0.25 ? ramp(ts, v.labelsAt, 0.25) : 1;
    if (namesIn <= 0) return;
    var FI = v.focusIndex(), j, i;
    // The note under the pointer (once the short hover intent has passed, focus.js) wears a card of its
    // own. With nothing selected it is the note in focus and its card goes first, by it; the neighbours'
    // cards find room round it. With a note selected it goes last: every other card is placed as if
    // nothing were hovered, so the selected note's card never moves for a hover.
    // (the card stays a moment after the pointer leaves its note for the empty map, so the next note's card can take
    // over with no gap: interaction.js)
    var hc = v.hoverCard;
    var HV = hc >= 0 && (hc === v.hovered || v.hovered < 0) && hc !== v.selected && v.nodeBucket[hc] >= 0 ? hc : -1;
    hoverSpot = null;
    if (HV < 0) hoverMemo = null;

    // the points on screen keep their place: no card or name covers them
    for (var d0 = 0; d0 < v.drawnCount; d0++) { var p0 = v.nodeOrder[d0]; if (AL[p0] > SOLID) occNode(p0); }
    if (HV >= 0 && v.selected < 0) { labelled[HV] = labelPass; hoverCardOf(g, HV, namesIn); }
    var cards = [];
    if (FI >= 0) {
      var near = [];
      for (j = v.adjStart[FI]; j < v.adjStart[FI + 1]; j++) { i = v.other(v.adjList[j], FI); if (near.indexOf(i) < 0 && i !== FI) near.push(i); }
      near.sort(byWeight);
      cards.push(FI);
      near.forEach(function (n) { cards.push(n); });
      if (AL[FI] <= SOLID) occNode(FI);
    } else if (v.searchSet) cards = v.searchList.slice(0, 30);
    var forced = cards.length;
    if (!v.bySize) {
      var bySize = v.bySize = new Int32Array(N);
      for (i = 0; i < N; i++) bySize[i] = i;
      var pri = function (n) { return (HUB[n] ? 1000 : 0) + (nodes[n].type === "Agent" || nodes[n].type === "Group" ? 500 : 0) + v.R[n]; };
      bySize.sort(function (a, b) { return pri(b) - pri(a) || (nodes[a].id < nodes[b].id ? -1 : 1); });
    }
    for (j = 0; j < N; j++) {
      i = v.bySize[j];
      if (!(HUB[i] || nodes[i].type === "Group")) continue;
      cards.push(i);
    }
    // at rest each community says its name first, at its outer edge; the cards then find room round it
    if (!focus) sectorNames(g, cx, cy, k, focus, namesIn);
    var shown = 0, limit = 160, ringed = v.selected < 0;
    // once the selected note has its card, its ring is an obstacle for every other card, the hover card included
    function ringOnce() {
      if (ringed) return;
      ringed = true;
      var sel = v.selected, r = SR[sel] + SEL_RING;
      if (v.nodeBucket[sel] >= 0) occAdd(SX[sel] - r, SY[sel] - r, r * 2, r * 2, -1);
    }
    for (j = 0; j < cards.length && shown < limit; j++) {
      if (j > 0) ringOnce();
      i = cards[j];
      if (labelled[i] === labelPass) continue; // a neighbour linked twice is still named once
      labelled[i] = labelPass;
      if (v.isQueue(i)) continue;
      if (AL[i] < (j < forced ? 0.2 : 0.55) || v.nodeBucket[i] < 0) continue;
      // the hovered note keeps the place its card has without the hover, and is drawn last, whole
      if (drawCard(g, i, namesIn * Math.min(1, AL[i] / 0.25), RINGS.length, i === HV)) shown++;
    }
    ringOnce();
    if (HV >= 0 && v.selected >= 0) { if (hoverCardOf(g, HV, namesIn)) shown++; }
    // Every point drawn, even stepped back, is an obstacle from here on: the plain names leave each one in sight.
    var stepped = false;
    function stepBack() {
      if (stepped) return;
      stepped = true;
      for (var d = 0; d < v.drawnCount; d++) { var dn = v.nodeOrder[d]; if (AL[dn] > 0.02 && AL[dn] <= SOLID) occNode(dn); }
    }
    if (focusing) orbName(g, cx, cy, k, ts, entering, true);
    // then plain names, only once the eye has come closer: every point drawn is an obstacle
    var closer = k > v.fitK() * 1.5;
    if (closer) {
      stepBack();
      g.font = fsPx(1) + "px " + v.FONT; g.textAlign = "left";
      for (j = 0; j < N && shown < limit; j++) {
        i = v.bySize[j];
        if (labelled[i] === labelPass) continue;
        labelled[i] = labelPass;
        if (AL[i] < 0.55 || v.nodeBucket[i] < 0 || v.isQueue(i) || SR[i] < 9) continue;
        if (v.labelW[i] < 0) v.labelW[i] = g.measureText(v.labelText[i]).width;
        var w = v.labelW[i], hh = 17, gap = SR[i] + 5, x = SX[i] + gap, y = SY[i] - hh / 2;
        var room = function (lx) { return lx >= 2 && lx + w <= W - 2 && y >= 2 && y + hh <= H - 2 && fits(lx - 2, y, w + 4, hh); };
        if (!room(x)) { x = SX[i] - gap - w; if (!room(x)) continue; }
        occAdd(x - 2, y, w + 4, hh);
        g.globalAlpha = Math.min(1, AL[i] * 1.15) * namesIn * Math.min(1, 0.3 + (SR[i] - 9) / 4);
        g.strokeStyle = v.colors.surface; g.lineWidth = 3.5; g.strokeText(v.labelText[i], x, SY[i]);
        g.fillStyle = v.colors.ink; g.fillText(v.labelText[i], x, SY[i]);
        shown++;
      }
    }
    if (focus) sectorNames(g, cx, cy, k, focus, namesIn);
    g.globalAlpha = 1;
  };
  function byWeight(a, b) { return (v.nodes[b].weight || 0) - (v.nodes[a].weight || 0) || (v.nodes[a].id < v.nodes[b].id ? -1 : 1); }
  function fsPx(n) { return v.fs[n - 1]; }

  // the notebook's name under its orb, and how many notes it holds
  // At rest it takes its place first; in focus it comes after the cards and only where
  // it covers neither a card nor a lit note. A thin ground of the field's colour keeps
  // it legible over the points around the orb.
  function orbName(g, cx, cy, k, ts, entering, focusing) {
    var born = entering ? ramp(ts, v.entryT0 + 0.3, 0.4) : 1, orbit = ORB * 0.86 * k, core = ORB * 0.4 * k;
    if (core <= 6 || born <= 0) return;
    var y = cy + orbit + 15, sub = v.T.notes(v.noteCount()), big = "650 " + fsPx(2) + "px " + v.FONT, small = fsPx(1) + "px " + v.FONT;
    g.font = big; var w = g.measureText(v.G.notebook).width;
    g.font = small; w = Math.max(w, g.measureText(sub).width, 80);
    if (focusing && !fits(cx - w / 2 - 6, y - 10, w + 12, 38)) return;
    occAdd(cx - w / 2 - 6, y - 10, w + 12, 38);
    g.globalAlpha = (focusing ? 0.55 : 1) * born;
    g.textAlign = "center"; g.strokeStyle = v.colors.surface; g.lineWidth = 3.5;
    g.font = big; g.strokeText(v.G.notebook, cx, y); g.fillStyle = v.colors.ink; g.fillText(v.G.notebook, cx, y);
    g.font = small; g.strokeText(sub, cx, y + 18); g.fillStyle = v.colors.ink2; g.fillText(sub, cx, y + 18);
    g.globalAlpha = 1;
  }

  // community names last, at the outer edge of each, where nothing else sits
  function sectorNames(g, cx, cy, k, focus, namesIn) {
    var W = v.W, H = v.H;
    g.font = "600 " + fsPx(1) + "px " + v.FONT; g.textAlign = "center";
    v.sectors.forEach(function (s) {
      if (s.n < 3 || s.name === "agents") return;
      if (!s.members.some(function (m) { return v.VT[m] > 0.5; })) return; // a community the question left empty goes unnamed
      var text = v.sectorName(s.name), w = g.measureText(text).width;
      var len = Math.hypot(s.x, s.y) || 1, ux = s.x / len, uy = s.y / len;
      var x = cx + (s.x + ux * (s.r + 10)) * k, y = cy + (s.y + uy * (s.r + 10)) * k + (uy > 0 ? 8 : -8);
      if (x - w / 2 < 4 || x + w / 2 > W - 4 || y < 10 || y > H - 10 || !fits(x - w / 2 - 4, y - 9, w + 8, 18)) return;
      occAdd(x - w / 2 - 4, y - 9, w + 8, 18);
      g.globalAlpha = namesIn * (focus ? 0.45 : 0.9);
      g.fillStyle = v.famColour[v.familyOf[s.name]] || v.colors.ink2;
      g.fillText(text, x, y);
    });
  }

  // where a card goes round its note: the point at that direction and distance, the card on its far side
  function spot(n, angle, off, w, hh) {
    var c = Math.cos(angle * DEG), s = Math.sin(angle * DEG), ax = v.SX[n] + c * off, ay = v.SY[n] + s * off;
    return { x: c > 0.35 ? ax : c < -0.35 ? ax - w : ax - w / 2, y: s > 0.35 ? ay : s < -0.35 ? ay - hh : ay - hh / 2, c: c, s: s };
  }

  // A label card: the note's title and one supporting line, on a small opaque panel beside it (cards.js).
  // Cards never cover one another. `hover`: the note under the pointer, which keeps this place but
  // is drawn last, whole (hoverCardOf).
  function drawCard(g, n, alpha, rings, hover) { // rings: how many of RINGS it may try, nearest first
    var node = v.nodes[n], W = v.W, H = v.H, text = cardText(v, g, n, false);
    var w = text.w, hh = text.h, gap = v.SR[n] + 8;
    // Right beside the note first, on the side that leads out of its community (where the
    // other points are not); then a ring further out each time, tied back by a fine line.
    var away = outward(n), order = ANGLES.slice().sort(function (a, b) { return angleGap(a, away) - angleGap(b, away) || a - b; });
    var at = null, ring = 0, found = false;
    for (var f = 0; f < Math.min(rings, RINGS.length) && !found; f++) {
      for (var o = 0; o < order.length && !found; o++) {
        at = spot(n, order[o], gap + RINGS[f], w, hh);
        found = at.x >= 4 && at.x + w <= W - 4 && at.y >= 4 && at.y + hh <= H - 4 && fits(at.x, at.y, w, hh);
        ring = RINGS[f];
        if (found && ring) found = clearLine(v.SX[n] + at.c * (v.SR[n] + 5), v.SY[n] + at.s * (v.SR[n] + 5), at.x, at.y, w, hh, 1 + (frame.ids[node.sector] || 0));
      }
    }
    if (!found) return false;
    occAdd(at.x, at.y, w, hh);
    carded[n] = labelPass;
    var rect = { id: node.id, x: at.x, y: at.y, w: w, h: hh, title: text.title, lines: text.lines, sub: text.sub };
    v.cardRects.push(rect);
    if (hover) { hoverSpot = { rect: rect, c: at.c, s: at.s, ring: ring }; return true; }
    paintCard(v, g, n, rect, at.c, at.s, ring, alpha, false);
    return true;
  }

  // The card of the note under the pointer. A note that wears a card already shows that card whole,
  // grown from the side that faces its note. Any other gets one now: of the places right by it (the
  // first HOVER_RINGS rings, so never far off over the group), the one that covers the fewest points
  // and cards, then touches the fewest; on screen and off every control, panel, the selected note's card
  // and the selected note with its ring.
  function hoverCardOf(g, n, alpha) {
    var node = v.nodes[n], W = v.W, H = v.H, text = cardText(v, g, n, true), w = text.w, hh = text.h;
    var no = v.blocked.slice(), sel = v.selected, ring0 = null;
    if (sel >= 0) v.cardRects.forEach(function (r) { if (r.id === v.nodes[sel].id) no.push(r); });
    if (sel >= 0 && sel !== n && v.nodeBucket[sel] >= 0) ring0 = { x: v.SX[sel], y: v.SY[sel], r: v.SR[sel] + SEL_RING };
    var free = function (x, y) {
      if (x < 4 || x + w > W - 4 || y < 4 || y + hh > H - 4) return false;
      for (var q = 0; q < no.length; q++) { var b = no[q]; if (x < b.x + b.w && x + w > b.x && y < b.y + b.h && y + hh > b.y) return false; }
      if (ring0) {
        var nx = Math.min(Math.max(ring0.x, x), x + w), ny = Math.min(Math.max(ring0.y, y), y + hh);
        if ((nx - ring0.x) * (nx - ring0.x) + (ny - ring0.y) * (ny - ring0.y) < ring0.r * ring0.r) return false;
      }
      return true;
    };
    var c = 0, s = 0, ring = 0, x = 0, y = 0, found = false, narrow = false;
    if (hoverMemo && hoverMemo.id === node.id && hoverMemo.narrow) { text = cardText(v, g, n, true, 0, hoverMemo.narrow); w = text.w; hh = text.h; narrow = hoverMemo.narrow; }
    if (hoverSpot && hoverSpot.rect.id === node.id) { // its own card, whole: the edge that faces the note stays
      var r = hoverSpot.rect;
      c = hoverSpot.c; s = hoverSpot.s; ring = hoverSpot.ring;
      text = cardText(v, g, n, true, r.w); w = text.w; hh = text.h;
      x = c > 0.35 ? r.x : c < -0.35 ? r.x + r.w - w : r.x + r.w / 2 - w / 2;
      y = s > 0.35 ? r.y : s < -0.35 ? r.y + r.h - hh : r.y + r.h / 2 - hh / 2;
      x = Math.max(4, Math.min(x, W - 4 - w)); y = Math.max(4, Math.min(y, H - 4 - hh));
      if ((w > r.w || hh > r.h) && !free(x, y)) { w = r.w; hh = r.h; x = r.x; y = r.y; text = { title: r.title, lines: r.lines, sub: r.sub }; } // no room to grow: as it was
      v.cardRects.splice(v.cardRects.indexOf(r), 1);
      found = true;
    } else if (hoverMemo && hoverMemo.id === node.id && hoverMemo.w === w && hoverMemo.h === hh && free(v.SX[n] + hoverMemo.dx, v.SY[n] + hoverMemo.dy)) {
      // the same hover as in the last frame: the card keeps its place by the note, even while the note swells
      x = v.SX[n] + hoverMemo.dx; y = v.SY[n] + hoverMemo.dy; c = hoverMemo.c; s = hoverMemo.s; ring = hoverMemo.ring;
      found = true;
    } else {
      // what each place would cover: the points drawn round the note, and the cards placed before it
      var reach = Math.max(w, hh) + v.SR[n] + 8 + RINGS[RINGS.length - 1] + 4 + TOUCH, near = [];
      for (var d = 0; d < v.drawnCount; d++) {
        var p = v.nodeOrder[d];
        if (p === n || v.AL[p] <= 0.02 || Math.abs(v.SX[p] - v.SX[n]) > reach + v.SR[p] || Math.abs(v.SY[p] - v.SY[n]) > reach + v.SR[p]) continue;
        near.push(p);
      }
      var tied = new Set(), sel = v.selected;
      if (sel >= 0) for (var a = v.adjStart[sel]; a < v.adjStart[sel + 1]; a++) tied.add(v.nodes[v.other(v.adjList[a], sel)].id);
      // what a place covers, then (a hundredth each) the points it touches without covering them
      var cost = function (x0, y0) {
        var hit = 0, touch = 0;
        for (var q = 0; q < near.length; q++) {
          var m = near[q], rr = v.SR[m] - 0.5, mx = v.SX[m], my = v.SY[m];
          var nx = mx < x0 ? x0 : mx > x0 + w ? x0 + w : mx, ny = my < y0 ? y0 : my > y0 + hh ? y0 + hh : my;
          var dd = (nx - mx) * (nx - mx) + (ny - my) * (ny - my);
          if (dd < rr * rr) hit++;
          else if (Math.sqrt(dd) - v.SR[m] < TOUCH) touch++;
        }
        // a name tied to the selected note (its files, its agents) weighs far more: covered only when every place
        // round the note would cover one (QA-2026-12-09-503)
        v.cardRects.forEach(function (b) { if (x0 < b.x + b.w && x0 + w > b.x && y0 < b.y + b.h && y0 + hh > b.y) hit += tied.has(b.id) ? 50 : 2; });
        return hit + Math.min(touch, 99) / 100;
      };
      var away = outward(n), order = ANGLES.slice().sort(function (a, b) { return angleGap(a, away) - angleGap(b, away) || a - b; });
      var sx = v.SX[n], sy = v.SY[n];
      // each place round the note, then the card slid along the side it sits on (still touching the
      // note's span): above or below it, to either side; beside it, up or down
      var bestCost = Infinity, kept = null;
      var search = function (rings) {
        var best = bestCost;
        for (var f = 0; f < rings && best > 0; f++) {
          var places = [];
          order.forEach(function (angle) { places.push(spot(n, angle, v.SR[n] + 8 + RINGS[f], w, hh)); });
          places.slice().forEach(function (at) {
            if (Math.abs(at.s) > 0.9) { for (var q = 0; q <= 4; q++) places.push({ x: sx - 14 - (w - 28) * q / 4, y: at.y, c: 0, s: at.s }); }
            else if (Math.abs(at.c) > 0.9) { for (q = 0; q <= 2; q++) places.push({ x: at.x, y: sy - 8 - (hh - 16) * q / 2, c: at.c, s: 0 }); }
          });
          for (var o = 0; o < places.length && best > 0; o++) {
            var at = places[o];
            if (!free(at.x, at.y)) continue;
            var hit = cost(at.x, at.y);
            if (hit < best) {
              best = bestCost = hit; x = at.x; y = at.y; c = at.c; s = at.s; ring = RINGS[f]; found = true;
              kept = { text: text, w: w, hh: hh, narrow: narrow };
            }
          }
        }
      };
      // right by the note first; with no room there, the name on two shorter lines, still right by it; only
      // then further out (the selected note, its card and the controls are never covered: QA-2026-12-09-403)
      // (on a narrow map, last, a card at most THIN_MAX wide, its name on up to four lines)
      var tries = [[HOVER_RINGS, false], [HOVER_RINGS, true], [HOVER_RINGS, THIN_MAX], [RINGS.length, false], [RINGS.length, true], [RINGS.length, THIN_MAX]];
      // a place that covers a name tied to the selected note (cost 50 or more) is kept only if a narrower card right
      // by the note does no better; the card never goes further out just for that, it stays by its note
      for (var t = 0; t < tries.length && !(found && (bestCost < 50 || tries[t][0] !== HOVER_RINGS)); t++) {
        var set = tries[t][1] ? cardText(v, g, n, true, 0, tries[t][1]) : cardText(v, g, n, true);
        if (tries[t][1] && set.w >= w) continue; // no narrower than what was just tried
        text = set; w = set.w; hh = set.h; narrow = tries[t][1];
        search(tries[t][0]);
      }
      if (kept) { text = kept.text; w = kept.w; hh = kept.hh; narrow = kept.narrow; }
    }
    hoverMemo = found ? { id: node.id, w: w, h: hh, narrow: narrow, dx: x - v.SX[n], dy: y - v.SY[n], c: c, s: s, ring: ring } : null;
    if (!found) return false;
    occAdd(x, y, w, hh);
    carded[n] = labelPass;
    var rect = { id: node.id, x: x, y: y, w: w, h: hh, title: text.title, lines: text.lines, sub: text.sub, hover: true };
    v.cardRects.push(rect);
    paintCard(v, g, n, rect, c, s, ring, alpha, true);
    return true;
  }
}
