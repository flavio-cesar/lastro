/* Links. Calm by default: a line is drawn only when the question asked is about
 * it, in buckets of state and opacity (one stroke per bucket). The links of the
 * note in focus grow out of it, one after the other, as luminous curves. Files
 * and agents are drawn before the links, so a line that crosses one stays in
 * sight; a line that ends at one stops at its edge (F-09). */

import { EDGE_STYLES } from "../state.js";
import { easeOut, ramp } from "../motion.js";

// edges are gentle curves: a quadratic whose control point sits off the middle by
// 16% of the length, always to the same side, so parallel links fan instead of stacking.
// `t` below 1 draws only the first part (the link growing out of its note).
function bend(ax, ay, bx, by) {
  var dx = bx - ax, dy = by - ay;
  return [(ax + bx) / 2 - dy * 0.16, (ay + by) / 2 + dx * 0.16];
}
export function curveTo(ctx, ax, ay, bx, by, t) {
  var c = bend(ax, ay, bx, by);
  if (t >= 1) { ctx.quadraticCurveTo(c[0], c[1], bx, by); return; }
  var q0x = ax + (c[0] - ax) * t, q0y = ay + (c[1] - ay) * t;
  var q1x = c[0] + (bx - c[0]) * t, q1y = c[1] + (by - c[1]) * t;
  ctx.quadraticCurveTo(q0x, q0y, q0x + (q1x - q0x) * t, q0y + (q1y - q0y) * t);
}
// the part of the curve between t0 and t1, as one quadratic (its control point is the blossom of t0 and t1)
export function curveSpan(ctx, ax, ay, bx, by, t0, t1) {
  var c = bend(ax, ay, bx, by), u0 = 1 - t0, u1 = 1 - t1, m = u0 * t1 + t0 * u1;
  ctx.moveTo(u0 * u0 * ax + 2 * u0 * t0 * c[0] + t0 * t0 * bx, u0 * u0 * ay + 2 * u0 * t0 * c[1] + t0 * t0 * by);
  ctx.quadraticCurveTo(u0 * u1 * ax + m * c[0] + t0 * t1 * bx, u0 * u1 * ay + m * c[1] + t0 * t1 * by,
    u1 * u1 * ax + 2 * u1 * t1 * c[0] + t1 * t1 * bx, u1 * u1 * ay + 2 * u1 * t1 * c[1] + t1 * t1 * by);
}
export function curvePoint(ax, ay, bx, by, t) {
  var c = bend(ax, ay, bx, by), u = 1 - t;
  return [u * u * ax + 2 * u * t * c[0] + t * t * bx, u * u * ay + 2 * u * t * c[1] + t * t * by];
}

