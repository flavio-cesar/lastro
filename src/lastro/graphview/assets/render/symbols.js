/* Files and agents on the map, and every symbol of the key and the legend.
 * A file is a small sheet, hollow, with a folded corner; an agent is a round seal with
 * its logo (logos.js) or, without one, its initial. Both sit UNDER the links (frame.js),
 * and the links that end at them stop at their edge (edges.js): no line is lost under
 * them (QA-2026-12-10 F-09). The legend draws each symbol with these same functions and
 * the same marks as nodes.js, one fixed box per row, so the key says what the map shows
 * (F-08). The boxes are redrawn when the theme changes or a logo arrives. */

import { h } from "../dom.js";
import { shapePath, MARKS } from "./nodes.js";
import { installLogos } from "./logos.js";

export const SHEET = 0.86; // a file's half side, in radii; an agent is drawn whole (its radius)

export function installSymbols(v) {
  installLogos(v);
  var boxes = [];

  v.drawFile = function (ctx, x, y, r, alpha, tone) {
    var q = r * SHEET, f = q * 0.7;
    ctx.globalAlpha = alpha;
    if (q < 2.4) { ctx.fillStyle = tone; ctx.fillRect(x - q, y - q, q * 2, q * 2); return; }
    ctx.beginPath();
    ctx.moveTo(x - q, y - q); ctx.lineTo(x + q - f, y - q); ctx.lineTo(x + q, y - q + f); ctx.lineTo(x + q, y + q); ctx.lineTo(x - q, y + q); ctx.closePath();
    ctx.fillStyle = v.colors.surface; ctx.fill();
    ctx.strokeStyle = tone; ctx.lineWidth = Math.max(1, Math.min(2, q * 0.22)); ctx.lineJoin = "round";
    ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x + q - f, y - q); ctx.lineTo(x + q - f, y - q + f); ctx.lineTo(x + q, y - q + f); ctx.stroke();
  };

  v.drawAgent = function (ctx, name, x, y, r, alpha, tone) {
    ctx.globalAlpha = alpha;
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fillStyle = v.colors.card; ctx.fill();
    ctx.strokeStyle = tone; ctx.lineWidth = Math.max(1, Math.min(2.2, r * 0.1)); ctx.stroke();
    var logo = v.agentLogo(name);
    if (logo && logo.own) { // the person's own picture, as it is, in the round
      ctx.save(); ctx.beginPath(); ctx.arc(x, y, r * 0.86, 0, Math.PI * 2); ctx.clip();
      ctx.drawImage(logo.img, x - r * 0.86, y - r * 0.86, r * 1.72, r * 1.72); ctx.restore();
    } else if (logo) ctx.drawImage(logo.img, x - r * 0.6, y - r * 0.6, r * 1.2, r * 1.2);
    else if (r >= 3) {
      ctx.fillStyle = tone; ctx.font = "700 " + Math.round(r * 1.05) + "px " + v.FONT;
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText((String(name || "?").trim()[0] || "?").toUpperCase(), x, y + r * 0.05);
    }
  };

  // one note as the map draws it: its shape, a rule's ring, the volume, then the marks on top
  function drawNote(ctx, s, x, y, r) {
    var alpha = s.alpha == null ? 1 : s.alpha, colors = v.colors;
    if (s.shape === 1) { v.drawFile(ctx, x, y, r, alpha, s.color); return; }
    if (s.shape === 3) { v.drawAgent(ctx, s.agent, x, y, r, alpha, s.color); return; }
    ctx.globalAlpha = alpha; ctx.fillStyle = s.color;
    ctx.beginPath(); shapePath(ctx, s.shape, x, y, r); ctx.fill();
    if (s.shape === 5) { ctx.strokeStyle = s.color; ctx.lineWidth = 1.1; ctx.beginPath(); ctx.arc(x, y, r * MARKS.ring, 0, Math.PI * 2); ctx.stroke(); }
    var br = s.shape === 5 ? r * MARKS.core : r;
    if (v.rich && r >= 3.2) ctx.drawImage(v.sprites.ball, x - br, y - br, br * 2, br * 2);
    if (s.always) {
      ctx.strokeStyle = colors.ink2; ctx.lineWidth = 1; ctx.globalAlpha = 0.75;
      ctx.beginPath(); ctx.arc(x, y, r + MARKS.always, 0, Math.PI * 2); ctx.stroke();
    }
    if (s.alert) {
      ctx.globalAlpha = 1; ctx.strokeStyle = s.alert === 3 ? colors.conflict : colors.pending; ctx.lineWidth = s.alert === 3 ? 2.4 : 2;
      ctx.beginPath(); ctx.arc(x, y, r + MARKS.alert, 0, Math.PI * 2); ctx.stroke();
    }
  }

  function token(name) { return getComputedStyle(v.root).getPropertyValue(name).trim() || "#888"; }
  // drawn on a canvas off the page and shown as a picture: the map's stage holds only its own three canvases
  var scratch = document.createElement("canvas");
  function paint(box) {
    var dpr = Math.max(2, window.devicePixelRatio || 1), w = box.w, hh = box.h, ctx = scratch.getContext("2d");
    scratch.width = Math.round(w * dpr); scratch.height = Math.round(hh * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, hh);
    box.specs.forEach(function (s) {
      drawNote(ctx, Object.assign({}, s, { color: token(s.token) }), s.x != null ? s.x : w / 2, hh / 2, s.r || box.r);
    });
    ctx.globalAlpha = 1;
    try { box.el.src = scratch.toDataURL("image/png"); } catch (e) { /* a picture of another origin: the box stays as it was */ }
  }
  // a symbol in a box of its own: `specs` are one or two notes ({shape, token, alpha, always, alert, agent, x, r})
  v.symbolBox = function (specs, w, hh, r) {
    var el = h("img", { class: "sym", alt: "", "aria-hidden": "true", draggable: "false", width: String(w), height: String(hh),
      style: "width:" + w + "px;height:" + hh + "px" });
    var box = { el: el, specs: specs, w: w, h: hh, r: r };
    boxes.push(box);
    paint(box);
    return el;
  };
  v.paintGlyphs = function () {
    boxes = boxes.filter(function (b) { return b.el.isConnected || !v.root.isConnected; });
    boxes.forEach(paint);
  };
}
