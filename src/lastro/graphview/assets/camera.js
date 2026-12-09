/* The camera: where the map sits on the screen. A damped spring on x, y and the
 * log of the zoom; "see everything" frames what is on the map, a little above the
 * middle (the optical centre), and leaves room for the side panel or the sheet. */

import { clamp } from "./dom.js";
import { CAM } from "./motion.js";

export const TILT = 1;

export function installCamera(v) {
  v.W = 0; v.H = 0; v.DPR = 1;
  v.cam = { x: 0, y: 0, k: 1 }; v.tgt = { x: 0, y: 0, k: 1 };
  v.camV = { x: 0, y: 0, z: 0 }; v.camSpring = CAM.focus; v.userMoved = false;
  v.para = { x: 0, y: 0, tx: 0, ty: 0 };

  // What lies over the map: the panel on the right, or on a phone the sheet from below; in a host, its
  // own drawer over the map (setCover). The camera aims at the part of the map left in view.
  v.cover = { right: 0, bottom: 0 };
  function panelW() { var own = v.panelOpen() && v.W > 760 ? Math.min(420, (v.W - v.cover.right) * 0.45) : 0; return Math.min(v.cover.right + own, v.W - 40); }

  // Room (QA-2026-12-09-402 and 406). With the host's drawer over its right side (a tablet), the block keeps
  // its top bar, panels and key left of the drawer (--graph-cover-r), and the list of notes folds away behind
  // its button, as on a phone, so the map keeps the room beside the drawer; so does it whenever the map beside
  // the list would be narrower than MAP_MIN. On a narrow map the key folds behind its button too, so it never
  // sits on the notes.
  var MAP_MIN = 320, SIDE_W = 300, KEY_MIN = 560;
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
  // the selected note stays in the part of the map left in view: if the camera would leave it out, it moves to
  // put it in the middle of that part, at the same zoom
  function keepInView() {
    var i = v.selected, tgt = v.tgt, k = tgt.k, r = v.R[i] * k + 12;
    var sx = v.W / 2 + (v.X[i] - tgt.x) * k, sy = v.H / 2 + (v.Y[i] - tgt.y) * k * TILT;
    if (sx - r < 0 || sx + r > v.W - panelW() || sy - r < 0 || sy + r > v.H - v.sheetH()) {
      tgt.x = v.X[i] + v.insetX() / k; tgt.y = v.Y[i] + v.insetY() / (k * TILT);
      v.camSpring = CAM.focus;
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
  // map and the selected note was not in them). The selected note stays in the part left in view: if
  // the camera would leave it out, it moves to put it in the middle of that part, at the same zoom.
  v.setCover = function (c) {
    var right = Math.max(0, Math.round(+(c && c.right) || 0)), bottom = Math.max(0, Math.round(+(c && c.bottom) || 0));
    if (right === v.cover.right && bottom === v.cover.bottom) return;
    v.cover = { right: right, bottom: bottom };
    v.room();
    if (v.selected >= 0) keepInView();
    else if (!v.userMoved) v.fit();
    v.kick();
  };
  function opticalY(k) { return v.H * 0.025 / (k * TILT); }
  v.fit = function (instant) {
    var tgt = v.tgt, box = v.box;
    tgt.k = v.fitK(); tgt.x = (box.x0 + box.x1) / 2 + v.insetX() / tgt.k; tgt.y = (box.y0 + box.y1) / 2 + opticalY(tgt.k) + v.insetY() / tgt.k;
    v.camSpring = CAM.focus;
    if (instant) { v.cam.x = tgt.x; v.cam.y = tgt.y; v.cam.k = tgt.k; v.camV.x = v.camV.y = v.camV.z = 0; }
    v.kick();
  };
  v.zoomAt = function (sx, sy, factor) {
    var tgt = v.tgt, base = v.fitK(), W = v.W, H = v.H;
    var k = clamp(tgt.k * factor, base * 0.5, base * 60);
    var wx = (sx - W / 2) / tgt.k + tgt.x, wy = (sy - H / 2) / (tgt.k * TILT) + tgt.y;
    tgt.k = k; tgt.x = wx - (sx - W / 2) / k; tgt.y = wy - (sy - H / 2) / (k * TILT);
    v.camSpring = CAM.wheel;
    v.userMoved = true;
    v.kick();
  };
  v.focusNode = function (i, minK) {
    var tgt = v.tgt, k = Math.max(tgt.k, minK || v.fitK() * 1.8);
    tgt.k = Math.min(k, v.fitK() * 60);
    tgt.x = v.X[i] + v.insetX() / tgt.k; tgt.y = v.Y[i] + v.insetY() / (tgt.k * TILT);
    v.camSpring = CAM.focus;
    v.userMoved = true;
    v.kick();
  };
  // a damped spring on x, y and the log of the zoom, in small fixed steps
  v.stepCamera = function (dt) {
    var cam = v.cam, tgt = v.tgt, camV = v.camV;
    var k = v.camSpring[0], d = v.camSpring[1], steps = Math.ceil(dt / 8), h = dt / 1000 / steps;
    var z = Math.log(cam.k), tz = Math.log(tgt.k);
    for (var s = 0; s < steps; s++) {
      camV.x += (-k * (cam.x - tgt.x) - d * camV.x) * h; cam.x += camV.x * h;
      camV.y += (-k * (cam.y - tgt.y) - d * camV.y) * h; cam.y += camV.y * h;
      camV.z += (-k * (z - tz) - d * camV.z) * h; z += camV.z * h;
    }
    cam.k = Math.exp(z);
    var px = Math.abs(tgt.x - cam.x) * cam.k + Math.abs(tgt.y - cam.y) * cam.k + Math.abs(tz - z) * 400;
    var speed = (Math.abs(camV.x) + Math.abs(camV.y)) * cam.k + Math.abs(camV.z) * 400;
    if (px < 0.08 && speed < 0.5) { cam.x = tgt.x; cam.y = tgt.y; cam.k = tgt.k; camV.x = camV.y = camV.z = 0; return false; }
    return true;
  };
  // parallax: while the hand drags, far rings trail a few pixels behind, then settle back
  v.stepParallax = function (dt) {
    var para = v.para, a = 1 - Math.exp(-dt / 90), decay = Math.exp(-dt / 140);
    para.tx *= decay; para.ty *= decay;
    para.x += (para.tx - para.x) * a; para.y += (para.ty - para.y) * a;
    if (Math.abs(para.x) + Math.abs(para.y) + Math.abs(para.tx) + Math.abs(para.ty) < 0.05) { para.x = para.y = para.tx = para.ty = 0; return false; }
    return true;
  };
  v.resize = function () {
    v.room();
    var rect = v.canvas.getBoundingClientRect();
    if (rect.width === v.W && rect.height === v.H) return;
    v.DPR = Math.min(window.devicePixelRatio || 1, 2);
    v.W = Math.max(1, rect.width); v.H = Math.max(1, rect.height);
    [v.canvas, v.overlay, v.labelCanvas].forEach(function (c) { c.width = Math.round(v.W * v.DPR); c.height = Math.round(v.H * v.DPR); });
    if (!v.userMoved) v.fit(true);
    else if (v.selected >= 0) keepInView(); // a resized window keeps the selected note in sight (QA-2026-12-09-402)
    v.kick();
  };
}
