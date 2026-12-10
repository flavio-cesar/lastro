/* Colours: the canvas reads the same brand tokens as the CSS (--lt-*). Families
 * are --lt-fam-1..8; red and amber (--lt-danger, --lt-warn) are kept for what
 * needs the person. Two small sprites per theme give the notes their volume. */

import { withAlpha } from "./dom.js";
import { FAMILY_SLOTS, FAMILY_OTHER } from "./state.js";

// files, agents and the queue keep a tone of their own
const CAT_TOKEN = { "c-source": "muted", "c-agent": "text", "c-resolution": "warn", "c-reference": "text-2", "c-other": "muted",
  "c-rule": "text-2", "c-decision": "text-2", "c-state": "muted", "c-memory": "muted" };
export function tokenOfKey(key) { return "--lt-" + (key.indexOf("fam-") === 0 ? key : CAT_TOKEN[key] || "muted"); }
export function catVar(cat) { return "var(" + tokenOfKey("c-" + cat) + ")"; }

export function installTheme(v) {
  v.colors = {}; v.dark = false; v.sprites = {}; v.famColour = {}; v.FONT = "system-ui, sans-serif";

  v.readColors = function () {
    var cs = getComputedStyle(v.root);
    var get = function (name) { return cs.getPropertyValue(name).trim() || "#888"; };
    v.dark = cs.getPropertyValue("color-scheme").trim() === "dark";
    var dark = v.dark;
    v.styles.forEach(function (s) { s.color = get(tokenOfKey(s.key)); });
    var text2 = get("--lt-text-2");
    v.colors = {
      page: get("--lt-bg"), surface: get("--lt-surface"), ink: get("--lt-text"), ink2: text2, ink3: get("--lt-muted"),
      edge: get("--lt-muted"), conflict: get("--lt-danger"), pending: get("--lt-warn"), reference: text2,
      pool: get("--lt-surface-3"), card: get("--lt-surface-3"), cardLine: get("--lt-line"),
      // the notebook's orb wears the one brand colour, ink blue
      orbCore: dark ? get("--lt-text") : get("--lt-surface-3"), orbRim: get("--lt-accent"),
      particle: withAlpha(text2, dark ? 0.3 : 0.2),
      vignette: dark ? "rgba(0,0,0,0.55)" : "rgba(80,60,30,0.05)"
    };
    v.famColour = {};
    FAMILY_SLOTS.concat([FAMILY_OTHER]).forEach(function (key) { v.famColour[key] = get(tokenOfKey(key)); });
    v.FONT = get("--lt-font-ui") || "system-ui, sans-serif";
    // the type scale, in pixels, for the names drawn on the canvas
    v.fs = [13, 15, 17, 21, 26, 33].map(function (fallback, n) {
      var raw = cs.getPropertyValue("--lt-fs-" + (n + 1)).trim(), px = parseFloat(raw);
      return !px ? fallback : /rem$/.test(raw) ? px * 16 : px;
    });
    v.stage = null; // the still background is redrawn for the new theme
    v.pools = null;
    makeSprites();
    if (v.paintGlyphs) v.paintGlyphs(); // the key and the legend draw their symbols in the new theme too
  };

  // Two small pictures drawn once per theme and stamped under and over each note:
  // a soft contact shadow (the light comes from above, so it falls just below) and
  // the volume of a sphere lit from the upper left. Light sits in the scene, never
  // as a glow on the interface.
  function makeSprites() {
    var size = 64, half = size / 2, dark = v.dark;
    var shadow = document.createElement("canvas"); shadow.width = shadow.height = size;
    var g = shadow.getContext("2d");
    var sh = g.createRadialGradient(half, half, 0, half, half, half);
    sh.addColorStop(0, dark ? "rgba(0,0,0,0.55)" : "rgba(40,36,30,0.22)");
    sh.addColorStop(0.55, dark ? "rgba(0,0,0,0.22)" : "rgba(40,36,30,0.08)");
    sh.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = sh; g.fillRect(0, 0, size, size);
    var ball = document.createElement("canvas"); ball.width = ball.height = size;
    g = ball.getContext("2d");
    g.beginPath(); g.arc(half, half, half, 0, Math.PI * 2); g.clip();
    var lit = g.createRadialGradient(half * 0.62, half * 0.55, 0, half * 0.62, half * 0.55, half * 0.9);
    lit.addColorStop(0, dark ? "rgba(255,255,255,0.34)" : "rgba(255,255,255,0.42)");
    lit.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = lit; g.fillRect(0, 0, size, size);
    var rim = g.createRadialGradient(half, half, half * 0.55, half, half, half);
    rim.addColorStop(0, "rgba(0,0,0,0)");
    rim.addColorStop(1, dark ? "rgba(0,0,0,0.32)" : "rgba(20,16,40,0.2)");
    g.fillStyle = rim; g.fillRect(0, 0, size, size);
    v.sprites = { shadow: shadow, ball: ball };
  }
  v.makeSprites = makeSprites;

  // "dark", "light", or null to follow the system. The block always carries a data-theme
  // (the brand tokens switch on it), so following the system means setting it for the system
  function systemDark() { return !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches); }
  v.setTheme = function (theme, keep) {
    v.followSystem = !(theme === "dark" || theme === "light");
    v.root.setAttribute("data-theme", v.followSystem ? (systemDark() ? "dark" : "light") : theme);
    if (keep) { try { localStorage.setItem("lastro-theme", theme || ""); } catch (e) { /* storage may be off for files */ } }
    v.readColors();
    v.kick();
  };
  v.systemChanged = function () { if (v.followSystem) v.setTheme(null); };
  v.isDark = function () { return v.root.getAttribute("data-theme") === "dark"; };
}
