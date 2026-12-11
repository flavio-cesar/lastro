// One decision card, with clear levels (docs/brand.md):
//   label     what kind of case and how urgent, small, with icons
//   title     the case, in a few words, the strongest line of the card; one line of why below it
//   sides     the sentences in dispute, A and B, in the reading face and smaller than the title; the
//             file and line under each opens the note in a drawer beside the card
//   answers   real choices with an emblem each (A, B, both...), the suggested one marked, and last
//             "Other: write it", which opens a text field whose words become the decision (--edit)
// Also here: the small shared pieces of the screen (quote, skeleton, empty and failure boxes).

import { ApiFail } from "../api.js";
import { CATEGORY_ICON, KIND_ICON, baseName, h, icon, mapHref, readerHref } from "../dom.js";
import { t } from "../i18n.js";
import { inline, render } from "../markdown.js";

const PRIO_ICON = { blocking: "alert", important: "diamond", can_wait: "clock" };

// the emblem of an answer: the side it keeps (A or B), or what it does
function emblem(c, o) {
  const sided = c.sides.length > 1 && c.shape !== "duplicate" && c.shape !== "settled";
  if (o.effect === "approve" && sided) return { letter: "A", cls: "emb-a" };
  if (o.effect === "invert" && sided) return { letter: "B", cls: "emb-b" };
  const map = { approve: "check", invert: "swap", keep_both: "copy", refuse: "x", edit: "pencil" };
  return { icon: map[o.effect] || "check", cls: "emb-" + o.effect };
}

// The keys of a card in focus (QA-2026-12-09-030): A and B pick the sides (or the first two answers when
// the card has no sides), E opens "Other: write it", D leaves it for later. Shown in each button's tooltip.
function keyOf(c, o) {
  if (o.effect === "edit") return "E";
  const letter = emblem(c, o).letter;
  if (letter) return letter;
  const plain = c.options.filter((x) => x.effect !== "edit");
  const sided = plain.some((x) => emblem(c, x).letter);
  const at = plain.indexOf(o);
  return !sided && at >= 0 && at < 2 ? "AB"[at] : null;
}

// The letter of a key on a button with no letter of its own (D on "Later", E on "Other: write it"), small and
// quiet like the A and B of the answers, so the keys are seen by someone who never read a tooltip (QA-2026-12-09-030)
function keyHint(key) {
  return h("span", { class: "key-hint", "aria-hidden": "true", text: key });
}

// grouped: the card sits under a group title that already names its urgency, so the label leaves it out
export function buildCard(c, k, on) {
  const titleId = "card-title-" + c.id;
  const art = h("article", { class: `card prio-${c.priority}`, "data-item": c.id, tabindex: "-1", "aria-labelledby": titleId,
    style: { "--i": String(Math.min(k, 8)) } });
  const label = h("p", { class: "card-label" }, [
    on.grouped ? null : h("span", { class: "lb-prio" }, [icon(PRIO_ICON[c.priority] || "clock"), t("prio." + c.priority)]),
    h("span", { class: "lb-kind" }, [icon(KIND_ICON[c.kind] || "swap"), t("kinds." + c.kind)]),
    c.status === "deferred" ? h("span", { class: "lb-later" }, [icon("clock"), t("later")]) : null,
  ]);
  const first = c.sides.find((s) => s.claim) || {};
  const tools = h("span", { class: "card-tools" }, [
    first.claim ? h("a", { class: "ib", href: mapHref(first.claim, c.notebook), "data-tip": t("seeOnMap"), "aria-label": t("seeOnMap") }, [icon("target")]) : null,
    h("button", { type: "button", class: "ib later", "data-tip": `${t("decideLater")} · ${t("key", "D")}`, "aria-label": t("decideLater"),
      "aria-keyshortcuts": "D", disabled: on.readOnly, on: { click: () => on.later(c) } }, [icon("clock"), keyHint("D")]),
  ]);
  const head = h("header", { class: "card-head" }, [label, tools,
    h("h3", { class: "card-title", id: titleId, text: c.title || c.summary }),
    c.why ? h("p", { class: "card-why", text: c.why }) : null]);
  const sides = h("ol", { class: "dec-sides" }, c.sides.map((s, i) => side(c, s, i, on)));
  const opts = h("div", { class: "dec-opts", role: "group", "aria-label": t("answers") });
  const other = h("div", { class: "other-box", hidden: true });
  for (const o of c.options) {
    const e = emblem(c, o);
    const isOther = o.effect === "edit";
    const key = keyOf(c, o);
    // with no proposal, "A holds" and "B holds" also name the file of their side (QA-2026-12-09-004)
    const picked = c.shape === "no_winner" && (o.effect === "approve" || o.effect === "invert") ? c.sides[o.effect === "approve" ? 0 : 1] : null;
    const btn = h("button", {
      type: "button", class: "dec-opt" + (o.suggested ? " suggested" : "") + (isOther ? " other" : ""), "data-effect": o.effect,
      "aria-expanded": isOther ? "false" : null, disabled: on.readOnly,
      // "Other: write it" is its pencil, named by its tooltip: it never wraps alone under the choices (QA-2026-12-09-019)
      "data-key": key, "aria-keyshortcuts": key, "aria-label": isOther ? o.label : null,
      "data-tip": isOther ? `${o.label} · ${t("key", key)}` : key ? t("key", key) : null,
      on: { click: () => (isOther ? toggleOther(art, other, c, o, btn, on) : on.decide(c, o, btn)) },
    }, [
      h("span", { class: "emb " + e.cls, "aria-hidden": "true" }, [e.letter ? e.letter : icon(e.icon)]),
      isOther ? null : h("span", { class: "opt-label", text: o.label }),
      picked && picked.path ? h("span", { class: "opt-file", text: picked.path.split("/").pop().replace(/\.md$/i, "") }) : null,
      o.suggested ? h("span", { class: "opt-sug" }, [icon("check"), t("suggested")]) : null,
      isOther && key ? keyHint(key) : null,
    ]);
    opts.appendChild(btn);
  }
  art.append(head, sides, opts, other);
  return art;
}

