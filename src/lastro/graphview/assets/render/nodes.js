/* Notes, in buckets of style and opacity: one fill per bucket. Laws are seals (a
 * core inside a fine ring), the rest are points; files and agents sit back,
 * smaller and hazier, and are drawn under the links (symbols.js, F-09). Hubs wear
 * a soft halo; round notes get a contact shadow and the volume of a lit sphere
 * (two sprites, one drawImage each). On a slow device or a giant map it falls
 * back to flat. The frame measures first (measureNodes), then draws files and
 * agents, the links, and the rest (drawNodes). */

import { FLAG } from "../state.js";
import { popSpring, bump, ENTRY } from "../motion.js";

const LEVELS = 11;
const RING_DEPTH = [1, 1, 1, 1, 1, 0.85, 1, 0.9, 0.7];
const RING_HAZE = [1, 1, 1, 1, 1, 0.55, 0.85, 0.7, 0.5];
// the marks of a note, in radii or pixels; the legend draws with the same (symbols.js)
export const MARKS = { core: 0.6, ring: 0.92, always: 2.2, alert: 3, alertAlways: 4.6 };
const AGENT_SCALE = 0.8; // an agent's seal, smaller than its click area (R)
function isContextShape(shape) { return shape === 1 || shape === 3; }

export function shapePath(ctx, shape, x, y, r) {
  if (r < 1.2) { ctx.rect(x - 1, y - 1, 2, 2); return; }
  if (shape === 1) { var q = r * 0.86; ctx.rect(x - q, y - q, q * 2, q * 2); }
  else if (shape === 2) { var d = r * 1.18; ctx.moveTo(x, y - d); ctx.lineTo(x + d, y); ctx.lineTo(x, y + d); ctx.lineTo(x - d, y); ctx.closePath(); }
  else if (shape === 5) { var c5 = r * 0.6; ctx.moveTo(x + c5, y); ctx.arc(x, y, c5, 0, Math.PI * 2); } // a law: the core of its seal
  else if (shape === 3) { var s = r * 0.9; if (ctx.roundRect) ctx.roundRect(x - s, y - s, s * 2, s * 2, s * 0.32); else ctx.rect(x - s, y - s, s * 2, s * 2); }
  else { ctx.moveTo(x + r, y); ctx.arc(x, y, r, 0, Math.PI * 2); }
}

