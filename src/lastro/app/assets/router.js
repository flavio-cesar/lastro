// Hash routes, so every place in the app is a link: #/decisoes, #/leitor?f=<file>&l=<line>, #/mapa?n=<node>.
//
// Each screen is mounted once and kept: going to another tab only hides it, so coming back (tab or the
// browser's back arrow) finds it as it was left: the same scroll, filter, open note, focused node.
// A screen is a module with mount(el, params, ctx) -> { update(params), show(params), hide(), unmount() }.
// Scroll positions of every `.scroll` inside a screen are also saved on hide and put back on show.

export const ROUTES = ["decisoes", "leitor", "mapa"];

// Where the app opens with no hash: the Map for `lastro scan --app` (it never decides anything), else Decisions.
export function home(state) {
  return state && state.source === "scan" ? "#/mapa" : "#/decisoes";
}

export function parse(hash) {
  const raw = (hash || "").replace(/^#\/?/, "");
  const [name, query] = raw.split("?");
  const params = Object.fromEntries(new URLSearchParams(query || ""));
  return { name: ROUTES.includes(name) ? name : "decisoes", params, query: query || "" };
}

export function go(href) {
  if (location.hash === href) window.dispatchEvent(new HashChangeEvent("hashchange"));
  else location.hash = href;
}

function saveScroll(holder) {
  return [...holder.querySelectorAll(".scroll")].map((el) => [el, el.scrollTop]);
}

export function createRouter(view, loaders, ctx, onRoute) {
  const screens = new Map(); // name -> { holder, screen, scroll, query }
  let current = null;

  async function show() {
    const { name, params, query } = parse(location.hash);
    onRoute(name, params);
    let entry = screens.get(name);
    if (current && current !== name) {
      const old = screens.get(current);
      old.scroll = saveScroll(old.holder);
      old.holder.setAttribute("data-hidden", "");
      old.holder.setAttribute("inert", "");
      old.holder.setAttribute("aria-hidden", "true");
      if (old.screen.hide) old.screen.hide();
    }
    if (!entry) {
      const mod = await loaders[name]();
      const holder = document.createElement("div");
      holder.className = "screen";
      view.appendChild(holder);
      entry = { holder, screen: null, scroll: [], query };
      screens.set(name, entry);
      entry.screen = mod.mount(holder, params, ctx);
    } else {
      const revisit = current !== name;
      entry.holder.removeAttribute("data-hidden");
      entry.holder.removeAttribute("inert");
      entry.holder.removeAttribute("aria-hidden");
      if (revisit) {
        for (const [el, top] of entry.scroll) if (el.isConnected) el.scrollTop = top;
        entry.holder.classList.remove("screen-in");
        void entry.holder.offsetWidth;
        entry.holder.classList.add("screen-in");
        if (entry.screen.show) entry.screen.show(params, query !== entry.query);
      } else if (query !== entry.query) entry.screen.update(params);
      entry.query = query;
    }
    entry.holder.classList.add("screen-in");
    current = name;
  }

  window.addEventListener("hashchange", show);
  return { start: show, current: () => current, screen: (name) => screens.get(name) };
}