function side(c, s, i, on) {
  const total = c.sides.length;
  const where = s.path ? h("a", { class: "loc", href: readerHref(s.path, s.line), "data-open-note": "",
    on: { click: (ev) => { if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.button === 1) return; ev.preventDefault(); on.openNote(c, s, ev.currentTarget); } } }, [
    icon(CATEGORY_ICON[s.category] || "note", "cat"), locPath(s, c.sides),
  ]) : null;
  const letter = total > 1 ? String.fromCharCode(65 + i) : null;
  return h("li", { class: "dec-side" + (s.role === "kept" ? " kept" : "") + (letter ? " side-" + letter.toLowerCase() : "") }, [
    letter ? h("span", { class: "emb side-emb emb-" + letter.toLowerCase(), "aria-label": t("option") + " " + letter, role: "img" }, [letter])
      : h("span", { class: "side-emb plain", "aria-hidden": "true" }, [icon(CATEGORY_ICON[s.category] || "note")]),
    h("div", { class: "side-body" }, [quote(s.quote || s.text), where]),
  ]);
}

// The real place of the file, whole (QA-2026-12-10 F-17): "notebook/@extra/.agents/…" and
// "notebook/@extra/.claude/…" read the same at a glance. The folders where this side's path parts
// from the other sides' are marked; what they share stays quiet.
function locPath(s, sides) {
  const whole = s.origin || s.path;
  const tail = s.line ? ":" + s.line : "";
  const parts = (p) => p.split(/[\\/]/);
  const mine = parts(whole);
  const others = sides.filter((o) => o !== s && (o.origin || o.path)).map((o) => parts(o.origin || o.path));
  const differs = (i) => others.some((o) => o[i] !== mine[i]);
  const sep = whole.includes("\\") && !whole.includes("/") ? "\\" : "/";
  const out = [];
  mine.forEach((part, i) => {
    if (i) out.push(sep);
    out.push(differs(i) ? h("mark", { class: "loc-diff", text: part }) : part);
  });
  if (tail) out.push(tail);
  return h("span", { class: "loc-path", title: whole + tail, "data-path": s.path + tail }, out);
}

