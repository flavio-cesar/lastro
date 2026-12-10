// Map: the graph of one notebook (mountGraph from src/lastro/graphview, served at /graph/), three
// questions in view and the rest under "more". A click on a note opens it beside the map, rendered,
// at its line; from there, the reader or the decision. The graph runs embedded: its own note panel,
// name, theme switch and questions stay out, so nothing shows twice.
// The address says what is open: #/mapa?nb=<notebook>&n=<note>; without n=, no note is open.

import { api } from "../api.js";
import { CATEGORY_ICON, clear, decisionHref, h, icon, mapHref, noteDecisionsHref, readerHref } from "../dom.js";
import { getLang, t } from "../i18n.js";
import { pendingIds } from "../pending.js";
import { parse } from "../router.js";
import { problem } from "./decisoes-card.js";
import { createNoteDrawer } from "./note-drawer.js";

const GRAPH_CSS = "/graph/graph.css";
const MAIN = [["holds", "check", "holds"], ["always", "eye", "agents"], ["conflict", "swap", "conflicts"]];
const MORE = [["all", "map", "everything"], ["heaviest", "law", "heaviest"], ["behind", "clock", "behind"], ["pending", "diamond", "pending"]];

// the graph's stylesheet is only on the page while the Map is: its class names are its own business
function graphStyles(on) {
  let link = document.querySelector("link[data-graph-css]");
  if (on && !link) {
    link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = GRAPH_CSS;
    link.setAttribute("data-graph-css", "");
    document.head.appendChild(link);
  } else if (!on && link) link.remove();
}

