/* Names, on their own canvas above the notes, the links and the focus rings, so a
 * word is never behind a point. Cards first, by importance (the note in focus,
 * then the neighbours by weight, then the hubs): when two would collide, the
 * lighter one is left out, and it shows on hover. With a note selected, the note
 * under the pointer comes last, close to its note or not at all (the strip then), so
 * no card already placed moves for a hover. Every point on screen that is not
 * stepped back is an obstacle, tested as the circle it is (for the hover card and
 * the plain names, every point drawn); nothing sits on the orb, the zoom buttons,
 * the key, the strip or the panel.
 * A grid of screen cells keeps this cheap. */

import { ORB, catOf } from "../state.js";
import { ramp } from "../motion.js";
import { TILT } from "../camera.js";

const OCC = 40;
const SOLID = 0.2; // a point this visible is an obstacle for every card and name
// where a card may go round its note, as directions on the screen (degrees, 0 = right, 90 = down),
// and how far beyond its note's edge, ring by ring
const ANGLES = [0, 30, 60, 90, 120, 150, 180, -150, -120, -90, -60, -30];
const RINGS = [0, 16, 36, 60, 90];
const HOVER_RINGS = 2; // a hover card stays right by its note: the first two rings only
const DEG = Math.PI / 180;
function angleGap(a, b) { var d = Math.abs(a - b) % 360; return d > 180 ? 360 - d : d; }

