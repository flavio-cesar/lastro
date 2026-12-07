// Decisions: what your agents left for you, most urgent first. One card per item:
// a sentence that sums it up, the two sentences (A, B) with a way into each file, then the answers.
// An answer is sent after a few seconds, so it can be undone; leaving the page sends it at once.

import { api, ApiFail } from "../api.js";
import { CATEGORY_ICON, KIND_ICON, clear, h, icon, mapHref, readerHref, setCount } from "../dom.js";
import { t } from "../i18n.js";
import { inline, render } from "../markdown.js";

const UNDO_MS = 6000;
const FILTERS = [
  ["blocking", "alert", (c) => c.priority === "blocking"],
  ["conflict", "swap", (c) => c.kind === "conflict" || c.kind === "undated"],
  ["replaced", "history", (c) => c.kind === "superseded_cited" || c.kind === "stale_copy"],
  ["duplicate", "copy", (c) => c.kind === "duplicate"],
  ["memory", "brain", (c) => c.kind === "newer_memory"],
];
const GROUPS = ["blocking", "important", "can_wait"];
const EFFECT_ICON = { refuse: "x", edit: "pencil", defer: "clock" };

export function mount(el, params, ctx) {
  const state = { items: [], filter: "all", pending: null, open: { can_wait: false }, target: params.i || null };
  const head = h("header", { class: "dec-head" });
  const list = h("div", { class: "dec-list scroll", tabindex: "-1" });
  el.append(h("section", { class: "dec" }, [head, list]));
  ctx.trail([{ label: t("decisions"), icon: "inbox" }]);
  const readOnly = ctx.state.read_only;

  async function load() {
    list.replaceChildren(skeleton());
    try {
      const data = await api.queue();
      state.items = data.items;
      ctx.counts(data.counts);
      draw(true);
    } catch (err) {
      list.replaceChildren(problem(err, load));
    }
  }

  function visible() {
    const f = FILTERS.find((x) => x[0] === state.filter);
    return state.items.filter((c) => !f || f[2](c));
  }

  function drawHead() {
    clear(head);
    const waiting = state.items.length;
    const blocking = state.items.filter((c) => c.priority === "blocking").length;
    const num = h("span", { class: "num" });
    setCount(num, waiting);
    const line = h("h1", { class: "dec-sum" }, waiting
      ? [num, h("span", { text: " " + t("waiting", waiting).replace(/^\d+\s*/, "") }),
        blocking ? h("span", { class: "dot-sep", "aria-hidden": "true", text: "·" }) : null,
        blocking ? h("span", { class: "blk" }, [icon("alert"), t("blocking", blocking)]) : null]
      : [icon("check"), t("nothing")]);
    head.appendChild(line);
    if (!waiting) return;
    const bar = h("div", { class: "dec-chips", role: "toolbar", "aria-label": "filter" });
    // the kinds are icons (their names in the tooltip); only "all" is a word
    const chip = (key, iconName, label, count) => h("button", {
      type: "button", class: "dec-chip chip-" + key, "aria-pressed": state.filter === key ? "true" : "false", title: label, "aria-label": `${label} ${count}`,
      on: { click: () => { state.filter = key; draw(true); } },
    }, [iconName ? icon(iconName) : h("span", { class: "lbl", text: label }), h("span", { class: "n", text: String(count) })]);
    bar.appendChild(chip("all", null, t("all"), waiting));
    for (const [key, iconName, test] of FILTERS) {
      const n = state.items.filter(test).length;
      if (n) bar.appendChild(chip(key, iconName, t("filters." + key), n));
    }
    head.appendChild(bar);
  }

  // Cards arrive with a short stagger only when the list is new (first load, a filter); after a
  // decision the others stay where they are and close the gap.
  function draw(animate) {
    drawHead();
    clear(list);
    list.classList.toggle("enter", !!animate);
    const shown = visible();
    if (!state.items.length) { list.appendChild(empty()); return; }
    const urgent = shown.some((c) => c.priority !== "can_wait");
    for (const group of GROUPS) {
      const cards = shown.filter((c) => c.priority === group);
      if (!cards.length) continue;
      const folded = group === "can_wait" && urgent && !state.open.can_wait && state.filter === "all" && !cards.some((c) => c.id === state.target);
      const title = h("h2", { class: "grp-title grp-" + group }, [icon(group === "blocking" ? "alert" : group === "important" ? "diamond" : "clock"),
        h("span", { text: t("groups." + group) }), h("span", { class: "n", text: String(cards.length) })]);
      const section = h("section", { class: "grp", "data-group": group }, [title]);
      if (folded) {
        section.appendChild(h("button", { type: "button", class: "fold", on: { click: () => { state.open.can_wait = true; draw(); } } },
          [icon("chevron-down"), h("span", { text: t("showGroup", cards.length) })]));
      } else {
        cards.forEach((c, k) => section.appendChild(card(c, k)));
      }
      list.appendChild(section);
    }
    if (state.target) focusTarget();
  }

  function focusTarget() {
    const node = list.querySelector(`[data-item="${CSS.escape(state.target)}"]`);
    state.target = null;
    if (!node) return;
    node.scrollIntoView({ block: "center" });
    node.classList.add("flash");
  }

  // The card of docs/brand.md: icons for how urgent and what is wrong, a title of a few words and one
  // line of why, the two notes (A, B) each with its file, then the answers and a field for your view.
  function card(c, k) {
    const art = h("article", { class: `card prio-${c.priority}`, "data-item": c.id, style: { "--i": String(Math.min(k, 8)) } });
    const flags = h("span", { class: "card-flags" }, [
      c.priority !== "can_wait" ? h("span", { class: "flag-prio", title: t("prio." + c.priority), role: "img", "aria-label": t("prio." + c.priority) },
        [icon(c.priority === "blocking" ? "alert" : "diamond")]) : null,
      h("span", { class: "flag-kind", title: t("kinds." + c.kind), role: "img", "aria-label": t("kinds." + c.kind) }, [icon(KIND_ICON[c.kind] || "swap")]),
    ]);
    const first = c.sides.find((s) => s.path) || {};
    const tools = h("span", { class: "card-tools" }, [
      first.path ? h("a", { class: "ib", href: readerHref(first.path, first.line), title: t("openFile"), "aria-label": t("openFile") }, [icon("open")]) : null,
      first.claim ? h("a", { class: "ib", href: mapHref(first.claim, c.notebook), title: t("seeOnMap"), "aria-label": t("seeOnMap") }, [icon("target")]) : null,
      h("button", { type: "button", class: "ib", title: t("later"), "aria-label": t("later"), disabled: readOnly,
        on: { click: () => decide(c, { id: "later", label: t("later"), effect: "defer" }, opinion.value) } }, [icon("clock")]),
    ]);
    const head = h("header", { class: "card-head" }, [flags, h("div", { class: "card-titles" }, [
      h("h3", { class: "card-title", text: c.title || c.summary, title: c.proposal || null }),
      c.why ? h("p", { class: "card-why" }, [c.why, c.status === "deferred" ? h("span", { class: "card-later" }, [icon("clock"), t("later")]) : null]) : null,
    ]), tools]);
    const sides = h("ol", { class: "dec-sides" }, c.sides.map((s, i) => side(s, i, c.sides.length)));
    const opinion = h("textarea", { class: "opinion", rows: "1", placeholder: t("opinion"), "aria-label": t("opinion"), maxlength: "300", disabled: readOnly });
    opinion.addEventListener("input", () => { opinion.style.setProperty("height", "auto"); opinion.style.setProperty("height", opinion.scrollHeight + "px"); });
    const opts = h("div", { class: "opts", role: "group" });
    c.options.forEach((o, i) => {
      const onlyIcon = o.effect === "edit"; // "write the right text" is the pencil, with its words in the tooltip
      opts.appendChild(h("button", {
        type: "button", class: "opt" + (i === 0 ? " primary" : "") + (onlyIcon ? " icon-only" : ""), disabled: readOnly,
        title: onlyIcon ? o.label : null, "aria-label": onlyIcon ? o.label : null,
        on: { click: () => (o.effect === "edit" ? editMode(art, c, o, opinion) : decide(c, o, opinion.value)) },
      }, [optionIcon(c, o) ? icon(optionIcon(c, o)) : null, onlyIcon ? null : h("span", { text: o.label })]));
    });
    art.append(head, sides, opts, opinion);
    return art;
  }

  function optionIcon(c, o) {
    const sided = c.sides.length > 1 && c.shape !== "duplicate" && c.shape !== "settled";
    if (o.effect === "approve") return sided ? "option-a" : "check";
    if (o.effect === "invert") return sided ? "option-b" : null;
    return EFFECT_ICON[o.effect] || null;
  }

  function side(s, i, total) {
    const where = s.path ? h("a", { class: "loc", href: readerHref(s.path, s.line), title: t("openFile") }, [
      icon(CATEGORY_ICON[s.category] || "note", "cat"), h("span", { class: "loc-path", text: s.path + (s.line ? ":" + s.line : "") }), icon("open", "go"),
    ]) : null;
    return h("li", { class: "dec-side" + (s.role === "kept" ? " kept" : "") }, [
      total > 1 ? icon(i === 0 ? "option-a" : "option-b", "side-tag") : icon(CATEGORY_ICON[s.category] || "note", "side-tag"),
      h("div", { class: "side-body" }, [quote(s.quote || s.text), where]),
    ]);
  }

  function editMode(art, c, option, opinion) {
    if (art.querySelector(".edit-box")) return;
    const field = h("textarea", { class: "edit-text", rows: "3", placeholder: t("editText"), "aria-label": t("editText"), maxlength: "400" });
    const box = h("div", { class: "edit-box" }, [field, h("div", { class: "edit-acts" }, [
      h("button", { type: "button", class: "opt", on: { click: () => box.remove() } }, [icon("x"), h("span", { text: t("cancel") })]),
      h("button", { type: "button", class: "opt primary", on: { click: () => { if (field.value.trim()) decide(c, option, opinion.value, field.value.trim()); else field.focus(); } } },
        [icon("check"), h("span", { text: t("confirmEdit") })]),
    ])]);
    art.querySelector(".opts").after(box);
    field.focus();
  }

  // --- deciding, with a few seconds to undo ----------------------------------------------
  function decide(c, option, reason, text) {
    flush();
    const at = state.items.indexOf(c);
    const node = list.querySelector(`[data-item="${CSS.escape(c.id)}"]`);
    state.items.splice(at, 1);
    state.pending = { c, at, body: { item: c.id, effect: option.effect, reason: (reason || "").trim() || null, text: text || null },
      timer: setTimeout(() => send(), UNDO_MS) };
    const counts = { ...ctx.state.counts, waiting: ctx.state.counts.waiting - 1,
      blocking: ctx.state.counts.blocking - (c.priority === "blocking" ? 1 : 0) };
    ctx.counts(counts);
    const finish = () => {
      const section = node && node.closest(".grp");
      if (node) node.remove();
      if (!state.items.length) { draw(); return; }
      if (section) {
        const left = section.querySelectorAll(".card").length;
        const n = section.querySelector(".grp-title .n");
        if (n) setCount(n, left);
        if (!left && !section.querySelector(".fold")) section.remove();
      }
    };
    if (node) {
      node.style.setProperty("height", node.offsetHeight + "px");
      void node.offsetHeight;
      node.classList.add("leaving");
      setTimeout(finish, 460);
    } else finish();
    drawHead();
    ctx.toast(option.effect === "defer" ? t("deferred") : t("decided", option.label),
      { ms: UNDO_MS, icon: option.effect === "defer" ? "clock" : "check", action: { label: t("undo"), icon: "undo", run: undo } });
  }

  function undo() {
    const p = state.pending;
    if (!p) return;
    clearTimeout(p.timer);
    state.pending = null;
    state.items.splice(Math.min(p.at, state.items.length), 0, p.c);
    state.target = p.c.id;
    ctx.refreshCounts();
    draw();
  }

  async function send(keepalive) {
    const p = state.pending;
    if (!p) return;
    clearTimeout(p.timer);
    state.pending = null;
    try {
      const done = await api.decide(p.body, { keepalive });
      ctx.counts(done.counts);
    } catch (err) {
      state.items.splice(Math.min(p.at, state.items.length), 0, p.c);
      state.target = p.c.id;
      draw();
      ctx.toast(t("failed") + ": " + (err.message || err.title), { tone: "bad", icon: "alert", ms: 8000 });
    }
  }

  function flush(keepalive) { if (state.pending) send(keepalive); }
  const onHide = () => flush(true);
  window.addEventListener("pagehide", onHide);

  load();
  return {
    update(p) { if (p.i) { state.target = p.i; state.filter = "all"; draw(); } },
    leave() { flush(); return true; },
    unmount() { flush(); window.removeEventListener("pagehide", onHide); },
  };
}

// The line as it reads, not as it is typed: no list or heading mark in front, bold and code rendered.
function quote(text) {
  const clean = String(text || "").replace(/^\s*(#{1,6}\s+|[-*+]\s+(\[[ xX]\]\s+)?|\d+[.)]\s+|>\s*)/, "");
  const box = h("blockquote", { class: "side-quote" });
  box.appendChild(render([{ type: "paragraph", inline: inline(clean) }], document));
  return box;
}

function skeleton() {
  return h("div", { class: "skeleton" }, [1, 2, 3].map(() => h("div", { class: "sk-card" }, [h("i"), h("i"), h("i")])));
}

function empty() {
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
