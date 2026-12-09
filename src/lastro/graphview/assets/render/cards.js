/* What a card says and how it is painted: the title and one supporting line on a small
 * opaque panel, a stem of the note's colour on the edge that faces it, and a fine line
 * back to the note when the card stands off it. The hover card says the whole name:
 * on two lines when one is not enough (up to four on a narrow card), and only past that does the
 * name end in an ellipsis (QA-2026-12-09-105); the panel and the drawer say it whole. */

import { catOf, humanLabel } from "../state.js";

export const HOVER_MAX = 340; // the widest a hover card grows before its name takes a second line
export const CARD_H = 40; // a card with one line of title
export const LINE_H = 16; // each further line of title

// a title on at most two lines no wider than `limit`: the break that leaves the narrowest card; with no
// break that fits, the first line as full as it goes and the second cut with an ellipsis
// (`thin`: two lines even when one would do, for a card that finds no room at its full width)
function twoLines(g, title, limit, thin) {
  var one = g.measureText(title).width;
  if (one <= limit && !thin) return { lines: [title], w: one, cut: false };
  var words = title.split(" "), best = one <= limit ? { lines: [title], w: one, cut: false } : null;
  for (var k = 1; k < words.length; k++) {
    var a = words.slice(0, k).join(" "), b = words.slice(k).join(" ");
    var wa = g.measureText(a).width, wb = g.measureText(b).width;
    if (wa <= limit && wb <= limit && (!best || Math.max(wa, wb) < best.w)) best = { lines: [a, b], w: Math.max(wa, wb), cut: false };
  }
  if (best) return best;
  var first = "", at = 0;
  for (k = 0; k < words.length; k++) {
    var next = first ? first + " " + words[k] : words[k];
    if (g.measureText(next).width > limit) break;
    first = next; at = k + 1;
  }
  var rest = words.slice(at).join(" ");
  if (!first) { // one word longer than the line: cut it by letters
    var n = rest.length;
    while (n > 1 && g.measureText(rest.slice(0, n)).width > limit) n--;
    first = rest.slice(0, n); rest = rest.slice(n);
  }
  var lo = 0, hi = rest.length;
  while (lo < hi) { var mid = (lo + hi + 1) >> 1; if (g.measureText(rest.slice(0, mid).trimEnd() + "…").width <= limit) lo = mid; else hi = mid - 1; }
  var second = rest.slice(0, lo).trimEnd() + "…";
  return { lines: [first, second], w: Math.max(g.measureText(first).width, g.measureText(second).width), cut: true };
}

// a title in lines no wider than `limit`, each as full as it goes, at most `most` lines (the last cut if it must)
function fill(g, title, limit, most) {
  var words = title.split(" "), lines = [], cur = "";
  for (var k = 0; k < words.length; k++) {
    var next = cur ? cur + " " + words[k] : words[k];
    if (!cur || g.measureText(next).width <= limit) { cur = next; continue; }
    lines.push(cur); cur = words[k];
    if (lines.length === most - 1) { cur = words.slice(k).join(" "); break; }
  }
  lines.push(cur);
  var last = lines[lines.length - 1], cut = false;
  if (g.measureText(last).width > limit) {
    var lo = 0, hi = last.length;
    while (lo < hi) { var mid = (lo + hi + 1) >> 1; if (g.measureText(last.slice(0, mid).trimEnd() + "…").width <= limit) lo = mid; else hi = mid - 1; }
    lines[lines.length - 1] = last.slice(0, lo).trimEnd() + "…"; cut = true;
  }
  return { lines: lines, w: Math.max.apply(null, lines.map(function (l) { return g.measureText(l).width; })), cut: cut };
}