export function installLabels(v) {
  var occRects = [], occGrid = new Map(), labelled = new Int32Array(0), carded = new Int32Array(0), labelPass = 0;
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

  v.drawLabels = function (ts, cx, cy, k, focus, entering, focusing) {
    var g = v.lctx, W = v.W, H = v.H, N = v.N, nodes = v.nodes, AL = v.AL, SR = v.SR, SX = v.SX, SY = v.SY, HUB = v.HUB;
    g.setTransform(v.DPR, 0, 0, v.DPR, 0, 0);
    g.clearRect(0, 0, W, H);
    v.cardRects = [];
    frame.cx = cx; frame.cy = cy; frame.k = k; frame.sectors = {}; frame.ids = {};
    v.sectors.forEach(function (s, at) { frame.sectors[s.name] = s; frame.ids[s.name] = at + 1; });
    if (labelled.length !== N) { labelled = new Int32Array(N); carded = new Int32Array(N); }
    labelPass++;
    occRects.length = 0; occGrid.clear();
    occAdd(8, H - 132, 50, 124); // the zoom buttons
    var key = v.$("key");
    if (key && key.offsetWidth) occAdd(W - key.offsetWidth - 20, H - key.offsetHeight - 20, key.offsetWidth + 20, key.offsetHeight + 20);
    var keyBtn = v.$("key-btn");
    if (keyBtn && keyBtn.offsetWidth) occAdd(W - keyBtn.offsetWidth - 16, H - keyBtn.offsetHeight - 16, keyBtn.offsetWidth + 16, keyBtn.offsetHeight + 16);
    if (v.panelOpen() && W > 760) occAdd(W - Math.min(400, W - 24) - 24, 0, Math.min(400, W - 24) + 24, H); // under the side panel
    var sheet = v.sheetH();
    if (sheet) occAdd(0, H - sheet, W, sheet); // under the bottom sheet
    // the map's foot, where the strip has its place: free whether the strip shows or not, so no card moves for it
    if (v.footTop < H) occAdd(0, v.footTop, W, H - v.footTop);
    var orbR = ORB * 0.86 * k; occAdd(cx - orbR, cy - orbR, orbR * 2, orbR * 2); // labels keep off the orb
    g.textBaseline = "middle"; g.lineJoin = "round";
    if (!focusing) orbName(g, cx, cy, k, ts, entering, false);
    var namesIn = ts < v.labelsAt + 0.25 ? ramp(ts, v.labelsAt, 0.25) : 1;
    if (namesIn <= 0) return;
    var FI = v.focusIndex(), j, i;
    // With a note selected, the one under the pointer wears a card too, but last: every other card is
    // placed as if nothing were hovered, so the selected note's card never moves for a hover.
    var HV = v.selected >= 0 && v.hovered >= 0 && v.hovered !== v.selected && !v.isQueue(v.hovered) ? v.hovered : -1;

    // the points on screen keep their place: no card or name covers them
    for (var d0 = 0; d0 < v.drawnCount; d0++) { var p0 = v.nodeOrder[d0]; if (AL[p0] > SOLID) occNode(p0); }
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
    var shown = 0, limit = 160;
    for (j = 0; j < cards.length && shown < limit; j++) {
      i = cards[j];
      if (labelled[i] === labelPass) continue; // a neighbour linked twice is still named once
      labelled[i] = labelPass;
      if (v.isQueue(i)) continue;
      if (AL[i] < (j < forced ? 0.2 : 0.55) || v.nodeBucket[i] < 0 || SY[i] >= v.footTop) continue; // a note in the foot is not drawn: no card
      if (drawCard(g, i, namesIn * Math.min(1, AL[i] / 0.25), RINGS.length)) shown++;
    }
    // Every point drawn, even stepped back, is an obstacle from here on: the hovered note's card and
    // the plain names leave each one in sight.
    var stepped = false;
    function stepBack() {
      if (stepped) return;
      stepped = true;
      for (var d = 0; d < v.drawnCount; d++) { var dn = v.nodeOrder[d]; if (AL[dn] > 0.02 && AL[dn] <= SOLID) occNode(dn); }
    }
    // the hovered note: its card right by it, never far off over other points; with no room the strip says it
    if (HV >= 0 && !v.hasCard(HV)) {
      stepBack();
      if (AL[HV] <= SOLID) occNode(HV);
      if (drawCard(g, HV, namesIn, HOVER_RINGS)) shown++;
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
        if (AL[i] < 0.55 || v.nodeBucket[i] < 0 || v.isQueue(i) || SR[i] < 9 || SY[i] >= v.footTop) continue;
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
    v.syncStrip();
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

  // A label card: the note's title and one supporting line (its kind and weight, or
  // what it waits for), on a small opaque panel beside it. Cards never cover one another.
  function drawCard(g, n, alpha, rings) { // rings: how many of RINGS it may try, nearest first
    var T = v.T, title = v.labelText[n], node = v.nodes[n], NPR = v.NPR, colors = v.colors, SX = v.SX, SY = v.SY, W = v.W, H = v.H;
    var sub = (T.cat[catOf(node)] || node.type) + (node.weight != null && node.type !== "Group" && node.type !== "Agent" ? " · " + T.weightOf(node.weight) : "");
    if (NPR[n] >= 2) sub = T.prio[NPR[n] === 3 ? "blocking" : "important"] + " · " + sub;
    g.font = "600 " + fsPx(1) + "px " + v.FONT;
    var tw = g.measureText(title).width;
    g.font = fsPx(1) + "px " + v.FONT;
    var sw = g.measureText(sub).width;
    var w = Math.max(tw, sw) + 18, hh = 40, gap = v.SR[n] + 8;
    // Right beside the note first, on the side that leads out of its community (where the
    // other points are not); then a ring further out each time, tied back by a fine line.
    var away = outward(n), order = ANGLES.slice().sort(function (a, b) { return angleGap(a, away) - angleGap(b, away) || a - b; });
    var x = 0, y = 0, c = 0, s = 0, ring = 0, found = false;
    for (var f = 0; f < Math.min(rings, RINGS.length) && !found; f++) {
      var off = gap + RINGS[f];
      for (var o = 0; o < order.length && !found; o++) {
        c = Math.cos(order[o] * DEG); s = Math.sin(order[o] * DEG);
        var ax = SX[n] + c * off, ay = SY[n] + s * off;
        x = c > 0.35 ? ax : c < -0.35 ? ax - w : ax - w / 2;
        y = s > 0.35 ? ay : s < -0.35 ? ay - hh : ay - hh / 2;
        found = x >= 4 && x + w <= W - 4 && y >= 4 && y + hh <= H - 4 && fits(x, y, w, hh);
        ring = RINGS[f];
        if (found && ring) found = clearLine(SX[n] + c * (v.SR[n] + 5), SY[n] + s * (v.SR[n] + 5), x, y, w, hh, 1 + (frame.ids[node.sector] || 0));
      }
    }
    if (!found) return false;
    occAdd(x, y, w, hh);
    carded[n] = labelPass;
    v.cardRects.push({ id: node.id, x: x, y: y, w: w, h: hh });
    var alert = NPR[n] >= 2 ? (NPR[n] === 3 ? colors.conflict : colors.pending) : null;
    var tone = v.styles[v.STY[n]].color;
    if (ring) { // the fine line from the note's edge to the card, so a card further out still says whose it is
      var ex = SX[n] + c * (v.SR[n] + 2), ey = SY[n] + s * (v.SR[n] + 2);
      g.globalAlpha = alpha * 0.7; g.strokeStyle = tone; g.lineWidth = 1;
      g.beginPath(); g.moveTo(ex, ey);
      g.lineTo(Math.min(Math.max(ex, x), x + w), Math.min(Math.max(ey, y), y + hh)); g.stroke();
    }
    g.globalAlpha = alpha;
    g.fillStyle = colors.card;
    g.beginPath();
    if (g.roundRect) g.roundRect(x, y, w, hh, 7); else g.rect(x, y, w, hh);
    g.fill();
    g.strokeStyle = alert || colors.cardLine;
    g.lineWidth = 1; g.stroke();
    // a fine stem of the note's colour on the card's near edge ties it to its note
    g.fillStyle = tone;
    if (c > 0.35 || c < -0.35) g.fillRect(c < 0 ? x + w - 2.5 : x, y + 7, 2.5, hh - 14);
    else g.fillRect(x + 9, s < 0 ? y + hh - 2.5 : y, w - 18, 2.5);
    g.textAlign = "left";
    g.font = "600 " + fsPx(1) + "px " + v.FONT; g.fillStyle = v.FADED[n] ? colors.ink2 : colors.ink; g.fillText(title, x + 10, y + 13.5);
    g.font = fsPx(1) + "px " + v.FONT; g.fillStyle = alert || colors.ink2;
    g.fillText(sub, x + 10, y + 28);
    return true;
  }
}
