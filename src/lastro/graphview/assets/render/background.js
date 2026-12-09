/* The stage: a deep field (navy at night, warm paper by day), a soft pool of light
 * around the orb, a dust of faint particles and a vignette; each community on a
 * faint pool of its own colour; the notebook as a lit orb at the centre. The still
 * parts are drawn once per size and theme into their own canvas, so a frame only
 * stamps them. */

import { ORB, FAMILY_OTHER } from "../state.js";
import { popSpring } from "../motion.js";

export function installBackground(v) {
  v.stage = null; v.pools = null;
  var stageKey = "", poolsKey = "";

  function stagePlate() {
    var W = v.W, H = v.H, DPR = v.DPR, colors = v.colors;
    var key = W + "x" + H + ":" + DPR + ":" + v.dark + ":" + v.rich;
    if (v.stage && stageKey === key) return v.stage;
    stageKey = key;
    var stage = v.stage = document.createElement("canvas");
    stage.width = Math.max(1, Math.round(W * DPR)); stage.height = Math.max(1, Math.round(H * DPR));
    var g = stage.getContext("2d");
    g.setTransform(DPR, 0, 0, DPR, 0, 0);
    var field = g.createLinearGradient(0, 0, 0, H);
    field.addColorStop(0, colors.surface); field.addColorStop(1, colors.page);
    g.fillStyle = field; g.fillRect(0, 0, W, H);
    if (v.rich) {
      // particles at fixed pseudo-random places: the same every time, never moving
      var seed = 7, rnd = function () { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
      var count = Math.round(W * H / 5200);
      g.fillStyle = colors.particle;
      for (var p = 0; p < count; p++) {
        var x = rnd() * W, y = rnd() * H, r = rnd() < 0.85 ? 0.6 : 1.1;
        g.globalAlpha = 0.25 + rnd() * 0.75;
        g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fill();
      }
      g.globalAlpha = 1;
      var edge = g.createRadialGradient(W / 2, H / 2, Math.min(W, H) * 0.42, W / 2, H / 2, Math.hypot(W, H) * 0.62);
      edge.addColorStop(0, "rgba(0,0,0,0)"); edge.addColorStop(1, colors.vignette);
      g.fillStyle = edge; g.fillRect(0, 0, W, H);
    }
    return stage;
  }

  v.poolPlate = function () {
    var box = v.box, dark = v.dark;
    var key = dark + ":" + v.sectors.length + ":" + box.x0 + ":" + box.y1;
    if (v.pools && poolsKey === key) return v.pools;
    poolsKey = key;
    var x0 = box.x0 - 40, y0 = box.y0 - 40, w = box.x1 - box.x0 + 80, h = box.y1 - box.y0 + 80;
    var scale = Math.min(1, 900 / Math.max(w, h));
    var canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(w * scale)); canvas.height = Math.max(1, Math.round(h * scale));
    var g = canvas.getContext("2d");
    v.sectors.forEach(function (s) {
      if (s.n < 3 || s.name === "agents") return;
      var fam = v.familyOf[s.name] || FAMILY_OTHER;
      if (!dark && fam === FAMILY_OTHER) return; // by day a grey pool reads as a stain
      var sx = (s.x - x0) * scale, sy = (s.y - y0) * scale, sr = (s.r + 14) * scale;
      var halo = g.createRadialGradient(sx, sy, 0, sx, sy, sr);
      halo.addColorStop(0, v.famColour[fam]); halo.addColorStop(1, "rgba(0,0,0,0)");
      g.globalAlpha = dark ? 0.1 : 0.05;
      g.fillStyle = halo;
      g.beginPath(); g.arc(sx, sy, sr, 0, Math.PI * 2); g.fill();
    });
    v.pools = { canvas: canvas, x0: x0, y0: y0, w: w, h: h };
    return v.pools;
  };

  // the notebook, at the centre: a lit orb with a fine ring and a dotted orbit. Its
  // name is written on the label layer, above every note (render/labels.js).
  v.drawOrb = function (cx, cy, k, ts, entering, focusing) {
    var ctx = v.ctx, colors = v.colors, dark = v.dark;
    var born = entering ? popSpring(ts - (v.entryT0 - 0.05)) : 1;
    if (born <= 0) return;
    var core = ORB * 0.4 * k * born, ring = ORB * 0.6 * k * born, orbit = ORB * 0.86 * k * born;
    ctx.globalAlpha = focusing ? 0.35 : 1;
    var halo = ctx.createRadialGradient(cx, cy, core * 0.5, cx, cy, ORB * 1.9 * k);
    halo.addColorStop(0, colors.orbRim); halo.addColorStop(1, "rgba(0,0,0,0)");
    ctx.globalAlpha *= dark ? 0.32 : 0.22;
    ctx.fillStyle = halo;
    ctx.beginPath(); ctx.arc(cx, cy, ORB * 1.9 * k, 0, Math.PI * 2); ctx.fill();
    ctx.globalAlpha = focusing ? 0.35 : 1;
    var body = ctx.createRadialGradient(cx - core * 0.35, cy - core * 0.4, core * 0.1, cx, cy, core);
    body.addColorStop(0, colors.orbCore); body.addColorStop(1, colors.orbRim);
    ctx.fillStyle = body;
    ctx.beginPath(); ctx.arc(cx, cy, core, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = colors.orbRim; ctx.lineWidth = 1.2;
    ctx.beginPath(); ctx.arc(cx, cy, ring, 0, Math.PI * 2); ctx.stroke();
    ctx.globalAlpha *= 0.7; ctx.lineWidth = 1.6; ctx.setLineDash([1.2, 5.5]); ctx.lineCap = "round";
    ctx.beginPath(); ctx.arc(cx, cy, orbit, 0, Math.PI * 2); ctx.stroke();
    ctx.setLineDash([]);
    ctx.globalAlpha = 1;
  };

  // The map's foot (camera.js): what was drawn there goes, fading out just above it; on the notes'
  // layer the field comes back under it (`field`), on the layers above it is simply clear.
  v.clearFoot = function (g, field) {
    var W = v.W, H = v.H, top = v.footTop, from = top - v.FOOT_FADE;
    if (!(top < H)) return;
    g.save();
    g.globalCompositeOperation = "destination-out";
    var fade = g.createLinearGradient(0, from, 0, top);
    fade.addColorStop(0, "rgba(0,0,0,0)"); fade.addColorStop(1, "rgba(0,0,0,1)");
    g.fillStyle = fade; g.fillRect(0, from, W, top - from);
    g.fillStyle = "#000"; g.fillRect(0, top, W, H - top);
    if (field) { // drawn behind what is left: the light round the orb first, then the field behind it
      var y0 = Math.max(0, from), plate = stagePlate(), DPR = v.DPR;
      g.globalCompositeOperation = "destination-over";
      g.beginPath(); g.rect(0, y0, W, H - y0); g.clip();
      orbLight(g, light.cx, light.cy, light.k, y0);
      g.drawImage(plate, 0, y0 * DPR, plate.width, plate.height - y0 * DPR, 0, y0, W, H - y0);
    }
    g.restore();
  };

  var light = { cx: 0, cy: 0, k: 1 };
  function orbLight(g, cx, cy, k, y0) {
    var dark = v.dark, reach = Math.max(160, v.rFit * k * (dark ? 1.1 : 1.5));
    var pool = g.createRadialGradient(cx, cy, 0, cx, cy, reach);
    pool.addColorStop(0, v.colors.pool);
    pool.addColorStop(1, "rgba(0,0,0,0)");
    g.globalAlpha = dark ? 0.75 : 0.5;
    g.fillStyle = pool;
    g.fillRect(0, y0, v.W, v.H - y0);
    g.globalAlpha = 1;
  }
  v.paintBackground = function (cx, cy, k) {
    var ctx = v.ctx;
    light.cx = cx; light.cy = cy; light.k = k;
    ctx.drawImage(stagePlate(), 0, 0, v.W, v.H);
    orbLight(ctx, cx, cy, k, 0);
  };
}
