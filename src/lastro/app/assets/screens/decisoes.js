// Decisions: what your agents left for you, most urgent first. One card per item:
// a sentence that sums it up, the two sentences (A, B) with a way into each file, then the answers.
// An answer is sent after a few seconds, so it can be undone; leaving the page sends it at once.

import { api, ApiFail } from "../api.js";
import { CATEGORY_ICON, KIND_ICON, baseName, clear, h, icon, readerHref, setCount } from "../dom.js";
import { t } from "../i18n.js";

const UNDO_MS = 6000;
const FILTERS = [
  ["blocking", "alert", (c) => c.priority === "blocking"],
  ["conflict", "swap", (c) => c.kind === "conflict" || c.kind === "undated"],
  ["replaced", "history", (c) => c.kind === "superseded_cited" || c.kind === "stale_copy"],
  ["duplicate", "copy", (c) => c.kind === "duplicate"],
  ["memory", "brain", (c) => c.kind === "newer_memory"],
];
const GROUPS = ["blocking", "important", "can_wait"];
const EFFECT_ICON = { approve: "check", invert: "swap", keep_both: "copy", refuse: "x", edit: "pencil", defer: "clock" };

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
    const bar = h("div", { class: "chips", role: "toolbar", "aria-label": "filter" });
    const chip = (key, iconName, label, count) => h("button", {
      type: "button", class: "chip", "aria-pressed": state.filter === key ? "true" : "false",
      on: { click: () => { state.filter = key; draw(true); } },
    }, [iconName ? icon(iconName) : null, h("span", { class: "lbl", text: label }), h("span", { class: "n", text: String(count) })]);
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

  function card(c, k) {
    const art = h("article", { class: `card prio-${c.priority}`, "data-item": c.id, style: { "--i": String(Math.min(k, 8)) } });
    const meta = h("p", { class: "card-meta" }, [
      h("span", { class: "meta-prio" }, [icon(c.priority === "blocking" ? "alert" : c.priority === "important" ? "diamond" : "clock"), t("prio." + c.priority)]),
      h("span", { class: "meta-kind" }, [icon(KIND_ICON[c.kind] || "swap"), t("kinds." + c.kind)]),
      c.notebook ? h("span", { class: "meta-nb" }, [icon(c.notebook === "global" ? "globe" : "book"), c.notebook]) : null,
      c.status === "deferred" ? h("span", { class: "meta-later" }, [icon("clock"), t("later")]) : null,
    ]);
    const later = h("button", { type: "button", class: "opt later", title: t("later"), disabled: readOnly,
      on: { click: () => decide(c, { id: "later", label: t("later"), effect: "defer" }, opinion.value) } },
    [icon("clock"), h("span", { text: t("later") })]);
    const sides = h("div", { class: "sides" + (c.sides.length < 2 ? " one" : "") }, c.sides.map((s, i) => side(s, i)));
    const opinion = h("textarea", { class: "opinion", rows: "1", placeholder: t("opinion"), "aria-label": t("opinion"), maxlength: "300", disabled: readOnly });
    opinion.addEventListener("input", () => { opinion.style.setProperty("height", "auto"); opinion.style.setProperty("height", opinion.scrollHeight + "px"); });
    const opts = h("div", { class: "opts", role: "group" });
    c.options.forEach((o, i) => opts.appendChild(h("button", {
      type: "button", class: "opt" + (i === 0 ? " primary" : ""), disabled: readOnly,
      on: { click: () => (o.effect === "edit" ? editMode(art, c, o, opinion) : decide(c, o, opinion.value)) },
    }, [icon(EFFECT_ICON[o.effect] || "check"), h("span", { text: o.label })])));
    const why = c.proposal ? h("details", { class: "why" }, [h("summary", null, [icon("info"), h("span", { text: t("proposal") })]),
      h("p", { text: c.proposal })]) : null;
    art.append(h("div", { class: "card-top" }, [meta, later]), h("h3", { class: "card-sum", text: c.summary }), sides, opts,
      h("div", { class: "card-foot" }, [opinion, why]));
    return art;
  }

  function side(s, i) {
    const letter = String.fromCharCode(65 + i);
    const where = s.path ? h("a", { class: "loc", href: readerHref(s.path, s.line), title: t("openFile") }, [
      icon("file"), h("span", { class: "loc-file", text: baseName(s.path) }), s.line ? h("span", { class: "loc-line", text: String(s.line) }) : null,
      icon("open", "go"),
    ]) : null;
    const facts = h("p", { class: "side-facts" }, [
      h("span", null, [icon(CATEGORY_ICON[s.category] || "note"), t("cat." + s.category)]),
      s.read_mode ? h("span", { text: t("side." + s.read_mode) }) : null,
      s.date ? h("span", { text: s.date }) : null,
    ]);
    return h("div", { class: "side" + (s.role === "kept" ? " kept" : s.role === "changed" ? " changed" : "") }, [
      h("span", { class: "side-tag", "aria-hidden": "true", text: letter }),
      h("blockquote", { class: "side-quote", text: s.quote || s.text }),
      h("div", { class: "side-foot" }, [where, facts, s.role === "kept" ? h("span", { class: "keep" }, [icon("check"), t("keeps")]) : null]),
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

function skeleton() {
  return h("div", { class: "skeleton" }, [1, 2, 3].map(() => h("div", { class: "sk-card" }, [h("i"), h("i"), h("i")])));
}

function empty() {
  return h("div", { class: "empty" }, [icon("check", "big"), h("h2", { text: t("nothing") }), h("p", { text: t("nothingHint") }),
    h("div", { class: "empty-links" }, [
      h("a", { class: "opt", href: "#/leitor" }, [icon("book"), h("span", { text: t("reader") })]),
      h("a", { class: "opt", href: "#/mapa" }, [icon("map"), h("span", { text: t("map") })]),
    ])]);
}

export function problem(err, retry) {
  return h("div", { class: "empty bad" }, [icon("alert", "big"), h("h2", { text: t("errorTitle") }),
    h("p", { text: err instanceof ApiFail && err.status === 0 ? t("offline") : String(err.message || err) }),
    retry ? h("button", { type: "button", class: "opt", on: { click: retry } }, [icon("undo"), h("span", { text: t("retry") })]) : null]);
}