export function installNodes(v) {
  v.drawnCount = 0; v.nodeOrder = null; v.nodeBucket = new Int32Array(0);
  function round(i) { var s = v.styles[v.STY[i]].shape; return s === 0 || s === 5; }

  // where each note lands, how big and how lit, in buckets of style and opacity
  v.measureNodes = function (ts, entering, focus, FI, k) {
    var N = v.N, styles = v.styles, STY = v.STY, VC = v.VC, EC = v.EC, R = v.R, RING = v.RING;
    var SX = v.SX, SY = v.SY, SR = v.SR, AL = v.AL, FADED = v.FADED, ENT = v.ENT, PING = v.PING;
    var W = v.W, H = v.H, DIM = v.DIM, GLOW = v.GLOW;
    // asked what was left behind, the notes left behind are the answer: lit, not faded (F-12)
    var faint = v.askBehind ? 0.9 : 0.3;
    if (!v.nodeOrder || v.nodeOrder.length !== N) { v.nodeOrder = new Int32Array(N); v.nodeBucket = new Int32Array(N); }
    var nodeOrder = v.nodeOrder, nodeBucket = v.nodeBucket;
    var S = styles.length, ncounts = new Int32Array(S * LEVELS);
    var pinging = ts < v.pingUntil;
    for (var i = 0; i < N; i++) {
      nodeBucket[i] = -1; AL[i] = 0;
      var vv = VC[i];
      if (vv < 0.01) continue;
      var grow = 1, arrive = 1, ring = RING[i];
      if (entering && ENT[i] >= 0) {
        var age = ts - ENT[i];
        if (age <= 0) continue;
        grow = popSpring(age); arrive = age < ENTRY.fade ? age / ENTRY.fade : 1;
      }
      if (pinging && PING[i] >= 0) grow *= 1 + 0.32 * bump(ts - PING[i]);
      // depth of field: what is out of focus steps back, a little smaller and fainter
      var depth = RING_DEPTH[ring] || 0.7, haze = RING_HAZE[ring] || 0.5;
      if (focus) { var f = EC[i]; depth *= 0.86 + 0.14 * f; haze = haze + (1 - haze) * f; }
      var sx = SX[i], sy = SY[i], sr = Math.max(R[i] * k * depth, 1.6) * grow;
      if (styles[STY[i]].shape === 3) sr *= AGENT_SCALE;
      var glow = GLOW ? GLOW[i] : 1; // "which rule weighs most?": size and light by weight (F-11)
      if (GLOW) sr *= 0.7 + 0.6 * glow;
      SR[i] = sr;
      if (sr < 0.3 || sx + sr < -4 || sx - sr > W + 4 || sy + sr < -4 || sy - sr > H + 4) continue;
      var alpha = vv * arrive * haze * (FADED[i] ? (i === FI ? Math.max(0.7, faint) : faint) : 1) * (focus ? DIM + (1 - DIM) * EC[i] : 1);
      if (GLOW) alpha *= 0.3 + 0.7 * glow;
      var lv = Math.round(alpha * 10);
      AL[i] = alpha;
      if (!lv) continue;
      nodeBucket[i] = STY[i] * LEVELS + lv;
      ncounts[nodeBucket[i]]++;
    }
    var nstarts = new Int32Array(S * LEVELS), acc = 0, b, j, end, rr;
    for (b = 0; b < S * LEVELS; b++) { nstarts[b] = acc; acc += ncounts[b]; }
    var nput = nstarts.slice();
    for (i = 0; i < N; i++) if (nodeBucket[i] >= 0) nodeOrder[nput[nodeBucket[i]]++] = i;
    v.drawnCount = acc;
    v.buckets = { counts: ncounts, starts: nstarts, acc: acc };
  };

  // files and agents, before the links: each its own drawing (a sheet, a seal with its logo)
  v.drawContextNodes = function () {
    var ctx = v.ctx, styles = v.styles, B = v.buckets, nodeOrder = v.nodeOrder, SX = v.SX, SY = v.SY, SR = v.SR;
    for (var b = 0; b < styles.length * LEVELS; b++) {
      if (!B.counts[b]) continue;
      var style = styles[Math.floor(b / LEVELS)];
      if (!isContextShape(style.shape)) continue;
      for (var j = B.starts[b], end = B.starts[b] + B.counts[b]; j < end; j++) {
        var i = nodeOrder[j], alpha = (b % LEVELS) / 10;
        if (style.shape === 1) v.drawFile(ctx, SX[i], SY[i], SR[i], alpha, style.color);
        else v.drawAgent(ctx, v.nodes[i].label, SX[i], SY[i], SR[i], alpha, style.color);
      }
    }
    ctx.globalAlpha = 1;
  };

  v.drawNodes = function (ts, entering, focus, FI, k) {
    var ctx = v.ctx, styles = v.styles, STY = v.STY, EC = v.EC, SX = v.SX, SY = v.SY, SR = v.SR, AL = v.AL, FL = v.FL, NPR = v.NPR;
    var colors = v.colors, rich = v.rich, dark = v.dark, sprites = v.sprites, nodeOrder = v.nodeOrder;
    var S = styles.length, ncounts = v.buckets.counts, nstarts = v.buckets.starts, acc = v.buckets.acc, i, b, j, end, rr;
    // light: the hubs (and, in focus, the note and its neighbours) wear a soft halo of
    // their own colour; at night it glows, by day it is a faint warm shade
    var HUB = v.HUB;
    for (j = 0; j < acc; j++) {
      i = nodeOrder[j];
      if (AL[i] < 0.3 || !(HUB[i] ? !focus || EC[i] > 0.5 : focus && EC[i] > 0.6 && FI >= 0)) continue;
      var hr = SR[i] * (i === FI ? 4 : 3.1);
      var hg = ctx.createRadialGradient(SX[i], SY[i], SR[i] * 0.4, SX[i], SY[i], hr);
      hg.addColorStop(0, styles[STY[i]].color); hg.addColorStop(1, "rgba(0,0,0,0)");
      ctx.globalAlpha = AL[i] * (dark ? 0.42 : 0.2);
      ctx.fillStyle = hg;
      ctx.beginPath(); ctx.arc(SX[i], SY[i], hr, 0, Math.PI * 2); ctx.fill();
    }
    // a short contact shadow under each round note that is big enough to have one
    if (rich) {
      for (j = 0; j < acc; j++) {
        i = nodeOrder[j]; rr = SR[i];
        if (rr < 3 || AL[i] < 0.35 || !round(i)) continue;
        ctx.globalAlpha = AL[i];
        ctx.drawImage(sprites.shadow, SX[i] - rr * 1.25, SY[i] - rr * 0.95 + rr * 0.45, rr * 2.5, rr * 2.3);
      }
    }
    for (b = 0; b < S * LEVELS; b++) {
      if (!ncounts[b]) continue;
      var style = styles[Math.floor(b / LEVELS)];
      if (isContextShape(style.shape)) continue; // drawn under the links (drawContextNodes)
      ctx.fillStyle = style.color; ctx.globalAlpha = (b % LEVELS) / 10;
      ctx.beginPath();
      for (j = nstarts[b], end = nstarts[b] + ncounts[b]; j < end; j++) { i = nodeOrder[j]; shapePath(ctx, style.shape, SX[i], SY[i], SR[i]); }
      ctx.fill();
    }
    // the ring of each law's seal, in its colour: one stroke per colour and opacity
    for (b = 0; b < S * LEVELS; b++) {
      if (!ncounts[b] || styles[Math.floor(b / LEVELS)].shape !== 5) continue;
      ctx.strokeStyle = styles[Math.floor(b / LEVELS)].color; ctx.globalAlpha = Math.min(1, (b % LEVELS) / 10 * 1.1);
      ctx.lineWidth = Math.max(1, k * 1.1);
      ctx.beginPath();
      for (j = nstarts[b], end = nstarts[b] + ncounts[b]; j < end; j++) {
        i = nodeOrder[j];
        if (SR[i] < 2.4) continue;
        ctx.moveTo(SX[i] + SR[i] * MARKS.ring, SY[i]); ctx.arc(SX[i], SY[i], SR[i] * MARKS.ring, 0, Math.PI * 2);
      }
      ctx.stroke();
    }
    // volume: the same light from above-left on every round note
    if (rich) {
      for (j = 0; j < acc; j++) {
        i = nodeOrder[j]; rr = SR[i];
        if (rr < 3.2 || AL[i] < 0.35 || !round(i)) continue;
        ctx.globalAlpha = AL[i];
        var br = styles[STY[i]].shape === 5 ? rr * MARKS.core : rr;
        ctx.drawImage(sprites.ball, SX[i] - br, SY[i] - br, br * 2, br * 2);
      }
    }
    // marks on top: always-read outline, alert ring, open-group dash
    ctx.strokeStyle = colors.ink2; ctx.lineWidth = 1; ctx.globalAlpha = 0.75;
    ctx.beginPath();
    for (j = 0; j < acc; j++) {
      i = nodeOrder[j];
      if ((FL[i] & FLAG.always_read) && AL[i] > 0.55 && SR[i] >= 2.6) {
        rr = SR[i] + MARKS.always;
        if (styles[STY[i]].shape === 1) ctx.rect(SX[i] - rr * 0.9, SY[i] - rr * 0.9, rr * 1.8, rr * 1.8);
        else { ctx.moveTo(SX[i] + rr, SY[i]); ctx.arc(SX[i], SY[i], rr, 0, Math.PI * 2); }
      }
    }
    ctx.stroke();
    // what needs the person: one ring in the alert colour, on the note itself.
    // Red blocks, amber matters; what can wait stays quiet (the queue lists it)
    for (var rank = 3; rank >= 2; rank--) {
      ctx.strokeStyle = rank === 3 ? colors.conflict : colors.pending;
      ctx.lineWidth = rank === 3 ? 2.4 : 2;
      ctx.beginPath();
      for (j = 0; j < acc; j++) {
        i = nodeOrder[j];
        if (NPR[i] !== rank || AL[i] < 0.3) continue;
        var ar = SR[i] + ((FL[i] & FLAG.always_read) ? MARKS.alertAlways : MARKS.alert);
        ctx.moveTo(SX[i] + ar, SY[i]); ctx.arc(SX[i], SY[i], ar, 0, Math.PI * 2);
      }
      ctx.stroke();
    }
    v.groupNode.forEach(function (gi, name) {
      if (AL[gi] < 0.2) return;
      ctx.globalAlpha = AL[gi];
      ctx.strokeStyle = colors.reference; ctx.lineWidth = 1.4; ctx.setLineDash(v.openGroups.has(name) ? [] : [3, 3]);
      ctx.beginPath(); ctx.arc(SX[gi], SY[gi], SR[gi] + 4, 0, Math.PI * 2); ctx.stroke();
      ctx.setLineDash([]);
      if (SR[gi] >= 11) {
        ctx.fillStyle = "#ffffff"; ctx.font = "700 " + Math.round(SR[gi] * 0.62) + "px " + v.FONT;
        ctx.textAlign = "center"; ctx.textBaseline = "middle";
        ctx.fillText(String(v.nodes[gi].weight != null ? v.nodes[gi].weight : ""), SX[gi], SY[gi] + 0.5);
      }
    });
    ctx.globalAlpha = 1;
  };
}