export function mount(el, params, ctx) {
  const st = { notebooks: [], nb: null, graph: null, asked: null, node: null, wanted: null, ticket: 0, opening: 0, visible: true, menu: null, ctxMenu: null, ctxTicket: 0 };
  const bar = h("div", { class: "mp-bar", on: { scroll: () => edges() } });
  const top = h("div", { class: "mp-top" }, [bar]);
  const stage = h("div", { class: "mp-stage" });
  // Closed (QA-2026-12-09-502): the drawer reports it as its exit begins, while it still sits over the map,
  // so the map is given back at once, without measuring, and the note is no longer drawn as selected
  // The map slides with the drawer (QA-2026-12-10 F-04): told the drawer's own duration and curve, the graph
  // moves the middle of the room left in view on them, from the frame the drawer starts in. The drawer puts its
  // animation on once open() returns, so it is read a microtask later, still before that frame is drawn.
  const drawer = createNoteDrawer(ctx, { onState: (s) => {
    if (!s && st.node) { st.node = null; st.nodeInfo = null; address(); if (st.graph) st.graph.clear(); }
    trail();
    queueMicrotask(() => {
      glideWithDrawer();
      if (s) cover(); else if (st.graph && st.graph.setCover) st.graph.setCover({ right: 0, bottom: 0 });
    });
  } });
  const body = h("div", { class: "mp-body" }, [stage, drawer.el]);
  el.appendChild(h("section", { class: "mp" }, [top, body]));
  graphStyles(true);
  el.lastroGraph = () => st.graph; // for tests and tools: the mounted graph's interface
  const onTheme = (ev) => st.graph && st.graph.setTheme(ev.detail);
  window.addEventListener("lastro-theme", onTheme);
  let mountGraph = null;

  // A decision waits out its undo window before it is sent (QA-2026-12-09-301, 401). The decisions given and
  // still in that window are the app's one set (pending.js, listening since Decisions first loaded, so a Map
  // mounted for the first time during the window knows them too): the Map counts and lists the queue without
  // those cards at once (read again now if on screen, else on its next visit), and takes them back on an undo.
  let shown = { pending: "", gone: new Set() }; // what the mounted map left out: the pending cards and their twins
  const landed = new Set(); // items a decision sent since then: the vault now says what the map already showed
  const pendingKey = () => pendingIds().sort().join("\n");
  const idsOf = (ev) => ((ev && ev.detail && ev.detail.items) || []).map((x) => String(x && typeof x === "object" ? x.id || x.item || "" : x || "")).filter(Boolean);
  // pending.js heard the event first (it was loaded before this screen): read again if the set changed
  const onPending = () => { if (st.visible && st.nb && !fresh()) openNotebook(st.nb, st.node); };
  const onDecided = (ev) => idsOf(ev).forEach((id) => landed.add(id));
  window.addEventListener("lastro:pending", onPending);
  window.addEventListener("lastro-decided", onDecided);
  // the mounted map says what the vault and the decisions still in their undo window say: a decision
  // that lands after the map left its card out needs no second reading
  function fresh() {
    if (version !== st.version) {
      if (!landed.size || ![...landed].every((id) => shown.gone.has(id))) return false;
      st.version = version;
      landed.clear();
    }
    return shown.pending === pendingKey();
  }

  // A decision is sent when its undo window ends, on whatever tab is in front, so it may land while the
  // Map is on screen: hear it then (Decisions bumps ctx.version) and read the vault again at once, unless
  // the map already left that card out. Decisions bump the version, then say which items landed
  // (lastro-decided): both are heard before the check.
  let version = ctx.version || 0;
  Object.defineProperty(ctx, "version", {
    configurable: true, enumerable: true, get: () => version,
    set: (n) => { version = n; queueMicrotask(() => { if (st.visible && st.nb && !fresh()) openNotebook(st.nb, st.node); }); },
  });

  // the "more" menu closes on Escape (back to its button) and on a click anywhere else
  // so does the right button's menu, back to where the focus was; Tab leaves it too
  const onKey = (ev) => {
    if (st.ctxMenu && (ev.key === "Escape" || ev.key === "Tab")) {
      if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); }
      closeCtx(ev.key === "Escape");
      return;
    }
    if (ev.key !== "Escape" || !menuOpen()) return;
    ev.preventDefault();
    ev.stopPropagation();
    setMenu(false, true);
  };
  const onPoint = (ev) => {
    if (st.ctxMenu && !st.ctxMenu.el.contains(ev.target)) closeCtx();
    if (menuOpen() && !st.menu.wrap.contains(ev.target)) setMenu(false);
  };
  const onAway = () => closeCtx();
  window.addEventListener("resize", onAway);
  window.addEventListener("blur", onAway);
  document.addEventListener("keydown", onKey, true);
  document.addEventListener("pointerdown", onPoint, true);
  const ro = window.ResizeObserver ? new ResizeObserver(() => edges()) : null;
  if (ro) ro.observe(bar);
  const roBody = window.ResizeObserver ? new ResizeObserver(() => cover()) : null;
  if (roBody) roBody.observe(body);

  // Only an opening or a closing glides: a report while the drawer stands still (a note changed, its width dragged)
  // finds no running animation, and the map follows at once.
  function glideWithDrawer() {
    if (!st.graph || !st.graph.glide) return;
    const cs = getComputedStyle(drawer.el), dur = cs.animationDuration || "";
    const anim = drawer.el.getAnimations ? drawer.el.getAnimations().find((a) => a.animationName === cs.animationName) : null;
    const ms = parseFloat(dur) * (/ms$/.test(dur) ? 1 : 1000);
    const moving = !drawer.el.hidden && cs.animationName && cs.animationName !== "none" && ms > 0
      && (!anim || (anim.playState === "running" && !(anim.currentTime >= ms)));
    st.graph.glide(moving ? { ms, ease: cs.animationTimingFunction, anim } : null);
  }

  // What of the map the open drawer lies over: below 1100 px it comes over the map's right side, on a
  // phone it is a sheet from below. The graph keeps the selected note in the part left in view
  // (QA-2026-12-09-305). Measured from the layout, not the screen, so its slide-in does not count.
  function cover() {
    if (!st.graph || !st.graph.setCover) return;
    const map = stage.querySelector("canvas.map");
    const d = drawer.el;
    if (!map || !drawer.isOpen() || d.offsetParent !== body) { st.graph.setCover({ right: 0, bottom: 0 }); return; }
    const b = body.getBoundingClientRect(), m = map.getBoundingClientRect();
    const mx0 = m.left - b.left, my0 = m.top - b.top, mx1 = mx0 + m.width, my1 = my0 + m.height;
    const x0 = Math.max(mx0, d.offsetLeft), y0 = Math.max(my0, d.offsetTop);
    const x1 = Math.min(mx1, d.offsetLeft + d.offsetWidth), y1 = Math.min(my1, d.offsetTop + d.offsetHeight);
    if (x1 <= x0 || y1 <= y0) { st.graph.setCover({ right: 0, bottom: 0 }); return; }
    // a sheet as wide as the map covers its foot; a drawer as tall as the map covers its right side
    if (x0 <= mx0 + 1 && x1 >= mx1 - 1) st.graph.setCover({ right: 0, bottom: my1 - y0 });
    else st.graph.setCover({ right: mx1 - x0, bottom: 0 });
  }

  // The drawer reads in the reading and code fonts, which nothing on the map uses: fetched while the map opens,
  // not on the first click, where their arrival laid the note out again (QA-2026-12-10 F-05)
  function warmFonts() {
    if (!document.fonts || !document.fonts.load) return;
    const css = getComputedStyle(document.documentElement);
    const read = css.getPropertyValue("--lt-font-read").trim(), mono = css.getPropertyValue("--lt-font-mono").trim();
    const fonts = read ? [`400 16px ${read}`, `italic 400 16px ${read}`] : [];
    if (mono) fonts.push(`400 14px ${mono}`);
    fonts.forEach((font) => document.fonts.load(font).catch(() => {}));
  }

  async function start() {
    warmFonts();
    try {
      const [info, mod] = await Promise.all([api.graph(), import("/graph/main.js")]);
      mountGraph = mod.mountGraph;
      // "global" holds for every notebook: it comes first (QA-2026-12-10 F-07)
      st.notebooks = [...info.notebooks].sort((a, b) => (b === "global") - (a === "global"));
      route(params, info.default);
    } catch (err) {
      stage.replaceChildren(problem(err));
    }
  }

  function route(p, fallback) {
    const nb = p.nb && st.notebooks.includes(p.nb) ? p.nb : st.nb || fallback;
    if (nb !== st.nb) openNotebook(nb, p.n);
    else if (p.n && p.n !== st.node && st.graph) st.graph.focus(p.n);
    else if (!p.n && (st.node || st.wanted)) { st.wanted = null; if (st.graph) st.graph.clear(); closeDrawer(); }
    trail();
  }

  async function openNotebook(nb, node) {
    const same = nb === st.nb;
    st.nb = nb;
    st.version = version;
    const ticket = ++st.opening;
    if (st.graph) { st.graph.destroy(); st.graph = null; }
    if (!same || !node) closeDrawer(); // the same note, read again: its drawer stays while the map comes back
    st.wanted = node || null;
    drawBar();
    address();
    stage.replaceChildren(h("div", { class: "mp-loading", "aria-hidden": "true" }));
    try {
      // the queue as Decisions shows it: its counts (cards, not items) and which items are one case
      const [got, fetched] = await Promise.all([api.graphData(nb), api.queue().catch(() => null)]);
      if (ticket !== st.opening) return;
      // the cards decided in Decisions and still in their undo window are taken as decided (QA-2026-12-09-301)
      const { queue, data, gone } = withoutPending(fetched, got.data);
      shown = { pending: pendingKey(), gone };
      landed.clear();
      const twins = {};
      for (const card of (queue && queue.items) || []) {
        for (const twin of card.twins || []) twins["Resolution/" + twin] = "Resolution/" + card.id;
      }
      // every card of the app, those of another notebook too: the map's queue lists them all (QA-2026-12-09-102)
      const cards = queue && queue.items ? queue.items.map((card) => ({
        id: "Resolution/" + card.id, notebook: card.notebook, priority: card.priority, kind: card.kind,
        proposal: card.proposal || card.title, about: (card.sides || []).map((side) => side.claim).filter(Boolean),
      })) : null;
      clear(stage);
      st.graph = mountGraph(stage, {
        data, sectors: got.sectors, lang: getLang(), theme: document.documentElement.getAttribute("data-theme"),
        counts: (queue && queue.counts) || (ctx.state && ctx.state.counts) || null, twins, queue: cards,
        icons: "/brand/icons.svg", embedded: true,
        details: (group) => api.graphDetail(nb, group).catch(() => null),
        onSelect: (id) => (id ? openNode(id) : closeDrawer()),
        onOpenFile: (path, line) => { location.hash = readerHref(path, line); },
        onDecide: (item) => { location.hash = decisionHref(String(item.id || "").split("/").pop()); },
        onElsewhere: (item) => elsewhere(item),
        onContextMenu: (at) => contextMenu(at),
      });
      if (st.asked) st.graph.setQuestion(st.asked);
      cover();
      if (node) setTimeout(() => { if (ticket === st.opening && st.graph && st.wanted === node) st.graph.focus(node); }, 700);
    } catch (err) {
      if (ticket === st.opening) stage.replaceChildren(problem(err));
    }
  }

  // The queue and the map without the cards still in their undo window: their items (and twins) leave
  // the queue, the counts and the map's queue notes, as they will once the decision is sent.
  function withoutPending(queue, data) {
    const gone = new Set(), pending = new Set(pendingIds());
    if (!pending.size || !queue || !queue.items) return { queue, data, gone };
    const left = [], counts = { ...(queue.counts || {}) };
    for (const card of queue.items) {
      if (!pending.has(card.id)) { left.push(card); continue; }
      gone.add(card.id);
      (card.twins || []).forEach((twin) => gone.add(twin));
      if (typeof counts.waiting === "number") counts.waiting = Math.max(0, counts.waiting - 1);
      if (card.priority === "blocking" && typeof counts.blocking === "number") counts.blocking = Math.max(0, counts.blocking - 1);
    }
    if (!gone.size) return { queue, data, gone };
    const out = new Set([...gone].map((id) => "Resolution/" + id));
    const nodes = data.nodes.filter((n) => !(n.type === "Resolution" && out.has(n.id)));
    const edges = data.edges.filter((e) => !out.has(e.source) && !out.has(e.target));
    return { queue: { ...queue, items: left, counts }, data: { ...data, nodes, edges }, gone };
  }

  // A card of another notebook, picked in the map's queue: that notebook's map, at the first of its notes
  // that is on it; with none (or no map for that notebook), the decision itself.
  async function elsewhere(item) {
    const nb = item.notebook, id = String(item.id || "").split("/").pop();
    if (nb && st.notebooks.includes(nb)) {
      for (const note of item.about || []) {
        try {
          await api.node(nb, note);
          location.hash = mapHref(note, nb);
          return;
        } catch { /* not on that map: the next one */ }
      }
    }
    location.hash = decisionHref(id);
  }

  // the address follows the open note; replaced, not pushed, so Back still leaves the Map
  function address() {
    if (!st.nb || parse(location.hash).name !== "mapa") return;
    const now = parse(location.hash).params, n = st.node || st.wanted || null;
    if ((now.nb || null) === st.nb && (now.n || null) === n) return;
    location.replace(mapHref(n, st.nb));
  }

  function drawBar() {
    clear(bar);
    st.menu = null;
    if (st.notebooks.length > 1) {
      const seg = h("div", { class: "seg nb-seg", role: "group" });
      for (const nb of st.notebooks) seg.appendChild(h("a", { href: "#/mapa?nb=" + encodeURIComponent(nb), "aria-pressed": nb === st.nb ? "true" : "false", class: "seg-link" },
        [icon(nb === "global" ? "globe" : "book"), h("span", { class: "lbl", text: nb })]));
      bar.appendChild(seg);
    }
    const asks = h("div", { class: "mp-asks", role: "group" });
    const askBtn = ([key, iconName, label]) => h("button", { type: "button", class: "mp-ask", "aria-pressed": st.asked === key ? "true" : "false",
      on: { click: () => ask(key) } }, [icon(iconName), h("span", { class: "lbl", text: t(label) })]);
    MAIN.forEach((q) => asks.appendChild(askBtn(q)));
    const menu = h("div", { class: "menu", role: "menu", hidden: true, on: { keydown: menuKeys } }, MORE.map(([key, iconName, label]) => h("button", { type: "button", role: "menuitem",
      class: "menu-item" + (st.asked === key ? " on" : ""), on: { click: () => { setMenu(false); ask(key); } } }, [icon(iconName), h("span", { text: t(label) })])));
    const more = h("button", { type: "button", class: "mp-ask mp-more", "aria-haspopup": "menu", "aria-expanded": "false",
      on: { click: () => setMenu(!menuOpen()) } },
    [icon("more"), h("span", { class: "lbl", text: t("more") })]);
    const wrap = h("div", { class: "more-wrap" }, [more, menu]);
    st.menu = { menu, more, wrap };
    asks.appendChild(wrap);
    bar.appendChild(asks);
    edges();
  }

  function menuOpen() { return !!(st.menu && !st.menu.menu.hidden); }
  function setMenu(open, refocus) {
    if (!st.menu) return;
    const { menu, more } = st.menu;
    menu.hidden = !open;
    more.setAttribute("aria-expanded", String(open));
    top.classList.toggle("menu-open", open);
    menu.classList.remove("end");
    if (open) {
      // whole on screen: when it would run past the right edge, it opens towards the left
      if (menu.getBoundingClientRect().right > window.innerWidth - 8) menu.classList.add("end");
    } else if (refocus) more.focus();
  }
  function menuKeys(ev) {
    const items = [...ev.currentTarget.querySelectorAll("[role=menuitem]")];
    const at = items.indexOf(document.activeElement);
    if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp") return;
    ev.preventDefault();
    items[(at + (ev.key === "ArrowDown" ? 1 : items.length - 1)) % items.length].focus();
  }

  // the questions scroll sideways on a phone: a faded edge says there is more that way
  function edges() {
    const room = bar.scrollWidth - bar.clientWidth;
    top.toggleAttribute("data-more-left", room > 2 && bar.scrollLeft > 2);
    top.toggleAttribute("data-more-right", room > 2 && bar.scrollLeft < room - 2);
  }

  // a second click on the question that is on takes it off: back to everything (QA-2026-12-10 F-06)
  function ask(key) {
    const off = st.asked === key && key !== "all";
    st.asked = off ? null : key;
    st.wanted = null;
    closeDrawer();
    if (st.graph) st.graph.setQuestion(off ? "all" : key);
    drawBar();
  }

  // --- the right button's menu (QA-2026-12-10 F-02): the "more" menu's look, at the pointer ---------
  async function contextMenu({ id, x, y }) {
    closeCtx();
    setMenu(false);
    const ticket = ++st.ctxTicket;
    const active = document.activeElement;
    const back = active && active !== document.body ? active : stage.querySelector("canvas.map");
    const [node, rule] = await Promise.all([
      id ? api.node(st.nb, id).catch(() => null) : null, // without it, the menu still opens the note
      import("./rule-new.js").catch(() => null), // the editor of a new rule says when it can write
    ]);
    if (ticket !== st.ctxTicket || !st.visible) return;
    const writes = rule && rule.canNewRule ? !!rule.canNewRule(ctx) : !(ctx.state && ctx.state.read_only);
    const items = (id ? noteItems(id, node, writes) : mapItems(writes)).filter(Boolean);
    const menu = h("div", { class: "menu mp-ctx", role: "menu", "aria-label": t("ctxMenu"), on: { keydown: menuKeys } },
      items.map(([iconName, label, run]) => h("button", { type: "button", role: "menuitem", class: "menu-item",
        on: { click: () => { closeCtx(true); run(); } } }, [icon(iconName), h("span", { text: label })])));
    menu.style.left = x + "px";
    menu.style.top = y + "px";
    document.body.appendChild(menu);
    // whole on screen: it opens towards the left or upwards when the point is near an edge
    // (its layout size: the entrance moves it a few pixels, the measure must not)
    const w = menu.offsetWidth, ht = menu.offsetHeight, pad = 8;
    menu.style.left = Math.max(pad, Math.min(x, innerWidth - w - pad)) + "px";
    menu.style.top = Math.max(pad, y + ht > innerHeight - pad ? y - ht : y) + "px";
    st.ctxMenu = { el: menu, back };
    const first = menu.querySelector("[role=menuitem]");
    if (first) first.focus({ preventScroll: true });
  }

  function closeCtx(refocus) {
    st.ctxTicket++;
    const m = st.ctxMenu;
    if (!m) return;
    st.ctxMenu = null;
    m.el.remove();
    if (refocus && m.back && m.back.isConnected) m.back.focus({ preventScroll: true });
  }

  function noteItems(id, node, writes) {
    const path = node && node.source;
    return [
      ["open", t("ctxOpen"), () => st.graph && st.graph.focus(id)],
      path && node.items && node.items.length ? ["inbox", t("ctxDecisions"), () => { location.hash = noteDecisionsHref(path, id); }] : null,
      // in focus with its neighbours, without opening it: a drawer already open closes first
      ["target", t("ctxNeighbours"), () => { if (drawer.isOpen()) closeDrawer(); if (st.graph) st.graph.focus(id, { quiet: true }); }],
      path ? ["copy", t("ctxCopy"), () => copyText(node.line ? `${path}:${node.line}` : path)] : null,
      writes ? ["pencil", t("ctxNewRuleNear"), () => newRule(id)] : null,
    ];
  }
  function mapItems(writes) {
    const g = st.graph, context = !!(g && g.contextShown && g.contextShown());
    return [
      ["fit", t("ctxCenter"), () => g && g.fit()],
      ["map", t("everything"), () => ask("all")],
      g && g.canToggleKey && g.canToggleKey() ? ["info", t("ctxKey"), () => g.toggleKey()] : null,
      ["agent", t(context ? "ctxHideContext" : "ctxShowContext"), () => g && g.showContext(!context)],
      writes ? ["pencil", t("ctxNewRule"), () => newRule(null)] : null,
    ];
  }
  // the editor of a new rule is its own module (rule-new.js); without it, the item does nothing and breaks nothing
  function newRule(near) {
    import("./rule-new.js").then((m) => m.openNewRule(ctx, { notebook: st.nb, near: near || null })).catch(() => {});
  }
  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const area = h("textarea", { class: "sr-only", "aria-hidden": "true" });
      area.value = text;
      document.body.appendChild(area);
      area.select();
      document.execCommand("copy");
      area.remove();
    }
    ctx.toast(t("ctxCopied"), { icon: "check" });
  }

  // --- the drawer: the note, read (and edited) in place: the same drawer as in Decisions ---------
  async function openNode(id) {
    st.node = id;
    st.wanted = null;
    address();
    const ticket = ++st.ticket;
    try {
      const node = await api.node(st.nb, id);
      if (ticket !== st.ticket) return;
      st.nodeInfo = node;
      const kind = (node.type || "").toLowerCase();
      const head = [
        h("p", { class: "dr-kind" }, [icon(CATEGORY_ICON[kind] || "note"), h("span", { text: [t("cat." + kind), node.status ? t("status." + node.status) : null, node.weight != null ? `${t("weight")} ${node.weight}` : null].filter(Boolean).join(" · ") })]),
        h("h2", { class: "dr-title", text: node.statement || node.label }),
        node.agents.length ? h("p", { class: "dr-agents" }, [icon("agent"), h("span", { text: node.agents.join(", ") })]) : null,
      ];
      drawer.open({ path: node.source || null, line: node.line, node: id, notebook: st.nb, title: node.label, head });
    } catch (err) {
      if (ticket === st.ticket) ctx.toast(err.message || String(err), { tone: "bad", icon: "alert" });
    }
  }

  function closeDrawer() {
    st.node = null;
    st.nodeInfo = null;
    st.ticket++;
    if (drawer.isOpen()) drawer.close();
    address();
    trail();
  }

  // Map › notebook › subject › note: each step back closes the note
  function trail() {
    if (!st.nb) return;
    const back = () => { closeDrawer(); if (st.graph) st.graph.setQuestion(st.asked || "all"); };
    const steps = [{ label: t("map"), icon: "map", on: back }, { label: st.nb, icon: st.nb === "global" ? "globe" : "book", on: back }];
    const n = st.node && st.nodeInfo;
    if (n) {
      if (n.sector) steps.push({ label: n.sector, icon: "folder", on: back });
      const label = n.label || n.id;
      steps.push({ label: label.length > 48 ? label.slice(0, 47) + "…" : label, icon: CATEGORY_ICON[(n.type || "").toLowerCase()] || "note" });
    }
    ctx.trail("mapa", steps);
  }

  start();
  return {
    update(p) { if (st.notebooks.length) route(p); },
    // back from another tab: the same notebook, question and note, unless the link names others
    // (a link without a note opens none); read again if a decision changed the vault meanwhile
    show(p, changedQuery) {
      st.visible = true;
      if (!st.notebooks.length) return;
      if (st.nb && !fresh()) {
        const nb = p.nb && st.notebooks.includes(p.nb) ? p.nb : st.nb;
        openNotebook(nb, changedQuery ? p.n || null : st.node);
        trail();
      } else if (changedQuery) route(p);
      else { address(); trail(); }
    },
    hide() { st.visible = false; setMenu(false); closeCtx(); },
    unmount() {
      closeCtx();
      window.removeEventListener("resize", onAway);
      window.removeEventListener("blur", onAway);
      window.removeEventListener("lastro-theme", onTheme);
      window.removeEventListener("lastro:pending", onPending);
      window.removeEventListener("lastro-decided", onDecided);
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("pointerdown", onPoint, true);
      if (ro) ro.disconnect();
      if (roBody) roBody.disconnect();
      Object.defineProperty(ctx, "version", { configurable: true, enumerable: true, writable: true, value: version });
      if (st.graph) st.graph.destroy();
      graphStyles(false);
    },
  };
}
