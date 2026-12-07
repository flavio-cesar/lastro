// Map: the graph of one notebook, three questions in view and the rest under "more".
// A click on a note opens it beside the map, rendered, at its line; from there, the reader or the decision.

import { api, graphPage } from "../api.js";
import { CATEGORY_ICON, clear, decisionHref, h, icon, iconButton, readerHref } from "../dom.js";
import { getLang, t } from "../i18n.js";
import { problem } from "./decisoes.js";
import { mountGraph } from "./graph-adapter.js";
import { renderNote, showLine } from "./note-view.js";

const MAIN = [["holds", "check", "holds"], ["always", "eye", "agents"], ["conflict", "swap", "conflicts"]];
const MORE = [["all", "map", "everything"], ["heaviest", "law", "heaviest"], ["behind", "clock", "behind"], ["pending", "diamond", "pending"]];

export function mount(el, params, ctx) {
  const st = { notebooks: [], nb: null, graph: null, asked: null, node: null, ticket: 0 };
  const bar = h("div", { class: "mp-bar" });
  const stage = h("div", { class: "mp-stage" });
  const drawer = h("aside", { class: "mp-drawer", "aria-live": "polite", hidden: true });
  el.appendChild(h("section", { class: "mp" }, [bar, h("div", { class: "mp-body" }, [stage, drawer])]));
  const onTheme = (ev) => st.graph && st.graph.setTheme(ev.detail);
  window.addEventListener("lastro-theme", onTheme);

  async function start() {
    try {
      const info = await api.graph();
      st.notebooks = info.notebooks;
      route(params, info.default);
    } catch (err) {
      stage.replaceChildren(problem(err));
    }
  }

  function route(p, fallback) {
    const nb = p.nb && st.notebooks.includes(p.nb) ? p.nb : st.nb || fallback;
    if (nb !== st.nb) openNotebook(nb, p.n);
    else if (p.n && p.n !== st.node) st.graph.select(p.n);
    ctx.trail([{ label: t("map"), icon: "map", href: "#/mapa" }, { label: nb, icon: nb === "global" ? "globe" : "book" }]);
  }

  function openNotebook(nb, node) {
    st.nb = nb;
    if (st.graph) st.graph.destroy();
    closeDrawer();
    drawBar();
    clear(stage);
    stage.classList.add("loading");
    st.graph = mountGraph(stage, {
      data: { page: graphPage(nb), notebook: nb }, lang: getLang(), title: t("map"),
      theme: document.documentElement.getAttribute("data-theme"), select: node || null,
      onSelect: (id) => (id ? openNode(id) : closeDrawer()),
      onOpenFile: (path, line) => { location.hash = readerHref(path, line); },
      onDecide: (item) => { location.hash = decisionHref(item); },
    });
    const frame = stage.querySelector("iframe");
    if (frame) frame.addEventListener("load", () => stage.classList.remove("loading"), { once: true });
    else stage.classList.remove("loading");
  }

  function drawBar() {
    clear(bar);
    if (st.notebooks.length > 1) {
      const seg = h("div", { class: "seg nb-seg", role: "group" });
      for (const nb of st.notebooks) seg.appendChild(h("a", { href: "#/mapa?nb=" + encodeURIComponent(nb), "aria-pressed": nb === st.nb ? "true" : "false", class: "seg-link" },
        [icon(nb === "global" ? "globe" : "book"), h("span", { class: "lbl", text: nb })]));
      bar.appendChild(seg);
    }
    const asks = h("div", { class: "asks", role: "group" });
    const askBtn = ([key, iconName, label]) => h("button", { type: "button", class: "ask", "aria-pressed": st.asked === key ? "true" : "false",
      on: { click: () => ask(key) } }, [icon(iconName), h("span", { class: "lbl", text: t(label) })]);
    MAIN.forEach((q) => asks.appendChild(askBtn(q)));
    const menu = h("div", { class: "menu", role: "menu", hidden: true }, MORE.map(([key, iconName, label]) => h("button", { type: "button", role: "menuitem",
      class: "menu-item" + (st.asked === key ? " on" : ""), on: { click: () => { menu.hidden = true; ask(key); } } }, [icon(iconName), h("span", { text: t(label) })])));
    const more = h("button", { type: "button", class: "ask more", "aria-haspopup": "menu", "aria-expanded": "false",
      on: { click: () => { menu.hidden = !menu.hidden; more.setAttribute("aria-expanded", String(!menu.hidden)); } } },
    [icon("more"), h("span", { class: "lbl", text: t("more") })]);
    asks.appendChild(h("div", { class: "more-wrap" }, [more, menu]));
    bar.appendChild(asks);
  }

  function ask(key) {
    st.asked = key;
    closeDrawer();
    st.graph.ask(key);
    drawBar();
  }

  // --- the drawer: the note, read in place ------------------------------------------------
  async function openNode(id) {
    st.node = id;
    const ticket = ++st.ticket;
    drawer.hidden = false;
    drawer.classList.add("open");
    drawer.replaceChildren(h("div", { class: "sk-doc" }, [h("i"), h("i"), h("i")]));
    try {
      const node = await api.node(st.nb, id);
      if (ticket !== st.ticket) return;
      const kind = (node.type || "").toLowerCase();
      const head = h("header", { class: "dr-head" }, [
        h("p", { class: "dr-kind" }, [icon(CATEGORY_ICON[kind] || "note"), h("span", { text: [t("cat." + kind), node.status ? t("status." + node.status) : null, node.weight != null ? `${t("weight")} ${node.weight}` : null].filter(Boolean).join(" · ") })]),
        iconButton(t("close"), "x", { class: "ib", on: { click: () => { st.graph.clear && st.graph.clear(); closeDrawer(); } } }),
      ]);
      const title = h("h2", { class: "dr-title", text: node.statement || node.label });
      const acts = h("div", { class: "dr-acts" }, [
        node.source ? h("a", { class: "opt primary", href: readerHref(node.source, node.line) }, [icon("book"), h("span", { text: t("openReader") })]) : null,
        ...node.items.slice(0, 3).map((item) => h("a", { class: "opt prio-" + item.priority, href: decisionHref(item.id) },
          [icon(item.priority === "blocking" ? "alert" : "diamond"), h("span", { text: t("decide") })])),
      ]);
      const agents = node.agents.length ? h("p", { class: "dr-agents" }, [icon("agent"), h("span", { text: node.agents.join(", ") })]) : null;
      const excerpt = h("div", { class: "dr-note scroll" });
      drawer.replaceChildren(head, title, agents, acts, excerpt);
      if (!node.source) { excerpt.appendChild(h("p", { class: "muted", text: t("noSource") })); return; }
      const note = await api.file(node.source);
      if (ticket !== st.ticket) return;
      excerpt.appendChild(h("p", { class: "dr-file" }, [icon("file"), h("span", { text: node.source + (node.line ? ` · ${t("line")} ${node.line}` : "") })]));
      const body = h("div", { class: "dr-md" });
      excerpt.appendChild(body);
      const rendered = renderNote(body, note, {});
      requestAnimationFrame(() => showLine(rendered, node.line, excerpt));
    } catch (err) {
      if (ticket === st.ticket) drawer.replaceChildren(problem(err));
    }
  }

  function closeDrawer() {
    st.node = null;
    st.ticket++;
    drawer.classList.remove("open");
    drawer.hidden = true;
  }

  start();
  return {
    update(p) { if (st.notebooks.length) route(p); },
    leave() { return true; },
    unmount() { window.removeEventListener("lastro-theme", onTheme); if (st.graph) st.graph.destroy(); },
  };
}
