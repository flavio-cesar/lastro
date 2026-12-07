// Movement with mass for the interface: springs in closed form, turned into CSS linear() easings for the
// Web Animations API, and FLIP for lists that close or open a gap. Only transform and opacity move.
//
//   spring(k, d)        an easing string (k stiffness, d damping, mass 1) and its settle time in ms
//   flip(elements, change, spring)   measure, change the DOM, animate each element from where it was
//
// Presets follow the motion studio's table: quick (buttons), standard (cards, containers), gentle
// (a card arriving: a light ~7% overshoot), heavy (big type, no overshoot).

export const SPRING = {
  quick: [320, 30],
  standard: [170, 26],
  gentle: [180, 17],
  heavy: [140, 25],
};

const cache = new Map();

// Position of a damped spring from 0 to 1 at time t (seconds), exact in the three regimes.
function at(t, k, d) {
  const w0 = Math.sqrt(k), z = d / (2 * w0);
  if (z < 1) {
    const wd = w0 * Math.sqrt(1 - z * z);
    return 1 - Math.exp(-z * w0 * t) * (Math.cos(wd * t) + (z * w0 / wd) * Math.sin(wd * t));
  }
  if (z === 1) return 1 - Math.exp(-w0 * t) * (1 + w0 * t);
  const r1 = -w0 * (z - Math.sqrt(z * z - 1)), r2 = -w0 * (z + Math.sqrt(z * z - 1));
  return 1 - (r2 * Math.exp(r1 * t) - r1 * Math.exp(r2 * t)) / (r2 - r1);
}

export function spring(name) {
  const [k, d] = Array.isArray(name) ? name : SPRING[name] || SPRING.standard;
  const key = k + ":" + d;
  if (cache.has(key)) return cache.get(key);
  let settle = 0.05;
  while (settle < 3 && Math.abs(1 - at(settle, k, d)) > 0.001) settle += 0.01;
  const steps = 40, points = [];
  for (let i = 0; i <= steps; i++) points.push(+at((settle * i) / steps, k, d).toFixed(4));
  points[steps] = 1;
  const value = { easing: `linear(${points.join(", ")})`, duration: Math.round(settle * 1000) };
  cache.set(key, value);
  return value;
}

// FLIP: First (measure), Last (change the DOM, measure again), Invert, Play (with a spring).
export function flip(elements, change, name = "standard") {
  const first = new Map(elements.map((el) => [el, el.getBoundingClientRect().top]));
  change();
  const { easing, duration } = spring(name);
  const moves = [];
  for (const [el, top] of first) {
    if (!el.isConnected) continue;
    const dy = top - el.getBoundingClientRect().top;
    if (Math.abs(dy) < 0.5) continue;
    moves.push(el.animate([{ transform: `translateY(${dy}px)` }, { transform: "translateY(0)" }], { duration, easing }));
  }
  return Promise.all(moves.map((m) => m.finished.catch(() => null)));
}

// one animation that holds its last frame; returns it (await play(...).finished, cancel it to undo)
export function play(el, frames, options) {
  const anim = el.animate(frames, { fill: "both", ...options });
  anim.finished.catch(() => null);
  return anim;
}
