/* The camera: where the map sits on the screen. The hand (wheel, keys) moves it on a damped spring on
 * x, y and the log of the zoom; a trip to a note or to the whole map is a timed travel, longer the
 * farther it goes, with a soft departure and a soft arrival (QA-2026-12-10 F-03). "See everything"
 * frames what is on the map, a little above the middle (the optical centre), and leaves room for the
 * side panel or the sheet. When the room in view changes with a host's drawer (its size, or what it
 * covers), the picture slides to the new middle on the drawer's own duration and curve (F-04). */

import { clamp } from "./dom.js";
import { CAM, TRIP, bezier, easeFrom } from "./motion.js";

export const TILT = 1;

export function installCamera(v) {
  v.W = 0; v.H = 0; v.DPR = 1; v.at = { x: 0, y: 0 }; // the canvas size, and where it sits on the page
  v.cam = { x: 0, y: 0, k: 1 }; v.tgt = { x: 0, y: 0, k: 1 };
  v.camV = { x: 0, y: 0, z: 0 }; v.camSpring = CAM.focus; v.userMoved = false;
  v.para = { x: 0, y: 0, tx: 0, ty: 0 };
  // `base` is where the camera is; v.cam is what is drawn: base, less the slide still to give back
  var base = { x: 0, y: 0, k: 1 }, wrote = { x: NaN, y: NaN, k: NaN }, trip = null, slide = null, glide = null;
  var tripEase = bezier(TRIP.curve[0], TRIP.curve[1], TRIP.curve[2], TRIP.curve[3]);

  // What lies over the map: the panel on the right, or on a phone the sheet from below; in a host, its
  // own drawer over the map (setCover). The camera aims at the part of the map left in view.
  v.cover = { right: 0, bottom: 0 };
  function panelW() { var own = v.panelOpen() && v.W > 760 ? Math.min(420, (v.W - v.cover.right) * 0.45) : 0; return Math.min(v.cover.right + own, v.W - 40); }

  // Room (QA-2026-12-09-402 and 406). With the host's drawer over its right side (a tablet), the block keeps
  // its top bar, panels and key left of the drawer (--graph-cover-r), and the list of notes folds away behind
  // its button, as on a phone, so the map keeps the room beside the drawer; so does it whenever the map beside
  // the list would be narrower than MAP_MIN. On a narrow map the key folds behind its button too, so it never
  // sits on the notes.
  var MAP_MIN = 320, SIDE_W = 300, KEY_MIN = 640; // below 640 px of map the key starts folded: open, it would leave the notes near it no room for a card
  v.room = function () {
    var root = v.root, full = root.clientWidth, right = v.cover.right;
    if (!full) return;
    var phone = window.matchMedia ? matchMedia("(max-width: 760px)").matches : full <= 760;
    var compact = !phone && (right > 0 || full - right - SIDE_W < MAP_MIN);
    var mapW = full - right - (phone || compact ? 0 : SIDE_W);
    root.style.setProperty("--graph-cover-r", right + "px");
    var changed = root.hasAttribute("data-compact") !== compact || root.hasAttribute("data-key-fold") !== (!phone && mapW < KEY_MIN);
    root.toggleAttribute("data-compact", compact);
    root.toggleAttribute("data-key-fold", !phone && mapW < KEY_MIN);
    if (changed) v.kick(); // the names step aside from the key, or take the room back
  };

  // --- trips and slides ------------------------------------------------------------------------------
  // A trip: from where the camera is to (x, y, k). Timed by the distance on screen unless the caller gives
  // {ms, ease}; far trips step the zoom back a touch halfway, as an eye would. It starts with the speed the
  // camera already has, so a new click halfway through bends the path instead of jolting it.
  // A short hop (from one note to one nearby, the drawer open: the owner likes it as it is) stays on the spring.
  function travel(x, y, k, timing) {
    var tgt = v.tgt;
    tgt.x = x; tgt.y = y; tgt.k = k;
    v.camSpring = CAM.focus;
    var z0 = Math.log(base.k), z1 = Math.log(k), span = Math.max(1, Math.hypot(v.W, v.H));
    var px = Math.hypot((x - base.x) * base.k, (y - base.y) * base.k * TILT) + Math.abs(z1 - z0) * span * 0.35;
    var far = Math.min(1, px / span);
    if (!timing && far < TRIP.hop) { trip = null; v.kick(); return; } // the spring takes it from here, speed and all
    var t = timing || { ms: TRIP.near + (TRIP.far - TRIP.near) * Math.sqrt((far - TRIP.hop) / (1 - TRIP.hop)), ease: tripEase };
    trip = { x0: base.x, y0: base.y, z0: z0, x1: x, y1: y, z1: z1, vx: v.camV.x, vy: v.camV.y, vz: v.camV.z,
      t0: performance.now(), ms: Math.max(1, t.ms), ease: t.ease || tripEase, dip: timing ? 0 : Math.max(0, far - 0.5) * 0.22 };
    v.kick();
  }
  v.travel = travel;
  v.stopTrip = function () { if (trip) { trip = null; v.tgt.x = base.x; v.tgt.y = base.y; v.tgt.k = base.k; } };
  function tripAt(now, dt) {
    var p = Math.min(1, (now - trip.t0) / trip.ms), e = trip.ease(p), T = trip.ms / 1000, g = p * (1 - p) * (1 - p) * T;
    var x = trip.x0 + (trip.x1 - trip.x0) * e + trip.vx * g, y = trip.y0 + (trip.y1 - trip.y0) * e + trip.vy * g;
    var z = trip.z0 + (trip.z1 - trip.z0) * e + trip.vz * g + Math.log(1 - trip.dip * Math.sin(Math.PI * e));
    var s = Math.max(0.001, dt / 1000), camV = v.camV;
    if (p >= 1) { x = trip.x1; y = trip.y1; z = trip.z1; camV.x = camV.y = camV.z = 0; trip = null; }
    else { camV.x = (x - base.x) / s; camV.y = (y - base.y) / s; camV.z = (z - Math.log(base.k)) / s; }
    base.x = x; base.y = y; base.k = Math.exp(z);
  }
  // A slide: the picture moved by (sx, sy) screen px now, given back over {ms, ease}; t0 on the page's clock,
  // or null to start with the next frame. What was in the middle of the room stays in its middle all along.
  // Given the host's Animation itself, the slide reads its clock: the same time, frame by frame, as the drawer;
  // once the host ends that animation (the drawer hidden), the slide ends in the same frame.
  function slideLeft(now) {
    if (!slide) return { x: 0, y: 0 };
    var a = slide.anim, at = a && a.playState !== "idle" && typeof a.currentTime === "number" ? a.currentTime : null;
    if (at !== null) slide.seen = true;
    var p = at !== null ? Math.min(1, at / slide.ms) : slide.seen ? 1 : slide.t0 === null ? 0 : Math.min(1, (now - slide.t0) / slide.ms), r = 1 - slide.ease(p);
    return { x: slide.x * r, y: slide.y * r, done: p >= 1 };
  }
  function slideBy(sx, sy, timing, t0) {
    var left = slideLeft(performance.now());
    slide = { x: left.x + sx, y: left.y + sy, t0: t0 === undefined ? null : t0, ms: Math.max(1, timing.ms), ease: timing.ease, anim: timing.anim || null };
    show({ x: slide.x, y: slide.y });
  }
  function show(off) {
    var cam = v.cam;
    cam.x = base.x - off.x / base.k; cam.y = base.y - off.y / (base.k * TILT); cam.k = base.k;
    wrote.x = cam.x; wrote.y = cam.y; wrote.k = cam.k;
  }
  // everything the camera aims at moves by (dx, dy) in map units: where it is, where it goes
  function shiftBy(dx, dy) {
    base.x += dx; base.y += dy; v.tgt.x += dx; v.tgt.y += dy;
    if (trip) { trip.x0 += dx; trip.x1 += dx; trip.y0 += dy; trip.y1 += dy; }
  }
  // The host says how its next change of room moves (its drawer's duration and curve): the slide that
  // change starts, in this frame or the next, takes them
  // (ease: a function of 0..1, or a CSS timing function as getComputedStyle says it; anim: the host's Animation)
  v.glide = function (timing) {
    glide = timing && timing.ms > 0 ? { ms: timing.ms, ease: typeof timing.ease === "function" ? timing.ease : easeFrom(timing.ease),
      anim: timing.anim || null, at: performance.now() } : null;
  };
  function glideNow() { return glide && performance.now() - glide.at < 250 ? glide : null; }
  function frameTime() { var t = document.timeline && document.timeline.currentTime; return typeof t === "number" ? t : performance.now(); }

  // the selected note stays in the part of the map left in view: if the camera would leave it out, it moves to
  // put it in the middle of that part, at the same zoom
  function keepInView(timing) {
    var i = v.selected, tgt = v.tgt, k = tgt.k, r = v.R[i] * k + 12;
    var sx = v.W / 2 + (v.X[i] - tgt.x) * k, sy = v.H / 2 + (v.Y[i] - tgt.y) * k * TILT;
    if (sx - r < 0 || sx + r > v.W - panelW() || sy - r < 0 || sy + r > v.H - v.sheetH()) {
      travel(v.X[i] + v.insetX() / k, v.Y[i] + v.insetY() / (k * TILT), k, timing);
    }
  }
  v.fitK = function () {
    var box = v.box, bw = Math.max(1, box.x1 - box.x0), bh = Math.max(1, box.y1 - box.y0);
    var freeW = v.W - panelW(), freeH = Math.max(40, v.H - v.sheetH());
    return Math.max(0.02, Math.min(freeW * 0.84 / bw, freeH * 0.84 / bh));
  };
  v.insetX = function () { return panelW() / 2; };
  v.insetY = function () { return v.sheetH() / 2; };
  // on a phone the panel is a sheet from the bottom: aim at the part of the map above it.
  // Its content arrives after the camera sets off, so count on its full height (64vh in the CSS)
  v.sheetH = function () { return Math.max(v.W > 760 || !v.panelOpen() ? 0 : v.H * 0.64 + 8, Math.min(v.cover.bottom, v.H - 40)); };
  // The host's drawer over the map changed (QA-2026-12-09-305: on a phone the note's sheet left 93 px of
  // map and the selected note was not in them). The selected note stays in the part left in view.
  // With the drawer's timing (glide), what was in the middle of the part in view slides to the middle of
  // the new part with the drawer, in the same frames (QA-2026-12-10 F-04).
  v.setCover = function (c) {
    var right = Math.max(0, Math.round(+(c && c.right) || 0)), bottom = Math.max(0, Math.round(+(c && c.bottom) || 0));
    if (right === v.cover.right && bottom === v.cover.bottom) return;
    var dR = right - v.cover.right, dB = bottom - v.cover.bottom, g = glideNow();
    v.cover = { right: right, bottom: bottom };
    v.room();
    if (g && !v.userMoved && v.selected < 0) v.fit(false, g);
    else if (g) {
      var k = v.tgt.k, dx = dR / (2 * k), dy = dB / (2 * k * TILT);
      shiftBy(dx, dy);
      slideBy(dx * base.k, dy * base.k * TILT, g, null);
      if (v.selected >= 0) keepInView(g);
    } else if (v.selected >= 0) keepInView();
    else if (!v.userMoved) v.fit();
    v.kick();
  };
  function opticalY(k) { return v.H * 0.025 / (k * TILT); }
  // timing: {ms, ease} to travel on a host's curve; without it, a trip timed by its distance
  v.fit = function (instant, timing) {
    var box = v.box, k = v.fitK();
    var x = (box.x0 + box.x1) / 2 + v.insetX() / k, y = (box.y0 + box.y1) / 2 + opticalY(k) + v.insetY() / k;
    if (instant) {
      var tgt = v.tgt;
      tgt.k = base.k = v.cam.k = k; tgt.x = base.x = v.cam.x = x; tgt.y = base.y = v.cam.y = y;
      v.camV.x = v.camV.y = v.camV.z = 0; trip = slide = null; show({ x: 0, y: 0 });
      v.camSpring = CAM.focus;
      v.kick();
      return;
    }
    travel(x, y, k, timing);
  };
  v.zoomAt = function (sx, sy, factor) {
    v.stopTrip();
    var tgt = v.tgt, fit = v.fitK(), W = v.W, H = v.H;
    var k = clamp(tgt.k * factor, fit * 0.5, fit * 60);
    var wx = (sx - W / 2) / tgt.k + tgt.x, wy = (sy - H / 2) / (tgt.k * TILT) + tgt.y;
    tgt.k = k; tgt.x = wx - (sx - W / 2) / k; tgt.y = wy - (sy - H / 2) / (k * TILT);
    v.camSpring = CAM.wheel;
    v.userMoved = true;
    v.kick();
  };
  v.focusNode = function (i, minK) {
    var k = Math.min(Math.max(v.tgt.k, minK || v.fitK() * 1.8), v.fitK() * 60);
    v.userMoved = true;
    travel(v.X[i] + v.insetX() / k, v.Y[i] + v.insetY() / (k * TILT), k);
  };
  // One step: a trip in progress, else the spring towards the target; then the slide still to give back.
  // Someone who set v.cam by hand (a drag, a pinch, the opening) said where the camera is: trip and slide end.
  v.stepCamera = function (dt) {
    var cam = v.cam, tgt = v.tgt, camV = v.camV, now = performance.now(), moving = true;
    if (cam.x !== wrote.x || cam.y !== wrote.y || cam.k !== wrote.k) { base.x = cam.x; base.y = cam.y; base.k = cam.k; trip = slide = null; }
    if (trip) tripAt(now, dt);
    else {
      var k = v.camSpring[0], d = v.camSpring[1], steps = Math.ceil(dt / 8), h = dt / 1000 / steps;
      var z = Math.log(base.k), tz = Math.log(tgt.k);
      for (var s = 0; s < steps; s++) {
        camV.x += (-k * (base.x - tgt.x) - d * camV.x) * h; base.x += camV.x * h;
        camV.y += (-k * (base.y - tgt.y) - d * camV.y) * h; base.y += camV.y * h;
        camV.z += (-k * (z - tz) - d * camV.z) * h; z += camV.z * h;
      }
      base.k = Math.exp(z);
      var px = Math.abs(tgt.x - base.x) * base.k + Math.abs(tgt.y - base.y) * base.k + Math.abs(tz - z) * 400;
      var speed = (Math.abs(camV.x) + Math.abs(camV.y)) * base.k + Math.abs(camV.z) * 400;
      if (px < 0.08 && speed < 0.5) { base.x = tgt.x; base.y = tgt.y; base.k = tgt.k; camV.x = camV.y = camV.z = 0; moving = false; }
    }
    if (slide && slide.t0 === null) slide.t0 = now;
    var off = slideLeft(now);
    if (off.done) { slide = null; off = { x: 0, y: 0 }; moving = true; }
    else if (slide) moving = true;
    show(off);
    return moving;
  };
  // parallax: while the hand drags, far rings trail a few pixels behind, then settle back
  v.stepParallax = function (dt) {
    var para = v.para, a = 1 - Math.exp(-dt / 90), decay = Math.exp(-dt / 140);
    para.tx *= decay; para.ty *= decay;
    para.x += (para.tx - para.x) * a; para.y += (para.ty - para.y) * a;
    if (Math.abs(para.x) + Math.abs(para.y) + Math.abs(para.tx) + Math.abs(para.ty) < 0.05) { para.x = para.y = para.tx = para.ty = 0; return false; }
    return true;
  };
  // The canvas changed size or place (a window resized, a host's drawer took or gave room beside it). With
  // the drawer's timing, the middle of the old canvas slides to the middle of the new one on its curve; the
  // map is drawn at once, so no frame shows the canvas cleared.
  v.resize = function () {
    v.room();
    var rect = v.canvas.getBoundingClientRect();
    if (rect.width === v.W && rect.height === v.H && rect.left === v.at.x && rect.top === v.at.y) return;
    var had = v.W > 1, g = had && glideNow();
    var midX = v.at.x + v.W / 2, midY = v.at.y + v.H / 2;
    v.at = { x: rect.left, y: rect.top };
    if (rect.width !== v.W || rect.height !== v.H) {
      v.DPR = Math.min(window.devicePixelRatio || 1, 2);
      v.W = Math.max(1, rect.width); v.H = Math.max(1, rect.height);
      [v.canvas, v.overlay, v.labelCanvas].forEach(function (c) { c.width = Math.round(v.W * v.DPR); c.height = Math.round(v.H * v.DPR); });
    }
    if (g) {
      slideBy(midX - (rect.left + v.W / 2), midY - (rect.top + v.H / 2), g, frameTime());
      if (!v.userMoved) v.fit(false, g);
      else if (v.selected >= 0) keepInView(g);
    } else if (!v.userMoved) v.fit(true);
    else if (v.selected >= 0) keepInView(); // a resized window keeps the selected note in sight (QA-2026-12-09-402)
    if (had && v.draw) { var now = performance.now(); v.draw(now); v.drawOverlay(now); }
    v.kick();
  };
}
