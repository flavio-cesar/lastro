/* One frame: where each note lands on the screen, then the layers from the back
 * (stage, pools, orb, links, notes) to the front (overlay, names). The loop runs
 * only while something moves; a still map costs nothing. */

import { crit, W_FAST } from "../motion.js";
import { TILT } from "../camera.js";
import { installSymbols } from "./symbols.js";

export function installFrame(v) {
  installSymbols(v);
  v.DIM = 0.09; // what is out of focus falls this far: the eye goes straight to what is lit
  v.rich = true; v.raf = 0; v.animUntil = 0; v.entranceEnd = 0; v.entranceReported = false;
  v.edgesIn = { at: 0, len: 0 }; v.labelsAt = 0; v.entryT0 = 0; v.pingUntil = 0;
  v.pulse = { i: -1, t: 0 };
  var lastT = 0, baseDirty = true, frameMax = 0, slowFrames = 0;
  var html = document.documentElement;

  v.focusActive = function () { return v.selected >= 0 || v.hoverI >= 0 || v.searchSet !== null; };
  // the note in focus: the one clicked, else the one under the pointer
  v.focusIndex = function () { return v.selected >= 0 ? v.selected : v.hoverI; };
  v.schedule = function (until) { if (until > v.animUntil) v.animUntil = until; };
  v.kick = function () { baseDirty = true; if (!v.raf && !v.dead) v.raf = requestAnimationFrame(frame); };
  v.kickOverlay = function () { if (!v.raf && !v.dead) v.raf = requestAnimationFrame(frame); };

  // what the filters and the focus ask for, as springs from the moment of the change
  v.updateValues = function (ts) {
    var N = v.N, VC = v.VC, EC = v.EC, V0 = v.V0, VT = v.VT, VS = v.VS, E0 = v.E0, ET = v.ET, ESS = v.ESS;
    for (var i = 0; i < N; i++) {
      VC[i] = crit(V0[i], VT[i], ts - VS[i], W_FAST);
      EC[i] = crit(E0[i], ET[i], ts - ESS[i], W_FAST);
    }
  };

  v.draw = function (now) {
    var ctx = v.ctx, cam = v.cam, k = cam.k, ky = k * TILT, W = v.W, H = v.H;
    var cx = W / 2 - cam.x * k, cy = H / 2 - cam.y * ky;
    var ts = now / 1000, entering = ts < v.entranceEnd;
    ctx.setTransform(v.DPR, 0, 0, v.DPR, 0, 0);
    v.paintBackground(cx, cy, k);
    // where each note lands: its depth (outer rings sit back a touch) and, while the
    // hand drags, a parallax that lets the far rings trail behind the near ones
    var N = v.N, X = v.X, Y = v.Y, SX = v.SX, SY = v.SY, px = v.para.x, py = v.para.y, rFit = Math.max(1, v.rFit);
    for (var i = 0; i < N; i++) {
      var lag = Math.min(1.4, Math.hypot(X[i], Y[i]) / rFit) * 0.9;
      SX[i] = cx + X[i] * k + px * lag;
      SY[i] = cy + Y[i] * ky + py * lag;
    }
    var focusing = v.focusActive();
    // each community sits on a faint pool of its own colour, painted once in map units and stamped here
    if (v.rich) {
      var plate = v.poolPlate();
      if (plate) {
        ctx.globalAlpha = (entering ? Math.min(1, Math.max(0, (ts - v.entryT0 - 0.25) / 0.6)) : 1) * (focusing ? 0.4 : 1);
        ctx.drawImage(plate.canvas, cx + plate.x0 * k, cy + plate.y0 * ky, plate.w * k, plate.h * ky);
        ctx.globalAlpha = 1;
      }
    }
    v.drawOrb(cx, cy, k, ts, entering, focusing);
    var FI = v.focusIndex();
    // files and agents go under the links, the notes over them: no link is lost under a file or an agent (F-09)
    v.measureNodes(ts, entering, focusing, FI, k);
    v.drawContextNodes();
    v.drawEdges(ts, focusing, FI);
    v.drawNodes(ts, entering, focusing, FI, k);
    // names come last, on their own layer above everything, once the shapes have settled
    v.drawLabels(ts, cx, cy, k, focusing, entering, focusing);
  };

  function frame() {
    v.raf = 0;
    if (v.dead) return;
    // one clock for everything: the springs were started with performance.now(),
    // and some browsers (headless ones with virtual time) stamp frames on another base
    var now = performance.now();
    var dt = lastT ? Math.min(1000, now - lastT) : 16; // the springs take the real time that passed, in 8 ms steps
    lastT = now;
    var ts = now / 1000;
    var moving = v.stepCamera(dt);
    var drifting = v.stepParallax(dt);
    var animating = ts < v.animUntil;
    if (moving || drifting || animating || baseDirty) {
      var t0 = performance.now();
      if (animating || baseDirty) v.updateValues(ts);
      v.draw(now);
      baseDirty = false;
      var spent = performance.now() - t0;
      frameMax = Math.max(frameMax, spent);
      // a device that cannot hold the opening at 40 frames a second gets the flat map
      if (v.rich && !v.entranceReported && spent > 24 && ts > v.entryT0 + 0.15 && ++slowFrames >= 3) {
        v.rich = false; html.setAttribute("data-quality", "flat");
      }
    }
    v.drawOverlay(now);
    if (!v.entranceReported && ts > v.entranceEnd) {
      v.entranceReported = true;
      html.setAttribute("data-entrance-done-ms", String(Math.round(performance.now())));
      html.setAttribute("data-frame-max-ms", frameMax.toFixed(1));
    }
    // the top layer keeps breathing (the note in focus, the alerts): one circle each per frame
    if (moving || drifting || animating || v.selected >= 0 || v.hoverI >= 0 || v.alertsOnScreen || !v.entranceReported) v.kickOverlay(); else lastT = 0;
  }
}