function toggleOther(art, box, c, option, btn, on) {
  const open = box.hidden;
  box.hidden = !open;
  btn.setAttribute("aria-expanded", String(open));
  btn.classList.toggle("open", open);
  if (!open) return;
  box.replaceChildren();
  const id = "other-" + c.id;
  const field = h("textarea", { class: "other-text", id, rows: "3", maxlength: "400", placeholder: t("otherPlaceholder") });
  const send = h("button", { type: "button", class: "opt primary", disabled: true,
    on: { click: () => { const text = field.value.trim(); if (text) on.decide(c, option, btn, text); } } }, [icon("check"), h("span", { text: t("recordThis") })]);
  field.addEventListener("input", () => { send.disabled = !field.value.trim(); });
  field.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey) && field.value.trim()) send.click(); });
  box.append(h("label", { class: "other-label", for: id, text: t("ruleText") }), field,
    h("div", { class: "other-acts" }, [h("button", { type: "button", class: "opt", on: { click: () => toggleOther(art, box, c, option, btn, on) } },
      [h("span", { text: t("cancel") })]), send]));
  // the whole composer comes into view, down to its button (QA-2026-12-09-019)
  requestAnimationFrame(() => { field.focus({ preventScroll: true }); box.scrollIntoView({ block: "nearest", behavior: "smooth" }); });
}

// The line as it reads, not as it is typed: no list or heading mark in front, bold and code rendered.
export function quote(text) {
  const clean = String(text || "").replace(/^\s*(#{1,6}\s+|[-*+]\s+(\[[ xX]\]\s+)?|\d+[.)]\s+|>\s*)/, "");
  const box = h("blockquote", { class: "side-quote" });
  box.appendChild(render([{ type: "paragraph", inline: inline(clean) }], document));
  return box;
}

export function skeleton() {
  return h("div", { class: "skeleton" }, [1, 2, 3].map(() => h("div", { class: "sk-card" }, [h("i"), h("i"), h("i")])));
}

export function empty() {
  return h("div", { class: "state-box" }, [icon("check", "big"), h("h2", { text: t("nothing") }), h("p", { text: t("nothingHint") }),
    h("div", { class: "state-links" }, [
      h("a", { class: "opt", href: "#/leitor" }, [icon("book"), h("span", { text: t("reader") })]),
      h("a", { class: "opt", href: "#/mapa" }, [icon("map"), h("span", { text: t("map") })]),
    ])]);
}

export function problem(err, retry) {
  return h("div", { class: "state-box bad" }, [icon("alert", "big"), h("h2", { text: t("errorTitle") }),
    h("p", { text: err instanceof ApiFail && err.status === 0 ? t("offline") : String(err.message || err) }),
    retry ? h("button", { type: "button", class: "opt", on: { click: retry } }, [icon("undo"), h("span", { text: t("retry") })]) : null]);
}

// `lastro scan --app`: the scan reads with no model and judges nothing, so an empty list says that, not "all decided".
export const SCAN_EMPTY = ["lastro scan does not judge: no decisions here.",
  "The full flow (readers, pairs and a judge) builds this queue. The Map and the Reader show what the scan found."];

export function scanEmpty() {
  return h("div", { class: "state-box" }, [icon("map", "big"), h("h2", { text: SCAN_EMPTY[0] }), h("p", { text: SCAN_EMPTY[1] }),
    h("div", { class: "state-links" }, [
      h("a", { class: "opt", href: "#/mapa" }, [icon("map"), h("span", { text: t("map") })]),
      h("a", { class: "opt", href: "#/leitor" }, [icon("book"), h("span", { text: t("reader") })]),
    ])]);
}

// where `lastro apply` puts a written answer: the file and line the server read from apply's rules
// (cards.edit_place); both sides when the card cannot tell which one changes. Each place is its own
// element, kept whole by the toast (QA-2026-12-09-201)
export function keptWhere(c) {
  const at = (p) => h("span", { class: "toast-place", text: `${baseName(p.path)}${p.line ? ":" + p.line : ""}` });
  const places = (c.edit_at || []).filter((p) => p.path);
  if (places.length === 1) return words(places[0].below ? "textKeptBelow" : "textKeptAt", at(places[0]));
  if (places.length > 1) return words("textKeptEither", at(places[0]), at(places[1]));
  return t("textKept");
}

// a sentence of i18n.js with elements where its arguments go
function words(key, ...parts) {
  return t(key, ...parts.map((_, k) => `\u0000${k}\u0000`)).split(/\u0000(\d+)\u0000/).map((bit, k) => (k % 2 ? parts[+bit] : bit)).filter((bit) => bit !== "");
}
