// The Map's right button menu (QA-2026-12-10 F-02): the "more" menu's look, at the pointer. On a note it
// opens it, lists its decisions, shows its neighbours, copies its path or starts a rule near it; on the
// empty map it centres, shows everything, folds the key, shows the agents' context or starts a rule.
// mapa.js owns the map; this module only asks it through `host`.

import { api } from "../api.js";
import { h, icon, noteDecisionsHref } from "../dom.js";
import { t } from "../i18n.js";

// arrow keys walk a menu's items, round and round (the "more" menu uses it too)
export function menuKeys(ev) {
  const items = [...ev.currentTarget.querySelectorAll("[role=menuitem]")];
  const at = items.indexOf(document.activeElement);
  if (ev.key !== "ArrowDown" && ev.key !== "ArrowUp") return;
  ev.preventDefault();
  items[(at + (ev.key === "ArrowDown" ? 1 : items.length - 1)) % items.length].focus();
}

// host: { stage, notebook(), graph(), visible(), closeMore(), drawerOpen(), closeDrawer(), ask(key) }
export function createMapMenu(ctx, host) {
  let open = null; // { el, back }: the menu on screen and where the focus goes back to
  let ticket = 0;

  async function show({ id, x, y }) {
    close();
    host.closeMore();
    const mine = ++ticket;
    const active = document.activeElement;
    const back = active && active !== document.body ? active : host.stage.querySelector("canvas.map");
    const nb = host.notebook();
    const [node, rule] = await Promise.all([
      id ? api.node(nb, id).catch(() => null) : null, // without it, the menu still opens the note
      import("./rule-new.js").catch(() => null), // the editor of a new rule says when it can write
    ]);
    if (mine !== ticket || !host.visible()) return;
    const writes = rule && rule.canNewRule ? !!rule.canNewRule(ctx) : !(ctx.state && ctx.state.read_only);
    const items = (id ? noteItems(id, node, writes) : mapItems(writes)).filter(Boolean);
    const menu = h("div", { class: "menu mp-ctx", role: "menu", "aria-label": t("ctxMenu"), on: { keydown: menuKeys } },
      items.map(([iconName, label, run]) => h("button", { type: "button", role: "menuitem", class: "menu-item",
        on: { click: () => { close(true); run(); } } }, [icon(iconName), h("span", { text: label })])));
    menu.style.left = x + "px";
    menu.style.top = y + "px";
    document.body.appendChild(menu);
    // whole on screen: it opens towards the left or upwards when the point is near an edge
    // (its layout size: the entrance moves it a few pixels, the measure must not)
    const w = menu.offsetWidth, ht = menu.offsetHeight, pad = 8;
    menu.style.left = Math.max(pad, Math.min(x, innerWidth - w - pad)) + "px";
    menu.style.top = Math.max(pad, y + ht > innerHeight - pad ? y - ht : y) + "px";
    open = { el: menu, back };
    const first = menu.querySelector("[role=menuitem]");
    if (first) first.focus({ preventScroll: true });
  }

  function close(refocus) {
    ticket++;
    const m = open;
    if (!m) return;
    open = null;
    m.el.remove();
    if (refocus && m.back && m.back.isConnected) m.back.focus({ preventScroll: true });
  }

  function noteItems(id, node, writes) {
    const path = node && node.source;
    return [
      ["open", t("ctxOpen"), () => { const g = host.graph(); if (g) g.focus(id); }],
      path && node.items && node.items.length ? ["inbox", t("ctxDecisions"), () => { location.hash = noteDecisionsHref(path, id); }] : null,
      // in focus with its neighbours, without opening it: a drawer already open closes first
      ["target", t("ctxNeighbours"), () => { if (host.drawerOpen()) host.closeDrawer(); const now = host.graph(); if (now) now.focus(id, { quiet: true }); }],
      path ? ["copy", t("ctxCopy"), () => copyText(node.line ? `${path}:${node.line}` : path)] : null,
      writes ? ["pencil", t("ctxNewRuleNear"), () => newRule(id)] : null,
    ];
  }
  function mapItems(writes) {
    const g = host.graph(), context = !!(g && g.contextShown && g.contextShown());
    return [
      ["fit", t("ctxCenter"), () => g && g.fit()],
      ["map", t("everything"), () => host.ask("all")],
      g && g.canToggleKey && g.canToggleKey() ? ["info", t("ctxKey"), () => g.toggleKey()] : null,
      ["agent", t(context ? "ctxHideContext" : "ctxShowContext"), () => g && g.showContext(!context)],
      writes ? ["pencil", t("ctxNewRule"), () => newRule(null)] : null,
    ];
  }
  // the editor of a new rule is its own module (rule-new.js); without it, the item does nothing and breaks nothing
  function newRule(near) {
    import("./rule-new.js").then((m) => m.openNewRule(ctx, { notebook: host.notebook(), near: near || null })).catch(() => {});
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

  return { show, close, isOpen: () => !!open, contains: (target) => !!open && open.el.contains(target) };
}
