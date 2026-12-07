// Map: the graph of one notebook (mountGraph from src/lastro/graphview, served at /graph/), three
// questions in view and the rest under "more". A click on a note opens it beside the map, rendered,
// at its line; from there, the reader or the decision. The graph runs embedded: its own note panel,
// name, theme switch and questions stay out, so nothing shows twice.

import { api } from "../api.js";
import { CATEGORY_ICON, clear, decisionHref, h, icon, readerHref } from "../dom.js";
import { getLang, t } from "../i18n.js";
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
  const st = { notebooks: [], nb: null, graph: null, asked: null, node: null, ticket: 0, opening: 0 };
  const bar = h("div", { class: "mp-bar" });
  const stage = h("div", { class: "mp-stage" });
  const drawer = createNoteDrawer(ctx, { onState: (s) => { if (!s && st.node) { st.node = null; st.nodeInfo = null; } trail(); } });
  el.appendChild(h("section", { class: "mp" }, [bar, h("div", { class: "mp-body" }, [stage, drawer.el])]));
  graphStyles(true);
  el.lastroGraph = () => st.graph; // for tests and tools: the mounted graph's interface
  const onTheme = (ev) => st.graph && st.graph.setTheme(ev.detail);
  window.addEventListener("lastro-theme", onTheme);
  let mountGraph = null;

  async function start() {
    try {
      const [info, mod] = await Promise.all([api.graph(), import("/graph/main.js")]);
      mountGraph = mod.mountGraph;
      st.notebooks = info.notebooks;
      route(params, info.default);
    } catch (err) {
      stage.replaceChildren(problem(err));
    }
  }

  function route(p, fallback) {
    const nb = p.nb && st.notebooks.includes(p.nb) ? p.nb : st.nb || fallback;
    if (nb !== st.nb) openNotebook(nb, p.n);
    else if (p.n && p.n !== st.node && st.graph) st.graph.focus(p.n);
    trail();
  }

  async function openNotebook(nb, node) {
    st.nb = nb;
    st.version = ctx.version || 0;
    const ticket = ++st.opening;
    if (st.graph) { st.graph.destroy(); st.graph = null; }
    closeDrawer();
    drawBar();
    stage.replaceChildren(h("div", { class: "mp-loading", "aria-hidden": "true" }));
    try {
      const got = await api.graphData(nb);
      if (ticket !== st.opening) return;
      clear(stage);
      st.graph = mountGraph(stage, {
        data: got.data, sectors: got.sectors, lang: getLang(), theme: document.documentElement.getAttribute("data-theme"),
        icons: "/brand/icons.svg", embedded: true,
        details: (group) => api.graphDetail(nb, group).catch(() => null),
        onSelect: (id) => (id ? openNode(id) : closeDrawer()),
        onOpenFile: (path, line) => { location.hash = readerHref(path, line); },
        onDecide: (item) => { location.hash = decisionHref(String(item.id || "").split("/").pop()); },
      });
      if (st.asked) st.graph.setQuestion(st.asked);
      if (node) setTimeout(() => { if (ticket === st.opening && st.graph) st.graph.focus(node); }, 700);
    } catch (err) {
      if (ticket === st.opening) stage.replaceChildren(problem(err));
    }
  }

  function drawBar() {
    clear(bar);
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
    const menu = h("div", { class: "menu", role: "menu", hidden: true }, MORE.map(([key, iconName, label]) => h("button", { type: "button", role: "menuitem",
      class: "menu-item" + (st.asked === key ? " on" : ""), on: { click: () => { menu.hidden = true; ask(key); } } }, [icon(iconName), h("span", { text: t(label) })])));
    const more = h("button", { type: "button", class: "mp-ask mp-more", "aria-haspopup": "menu", "aria-expanded": "false",
      on: { click: () => { menu.hidden = !menu.hidden; more.setAttribute("aria-expanded", String(!menu.hidden)); } } },
    [icon("more"), h("span", { class: "lbl", text: t("more") })]);
    asks.appendChild(h("div", { class: "more-wrap" }, [more, menu]));
    bar.appendChild(asks);
  }

  function ask(key) {
    st.asked = key;
    closeDrawer();
    if (st.graph) st.graph.setQuestion(key);
    drawBar();
  }

  // --- the drawer: the note, read (and edited) in place: the same drawer as in Decisions ---------
  async function openNode(id) {
    st.node = id;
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
        node.items.length ? h("div", { class: "dr-acts" }, node.items.slice(0, 3).map((item) => h("a", { class: "opt prio-" + item.priority, href: decisionHref(item.id) },
          [icon(item.priority === "blocking" ? "alert" : "diamond"), h("span", { text: t("decide") })]))) : null,
      ];
      drawer.open({ path: node.source || null, line: node.line, notebook: st.nb, title: node.label, head });
    } catch (err) {
      if (ticket === st.ticket) ctx.toast(err.message || String(err), { tone: "bad", icon: "alert" });
    }
  }

  function closeDrawer() {
    st.node = null;
    st.nodeInfo = null;
    st.ticket++;
    if (drawer.isOpen()) drawer.close();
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
    // back from another tab: the same notebook, question and note; read again if a decision changed the vault
    show(p, changedQuery) {
      if (!st.notebooks.length) return;
      if (changedQuery && (p.n || p.nb)) route(p);
      else if ((ctx.version || 0) !== st.version) openNotebook(st.nb, st.node);
      else trail();
    },
    unmount() {
      window.removeEventListener("lastro-theme", onTheme);
      if (st.graph) st.graph.destroy();
      graphStyles(false);
    },

  };
}
