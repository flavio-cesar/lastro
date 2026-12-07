/* Motion: springs in closed form, so a value is a pure function of the time since
 * its change. Nothing drifts, nothing integrates node by node.
 *   fast    k 400, critical: a state change (filter, highlight), 2% in 0.29 s
 *   camera  k 170, d 26 (about critical): the eye travels, 2% in 0.45 s
 *   wheel   k 320, d 30: follows the hand, almost no lag
 *   pop     k 180, d 17: a node arriving, about 8% past its size, then still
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