export function installEdges(v) {
  var edgeOrder = null, edgeBucket = null;
  // how far from its centre a link to this node stops: the edge of a file or an agent, 0 for a note (drawn over it)
  function stopAt(i) {
    var shape = v.styles[v.STY[i]].shape;
    return shape === 3 ? v.SR[i] + 0.5 : shape === 1 ? v.SR[i] * 0.86 + 0.5 : 0;
  }
  // a link from s to t, grown to `grow` of its length, between the edges of the files and agents it joins
  v.linkPath = function (ctx, s, t, grow) {
    var ax = v.SX[s], ay = v.SY[s], bx = v.SX[t], by = v.SY[t];
    var a = stopAt(s), b = stopAt(t);
    if (!a && !b) { ctx.moveTo(ax, ay); curveTo(ctx, ax, ay, bx, by, grow); return; }
    var len = 1.05 * Math.hypot(bx - ax, by - ay) || 1, t0 = Math.min(0.45, a / len), t1 = 1 - Math.min(0.45, b / len);
    if (t1 > t0) curveSpan(ctx, ax, ay, bx, by, t0, t0 + (t1 - t0) * grow);
  };
  v.edgeTone = function (i) { return v.styles[v.STY[i]] ? v.styles[v.STY[i]].color : v.colors.edge; };
  v.edgeStyleTable = function () {
    var colors = v.colors;
    return [
      [colors.edge, 1, null, 0.4],                // a plain link
      [colors.conflict, 2.2, null, 0.95],         // two notes that disagree
      [colors.ink2, 1.5, [5, 4], 0.85],           // replaced
      [colors.pending, 1.4, [1.5, 3.5], 0.9],     // may be a problem
      [colors.conflict, 2.2, null, 0.95],         // a queue pair that blocks
      [colors.pending, 2, null, 0.95],            // a queue pair that matters
      [colors.ink2, 1.2, [3, 3], 0.7]             // a queue pair that can wait
    ];
  };

  v.drawEdges = function (ts, focus, FI) {
    var ctx = v.ctx, E = v.E, ES = v.ES, EE = v.EE, VC = v.VC, EC = v.EC, SX = v.SX, SY = v.SY, W = v.W, H = v.H;
    if (!edgeOrder || edgeOrder.length !== E) { edgeOrder = new Int32Array(E); edgeBucket = new Int32Array(E); }
    var showAll = v.filters.allLinks, DIM = v.DIM;
    var drawIn = ts < v.edgesIn.at + v.edgesIn.len ? easeOut(ramp(ts, v.edgesIn.at, v.edgesIn.len)) : 1;
    var NS = EDGE_STYLES, counts = new Int32Array(NS * 6), mode = v.edgeMode();
    for (var e = 0; e < E; e++) {
      edgeBucket[e] = -1;
      var s = ES[e];
      if (s < 0 || drawIn <= 0) continue;
      var t = EE[e], state = v.edgeStyleOf(e);
      if (!showAll && !v.edgeInMode(e, mode)) continue;
      if (s === FI || t === FI) continue; // drawn on their own, growing out of the note in focus
      var vis = Math.min(VC[s], VC[t]);
      if (vis < 0.02) continue;
      var emph = focus ? DIM + (1 - DIM) * Math.min(EC[s], EC[t]) : 1;
      var level = Math.round(vis * emph * 5);
      if (!level) continue;
      var x1 = SX[s], y1 = SY[s], x2 = SX[t], y2 = SY[t];
      if ((x1 < 0 && x2 < 0) || (x1 > W && x2 > W) || (y1 < 0 && y2 < 0) || (y1 > H && y2 > H)) continue;
      edgeBucket[e] = state * 6 + level;
      counts[state * 6 + level]++;
    }
    var starts = new Int32Array(NS * 6), acc = 0;
    for (var b = 0; b < NS * 6; b++) { starts[b] = acc; acc += counts[b]; }
    var put = starts.slice();
    for (e = 0; e < E; e++) if (edgeBucket[e] >= 0) edgeOrder[put[edgeBucket[e]]++] = e;
    var edgeStyle = v.edgeStyleTable();
    ctx.lineCap = "round";
    for (b = 0; b < NS * 6; b++) {
      if (!counts[b]) continue;
      var es = edgeStyle[Math.floor(b / 6)];
      ctx.strokeStyle = es[0]; ctx.lineWidth = es[1]; ctx.setLineDash(es[2] || []);
      ctx.globalAlpha = es[3] * (b % 6) / 5;
      ctx.beginPath();
      for (var j = starts[b], end = starts[b] + counts[b]; j < end; j++) {
        e = edgeOrder[j];
        v.linkPath(ctx, ES[e], EE[e], drawIn);
      }
      ctx.stroke();
    }
    ctx.setLineDash([]);
    if (FI >= 0) drawFocusLinks(ts, FI, edgeStyle);
  };

  // the links of the note in focus (clicked, or under the pointer) grow out of it, one after the other
  function drawFocusLinks(ts, FI, edgeStyle) {
    var ctx = v.ctx, VC = v.VC, adjStart = v.adjStart, adjList = v.adjList;
    for (var j = adjStart[FI]; j < adjStart[FI + 1]; j++) {
      var e = adjList[j], other = v.other(e, FI);
      if (VC[other] < 0.3) continue;
      var grown = easeOut(ramp(ts, v.linkStart(j - adjStart[FI]), 0.26));
      if (grown <= 0) continue;
      var si = v.edgeStyleOf(e), es2 = edgeStyle[si], tone = si === 0 ? v.edgeTone(other) : es2[0];
      var lit = 0.95 * Math.min(VC[FI], VC[other]);
      // a luminous line: a wide faint stroke under a fine bright one, curving gently
      ctx.strokeStyle = tone; ctx.setLineDash(es2[2] || []);
      ctx.lineWidth = es2[1] + 4; ctx.globalAlpha = lit * (v.dark ? 0.16 : 0.1);
      ctx.beginPath(); v.linkPath(ctx, FI, other, grown); ctx.stroke();
      ctx.lineWidth = es2[1] + 0.3; ctx.globalAlpha = lit;
      ctx.beginPath(); v.linkPath(ctx, FI, other, grown); ctx.stroke();
    }
    ctx.setLineDash([]);
  }
}
