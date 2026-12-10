/* The top layer under the names: the hover ring, the selected note with its click
 * pulse and a slow breath, the ripples of what needs the person and the lights
 * that travel along the links in focus. Redrawn alone every frame while something
 * breathes; the map below is not. */

import { FLAG } from "../state.js";
import { easeOut } from "../motion.js";
import { curvePoint } from "./edges.js";
import { shapePath } from "./nodes.js";

export function installOverlay(v) {
  v.alertsOnScreen = 0;
  v.drawOverlay = function (now) {
    var o = v.octx, W = v.W, H = v.H, SX = v.SX, SY = v.SY, SR = v.SR, AL = v.AL, colors = v.colors;
    o.setTransform(v.DPR, 0, 0, v.DPR, 0, 0);
    o.clearRect(0, 0, W, H);
    var ts = now / 1000;
    // what needs the person breathes: a soft ripple leaves each alert ring every 2.6 s,
    // offset per note so they never pulse in step. Small, slow, and only on what asks for a decision
    v.alertsOnScreen = 0;
    if (v.entranceReported) {
      for (var a = 0; a < v.ALERTS.length; a++) {
        var n = v.ALERTS[a];
        if (v.nodeBucket[n] < 0 || AL[n] < 0.3) continue;
        v.alertsOnScreen++;
        var phase = (ts / 2.6 + n * 0.137) % 1, base = SR[n] + ((v.FL[n] & FLAG.always_read) ? 4.6 : 3);
        o.strokeStyle = v.NPR[n] === 3 ? colors.conflict : colors.pending;
        o.globalAlpha = 0.45 * (1 - phase) * (1 - phase) * Math.min(1, AL[n] * 1.3);
        o.lineWidth = 2;
        o.beginPath(); o.arc(SX[n], SY[n], base + 9 * easeOut(phase), 0, Math.PI * 2); o.stroke();
      }
    }
    // flow: once a link of the note in focus has grown, two small lights travel along
    // it, away from the note, so the eye reads where it leads (slow, never busy)
    var FI = v.focusIndex();
    if (FI >= 0 && v.nodeBucket[FI] >= 0) {
      for (var fj = v.adjStart[FI]; fj < v.adjStart[FI + 1]; fj++) {
        var fe = v.adjList[fj], to = v.other(fe, FI);
        if (v.VC[to] < 0.3 || v.isQueue(to)) continue;
        var since = ts - v.linkStart(fj - v.adjStart[FI]) - 0.26;
        if (since <= 0) continue;
        var st = v.edgeStyleOf(fe);
        o.fillStyle = st === 0 ? v.edgeTone(to) : (st === 4 || st === 1 ? colors.conflict : colors.pending);
        for (var dot = 0; dot < 2; dot++) {
          var u = (since * 0.42 + dot * 0.5 + fj * 0.071) % 1;
          var pt = curvePoint(SX[FI], SY[FI], SX[to], SY[to], u);
          var fade = Math.sin(u * Math.PI);
          o.globalAlpha = 0.25 * fade; o.beginPath(); o.arc(pt[0], pt[1], 5, 0, Math.PI * 2); o.fill();
          o.globalAlpha = 0.95 * fade; o.beginPath(); o.arc(pt[0], pt[1], 1.9, 0, Math.PI * 2); o.fill();
        }
      }
      o.globalAlpha = 1;
    }
    // The note under the pointer (or the one whose card lingers a moment after it) stands out, faded or not:
    // a soft glow of its colour, the note itself at full strength, and a ring (QA-2026-12-09-404)
    var hov = v.hovered >= 0 ? v.hovered : v.hoverCard, sel = v.selected;
    v.marked = -1;
    if (hov >= 0 && hov !== sel && v.nodeBucket[hov] >= 0) {
      var st = v.styles[v.STY[hov]], hr = SR[hov];
      v.marked = hov;
      var glow = o.createRadialGradient(SX[hov], SY[hov], hr * 0.5, SX[hov], SY[hov], hr + 14);
      glow.addColorStop(0, st.color); glow.addColorStop(1, "rgba(0,0,0,0)");
      o.globalAlpha = v.dark ? 0.55 : 0.35; o.fillStyle = glow;
      o.beginPath(); o.arc(SX[hov], SY[hov], hr + 14, 0, Math.PI * 2); o.fill();
      o.globalAlpha = 1; o.fillStyle = st.color;
      if (st.shape === 1) v.drawFile(o, SX[hov], SY[hov], hr, 1, st.color); // a file or an agent keeps its own drawing
      else if (st.shape === 3) v.drawAgent(o, v.nodes[hov].label, SX[hov], SY[hov], hr, 1, st.color);
      else { o.beginPath(); shapePath(o, st.shape, SX[hov], SY[hov], hr); o.fill(); }
      if (st.shape === 5 && hr >= 2.4) { o.strokeStyle = st.color; o.lineWidth = Math.max(1, hr * 0.12); o.beginPath(); o.arc(SX[hov], SY[hov], hr * 0.92, 0, Math.PI * 2); o.stroke(); }
      o.strokeStyle = colors.ink; o.lineWidth = 2; o.globalAlpha = 0.9;
      o.beginPath(); o.arc(SX[hov], SY[hov], hr + 3.5, 0, Math.PI * 2); o.stroke();
    }
    o.strokeStyle = colors.ink;
    if (sel >= 0 && v.nodeBucket[sel] >= 0 && v.VC[sel] > 0.05) {
      var x = SX[sel], y = SY[sel], r = SR[sel];
      o.globalAlpha = 1; o.lineWidth = 2.2;
      o.beginPath(); o.arc(x, y, r + 4.5, 0, Math.PI * 2); o.stroke();
      var breath = 0.5 - 0.5 * Math.cos((ts - v.selT) * Math.PI * 2 / 2.8); // one breath every 2.8 s, starting still
      o.globalAlpha = 0.10 + 0.10 * breath; o.lineWidth = 5;
      o.beginPath(); o.arc(x, y, r + 9 + 2.5 * breath, 0, Math.PI * 2); o.stroke();
      var p = v.pulse.i === sel ? (now - v.pulse.t) / 700 : 1;
      if (p < 1) {
        o.globalAlpha = 0.5 * (1 - p) * (1 - p); o.lineWidth = 2;
        o.beginPath(); o.arc(x, y, r + 5 + 30 * easeOut(p), 0, Math.PI * 2); o.stroke();
      }
    }
    o.globalAlpha = 1;
  };
}
