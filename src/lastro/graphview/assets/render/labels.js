/* Names, on their own canvas above the notes, the links and the focus rings, so a
 * word is never behind a point. Cards first, by importance (the note in focus,
 * then its neighbours by weight, then the hubs): when two would collide, the
 * lighter one is left out. Cards keep off the points that are lit, plain names
 * keep off every point drawn, and nothing sits on the orb, the zoom buttons, the
 * key or the panel. A grid of screen cells keeps this cheap. */

import { ORB, catOf } from "../state.js";
import { ramp } from "../motion.js";

const OCC = 40;

export function installLabels(v) {
  var occRects = [], occGrid = new Map(), labelled = new Int32Array(0), carded = new Int32Array(0), labelPass = 0;
  v.cardRects = [];

  function occCells(x, y, w, hgt, visit) {
    var c1 = Math.floor((x + w) / OCC), r0 = Math.floor(y / OCC), r1 = Math.floor((y + hgt) / OCC);
    for (var c = Math.floor(x / OCC); c <= c1; c++) for (var r = r0; r <= r1; r++) if (visit(c * 8192 + r) === false) return false;
    return true;
  }
  function occAdd(x, y, w, hgt) {
    var id = occRects.length;
    occRects.push(x, y, w, hgt);
    occCells(x, y, w, hgt, function (key) { var cell = occGrid.get(key); if (cell) cell.push(id); else occGrid.set(key, [id]); });
  }
  function fits(x, y, w, hgt) {
    return occCells(x, y, w, hgt, function (key) {
      var cell = occGrid.get(key);
      if (!cell) return true;
      for (var q = 0; q < cell.length; q++) {
        var p = cell[q];
        if (x < occRects[p] + occRects[p + 2] && x + w > occRects[p] && y < occRects[p + 1] + occRects[p + 3] && y + hgt > occRects[p + 1]) return false;
      }
      return true;
    });
  }
  function occNode(n) { var r = v.SR[n] + 1; occAdd(v.SX[n] - r, v.SY[n] - r, r * 2, r * 2); }
  v.hasCard = function (i) { return i >= 0 && i < carded.length && carded[i] === labelPass; };

  v.drawLabels = function (ts, cx, cy, k, focus, entering, focusing) {
    var g = v.lctx, W = v.W, H = v.H, N = v.N, nodes = v.nodes, AL = v.AL, SR = v.SR, SX = v.SX, SY = v.SY, HUB = v.HUB;
    g.setTransform(v.DPR, 0, 0, v.DPR, 0, 0);
    g.clearRect(0, 0, W, H);
    v.cardRects = [];
    if (labelled.length !== N) { labelled = new Int32Array(N); carded = new Int32Array(N); }
    labelPass++;
    occRects.length = 0; occGrid.clear();
    occAdd(8, H - 132, 50, 124); // the zoom buttons
    var key = v.$("key");
    if (key && key.offsetWidth) occAdd(W - key.offsetWidth - 20, H - key.offsetHeight - 20, key.offsetWidth + 20, key.offsetHeight + 20);
    if (v.panelOpen() && W > 760) occAdd(W - Math.min(400, W - 24) - 24, 0, Math.min(400, W - 24) + 24, H); // under the side panel
    var sheet = v.sheetH();
    if (sheet) occAdd(0, H - sheet, W, sheet); // under the bottom sheet
    var orbR = ORB * 0.86 * k; occAdd(cx - orbR, cy - orbR, orbR * 2, orbR * 2); // labels keep off the orb
    g.textBaseline = "middle"; g.lineJoin = "round";
    if (!focusing) orbName(g, cx, cy, k, ts, entering, false);
    var namesIn = ts < v.labelsAt + 0.25 ? ramp(ts, v.labelsAt, 0.25) : 1;
    if (namesIn <= 0) return;
    var FI = v.focusIndex(), j, i;

    // the points that are lit keep their place: no card covers them
    var cards = [];
    if (FI >= 0) {
      var near = [];
      for (j = v.adjStart[FI]; j < v.adjStart[FI + 1]; j++) { i = v.other(v.adjList[j], FI); if (near.indexOf(i) < 0 && i !== FI) near.push(i); }
      near.sort(byWeight);
      cards.push(FI);
      near.forEach(function (n) { cards.push(n); });
      occNode(FI);
      near.forEach(function (n) { if (v.nodeBucket[n] >= 0 && AL[n] > 0.2) occNode(n); });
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
      if (!focus && v.nodeBucket[i] >= 0 && AL[i] > 0.55) occNode(i);
    }
    var shown = 0, limit = 160;
    for (j = 0; j < cards.length && shown < limit; j++) {
      i = cards[j];
      if (labelled[i] === labelPass) continue; // a neighbour linked twice is still named once
      labelled[i] = labelPass;
      if (AL[i] < (j < forced ? 0.2 : 0.55) || v.nodeBucket[i] < 0 || v.isQueue(i)) continue;
      if (drawCard(g, i, namesIn * Math.min(1, AL[i] / 0.25))) shown++;
    }
    if (focusing) orbName(g, cx, cy, k, ts, entering, true);
    // then plain names, only once the eye has come closer: every point drawn is an obstacle
    var closer = k > v.fitK() * 1.5;
    if (closer) {
      for (var d = 0; d < v.drawnCount; d++) { var dn = v.nodeOrder[d]; if (AL[dn] > 0.02) occNode(dn); }
      g.font = fsPx(2) + "px " + v.FONT; g.textAlign = "left";
      for (j = 0; j < N && shown < limit; j++) {
        i = v.bySize[j];
        if (labelled[i] === labelPass) continue;
        labelled[i] = labelPass;
        if (AL[i] < 0.55 || v.nodeBucket[i] < 0 || v.isQueue(i) || SR[i] < 9) continue;
        if (v.labelW[i] < 0) v.labelW[i] = g.measureText(v.labelText[i]).width;
        var w = v.labelW[i], hh = 15, gap = SR[i] + 5, x = SX[i] + gap, y = SY[i] - hh / 2;
        var room = function (lx) { return lx >= 2 && lx + w <= W - 2 && y >= 2 && y + hh <= H - 2 && fits(lx - 2, y, w + 4, hh); };
        if (!room(x)) { x = SX[i] - gap - w; if (!room(x)) continue; }
        occAdd(x - 2, y, w + 4, hh);
        g.globalAlpha = Math.min(1, AL[i] * 1.15) * namesIn * Math.min(1, 0.3 + (SR[i] - 9) / 4);
        g.strokeStyle = v.colors.surface; g.lineWidth = 3.5; g.strokeText(v.labelText[i], x, SY[i]);
        g.fillStyle = v.colors.ink; g.fillText(v.labelText[i], x, SY[i]);
        shown++;
      }
    }
    sectorNames(g, cx, cy, k, focus, namesIn);
    g.globalAlpha = 1;
    v.syncTip();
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
    var y = cy + orbit + 15, sub = v.T.notes(v.noteCount()), big = "650 " + (fsPx(3) + 0.5) + "px " + v.FONT, small = fsPx(2) + "px " + v.FONT;
    g.font = big; var w = g.measureText(v.G.notebook).width;
    g.font = small; w = Math.max(w, g.measureText(sub).width, 80);
    if (focusing && !fits(cx - w / 2 - 6, y - 10, w + 12, 36)) return;
    occAdd(cx - w / 2 - 6, y - 10, w + 12, 36);
    g.globalAlpha = (focusing ? 0.55 : 1) * born;
    g.textAlign = "center"; g.strokeStyle = v.colors.surface; g.lineWidth = 3.5;
    g.font = big; g.strokeText(v.G.notebook, cx, y); g.fillStyle = v.colors.ink; g.fillText(v.G.notebook, cx, y);
    g.font = small; g.strokeText(sub, cx, y + 16); g.fillStyle = v.colors.ink2; g.fillText(sub, cx, y + 16);
    g.globalAlpha = 1;
  }

  // community names last, at the outer edge of each, where nothing else sits
  function sectorNames(g, cx, cy, k, focus, namesIn) {
    var W = v.W, H = v.H;
    g.font = "600 " + (fsPx(2) + 0.5) + "px " + v.FONT; g.textAlign = "center";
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
  function drawCard(g, n, alpha) {
    var T = v.T, title = v.labelText[n], node = v.nodes[n], NPR = v.NPR, colors = v.colors, SX = v.SX, SY = v.SY, W = v.W, H = v.H;
    var sub = (T.cat[catOf(node)] || node.type) + (node.weight != null && node.type !== "Group" && node.type !== "Agent" ? " · " + T.weightOf(node.weight) : "");
    if (NPR[n] >= 2) sub = T.prio[NPR[n] === 3 ? "blocking" : "important"] + " · " + sub;
    g.font = "600 " + fsPx(2) + "px " + v.FONT;
    var tw = g.measureText(title).width;
    g.font = fsPx(1) + "px " + v.FONT;
    var sw = g.measureText(sub).width;
    var w = Math.max(tw, sw) + 18, hh = 36, gap = v.SR[n] + 8;
    // beside the note, right then left; then a little higher or lower, still beside it
    var x = 0, y = 0, spots = [[1, 0], [-1, 0], [1, -1], [1, 1], [-1, -1], [-1, 1]], found = false;
    for (var s = 0; s < spots.length && !found; s++) {
      x = spots[s][0] > 0 ? SX[n] + gap : SX[n] - gap - w;
      y = SY[n] - hh / 2 + spots[s][1] * (hh / 2 + 6);
      found = x >= 4 && x + w <= W - 4 && y >= 4 && y + hh <= H - 4 && fits(x, y, w, hh);
    }
    if (!found) return false;
    occAdd(x, y, w, hh);
    carded[n] = labelPass;
    v.cardRects.push({ id: node.id, x: x, y: y, w: w, h: hh });
    var alert = NPR[n] >= 2 ? (NPR[n] === 3 ? colors.conflict : colors.pending) : null;
    g.globalAlpha = alpha;
    g.fillStyle = colors.card;
    g.beginPath();
    if (g.roundRect) g.roundRect(x, y, w, hh, 7); else g.rect(x, y, w, hh);
    g.fill();
    g.strokeStyle = alert || colors.cardLine;
    g.lineWidth = 1; g.stroke();
    // a fine stem of the note's colour on the card's near edge ties it to its note
    g.fillStyle = v.styles[v.STY[n]].color;
    g.fillRect(x < SX[n] ? x + w - 2.5 : x, y + 7, 2.5, hh - 14);
    g.textAlign = "left";
    g.font = "600 " + fsPx(2) + "px " + v.FONT; g.fillStyle = v.FADED[n] ? colors.ink2 : colors.ink; g.fillText(title, x + 10, y + 13);
    g.font = fsPx(1) + "px " + v.FONT; g.fillStyle = alert || colors.ink2;
    g.fillText(sub, x + 10, y + 26);
    return true;
  }
}
