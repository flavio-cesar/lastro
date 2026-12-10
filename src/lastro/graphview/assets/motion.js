/* Motion: springs in closed form, so a value is a pure function of the time since
 * its change. Nothing drifts, nothing integrates node by node.
 *   fast    k 400, critical: a state change (filter, highlight), 2% in 0.29 s
 *   camera  k 170, d 26 (about critical): the eye travels, 2% in 0.45 s
 *   wheel   k 320, d 30: follows the hand, almost no lag
 *   pop     k 180, d 17: a node arriving, about 8% past its size, then still
 *   trip    the camera's travel to a far note or to the whole map: 350 ms to 700 ms far,
 *           soft departure and soft arrival (camera.js); a host's drawer lends its own curve
 * Order of reading, one thing at a time: the rings bloom from the centre out,
 * then the conflict lines draw, then the names appear. On a click the camera
 * moves first, the links grow out of the note, and each neighbour lights up
 * when its link reaches it. Motion is always on. */

export const W_FAST = 20;
export const CAM = { focus: [170, 26], wheel: [320, 30] };
const POP = { w: Math.sqrt(180), z: 17 / (2 * Math.sqrt(180)) };
export const ENTRY = { first: -0.06, ringStep: 0.075, sweep: 0.14, fade: 0.12, edgesAt: 0.78, edgesFor: 0.42, labelsAt: 1.05 };

export function clock() { return performance.now() / 1000; }
export function crit(from, to, tau, w) {
  if (tau <= 0) return from;
  var wt = w * tau;
  return wt > 12 ? to : to + (from - to) * (1 + wt) * Math.exp(-wt);
}
export function popSpring(tau) {
  if (tau <= 0) return 0;
  if (tau > 0.9) return 1;
  var wd = POP.w * Math.sqrt(1 - POP.z * POP.z);
  return 1 - Math.exp(-POP.z * POP.w * tau) * (Math.cos(wd * tau) + (POP.z * POP.w / wd) * Math.sin(wd * tau));
}
export function bump(tau) { var wt = 12 * tau; return tau <= 0 || wt > 9 ? 0 : wt * Math.exp(1 - wt); } // peaks at 1 after 83 ms
export function easeOut(p) { p = p < 0 ? 0 : p > 1 ? 1 : p; return 1 - Math.pow(1 - p, 3); }
export function ramp(ts, from, length) { return ts <= from ? 0 : ts >= from + length ? 1 : (ts - from) / length; }

// A CSS cubic-bezier(x1, y1, x2, y2) as a function of progress 0..1, so the camera can move on the very curve a
// host's CSS animation uses (the note drawer: the map slides with it, QA-2026-12-10 F-04)
export function bezier(x1, y1, x2, y2) {
  function at(a, b, t) { return ((1 - 3 * b + 3 * a) * t + (3 * b - 6 * a)) * t * t + 3 * a * t; }
  function slope(a, b, t) { return 3 * (1 - 3 * b + 3 * a) * t * t + 2 * (3 * b - 6 * a) * t + 3 * a; }
  return function (p) {
    if (p <= 0) return 0;
    if (p >= 1) return 1;
    var t = p;
    for (var i = 0; i < 8; i++) { var s = slope(x1, x2, t), e = at(x1, x2, t) - p; if (Math.abs(e) < 1e-6) break; if (Math.abs(s) < 1e-6) { t = -1; break; } t -= e / s; }
    if (t < 0 || t > 1 || Math.abs(at(x1, x2, t) - p) > 1e-4) { // Newton went astray: halve the interval instead
      var lo = 0, hi = 1;
      for (var j = 0; j < 30; j++) { t = (lo + hi) / 2; if (at(x1, x2, t) < p) lo = t; else hi = t; }
    }
    return at(y1, y2, t);
  };
}
var NAMED = { ease: [0.25, 0.1, 0.25, 1], "ease-in": [0.42, 0, 1, 1], "ease-out": [0, 0, 0.58, 1], "ease-in-out": [0.42, 0, 0.58, 1], linear: [0, 0, 1, 1] };
// a computed animation-timing-function ("cubic-bezier(0.22, 0.8, 0.24, 1)", "ease-out", ...) as a curve
export function easeFrom(text) {
  var s = String(text || "").trim(), m = /^cubic-bezier\(([^)]+)\)$/.exec(s);
  var c = m ? m[1].split(",").map(Number) : NAMED[s];
  if (!c || c.length !== 4 || c.some(isNaN)) c = NAMED.ease;
  return bezier(c[0], c[1], c[2], c[3]);
}
// the camera's own trips (QA-2026-12-10 F-03): a soft departure and a long, soft arrival, 350 ms just past a hop
// to 700 ms across the screen; a hop (under a fifth of the screen's diagonal) keeps the camera spring
export const TRIP = { hop: 0.2, near: 350, far: 700, curve: [0.33, 0, 0.18, 1] };