// The title and one supporting line (its kind and weight, or what it waits for). `whole`: the hover card,
// with the whole name (up to two lines of HOVER_MAX, or the width of the map) and the whole state; `minW`:
// a card that grows from one already drawn is never narrower than it was; `thin`: the name on two lines as
// short as they go, for a hover card that finds no room right by its note at its full width (a number: and
// no wider than that, on up to four lines).
export function cardText(v, g, n, whole, minW, thin) {
  var side = v.panelOpen() && v.W > 760 ? Math.min(400, v.W - 24) + 24 : 0;
  var most = Math.max(120, Math.min(typeof thin === "number" ? thin : HOVER_MAX, v.W - Math.max(side, v.cover.right) - 8));
  var T = v.T, node = v.nodes[n], NPR = v.NPR, fs = v.fs[0];
  var sub = (T.cat[catOf(node)] || node.type) + (node.weight != null && node.type !== "Group" && node.type !== "Agent" ? " · " + T.weightOf(node.weight) : "");
  if (NPR[n] >= 2) sub = T.prio[NPR[n] === 3 ? "blocking" : "important"] + " · " + sub;
  if (whole && node.type !== "Group") sub = v.statusText(node);
  var title = whole ? humanLabel(node) : v.labelText[n];
  g.font = fs + "px " + v.FONT;
  var sw = g.measureText(sub).width;
  g.font = "600 " + fs + "px " + v.FONT;
  if (!whole) { var tw = g.measureText(title).width; return { title: title, lines: [title], sub: sub, w: Math.max(tw, sw) + 18, h: CARD_H }; }
  var set = typeof thin === "number" ? fill(g, title, most - 18, 4) : twoLines(g, title, most - 18, thin);
  if (set.cut) title = set.lines.join(" ");
  var w = Math.min(most, Math.max(set.w, sw, (minW || 0) - 18) + 18);
  return { title: title, lines: set.lines, sub: sub, w: w, h: CARD_H + LINE_H * (set.lines.length - 1) };
}

// paint a card: `rect` {x, y, w, h, title, lines, sub}; (c, s) the direction from its note; `ring` how far it
// stands off; `tie` true for the hover card, which always draws its line back to the note it names
export function paintCard(v, g, n, rect, c, s, ring, alpha, tie) {
  var NPR = v.NPR, colors = v.colors, SX = v.SX, SY = v.SY, x = rect.x, y = rect.y, w = rect.w, hh = rect.h, fs = v.fs[0];
  var alert = NPR[n] >= 2 ? (NPR[n] === 3 ? colors.conflict : colors.pending) : null;
  var tone = v.styles[v.STY[n]].color;
  if (ring || tie) { // the fine line from the note's edge to the card, so the card says whose it is
    var ex = SX[n] + c * (v.SR[n] + 2), ey = SY[n] + s * (v.SR[n] + 2);
    var tx = Math.min(Math.max(ex, x), x + w), ty = Math.min(Math.max(ey, y), y + hh);
    if (tie) rect.tie = [ex, ey, tx, ty];
    g.globalAlpha = alpha * (tie ? 0.9 : 0.7); g.strokeStyle = tone; g.lineWidth = tie ? 1.4 : 1;
    g.beginPath(); g.moveTo(ex, ey); g.lineTo(tx, ty); g.stroke();
  }
  g.globalAlpha = alpha;
  g.fillStyle = colors.card;
  g.beginPath();
  if (g.roundRect) g.roundRect(x, y, w, hh, 7); else g.rect(x, y, w, hh);
  g.fill();
  g.strokeStyle = alert || colors.cardLine;
  g.lineWidth = 1; g.stroke();
  // a fine stem of the note's colour on the card's near edge ties it to its note
  g.fillStyle = tone;
  if (c > 0.35 || c < -0.35) g.fillRect(c < 0 ? x + w - 2.5 : x, y + 7, 2.5, hh - 14);
  else g.fillRect(x + 9, s < 0 ? y + hh - 2.5 : y, w - 18, 2.5);
  g.textAlign = "left";
  var lines = rect.lines || [rect.title];
  g.font = "600 " + fs + "px " + v.FONT; g.fillStyle = v.FADED[n] ? colors.ink2 : colors.ink;
  for (var l = 0; l < lines.length; l++) g.fillText(lines[l], x + 10, y + 13.5 + l * LINE_H);
  g.font = fs + "px " + v.FONT; g.fillStyle = alert || colors.ink2;
  g.fillText(rect.sub, x + 10, y + 28 + (lines.length - 1) * LINE_H);
}
