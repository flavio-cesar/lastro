// Hash routes, so every place in the app is a link: #/decisoes, #/leitor?f=<file>&l=<line>, #/mapa?n=<node>.
// A screen is a module with mount(el, params, ctx) -> { update(params), leave() -> bool, unmount() }.

export const ROUTES = ["decisoes", "leitor", "mapa"];

export function parse(hash) {
  const raw = (hash || "").replace(/^#\/?/, "");
  const [name, query] = raw.split("?");
  const params = Object.fromEntries(new URLSearchParams(query || ""));
  return { name: ROUTES.includes(name) ? name : "decisoes", params };
}

export function go(href) {
  if (location.hash === href) window.dispatchEvent(new HashChangeEvent("hashchange"));
  else location.hash = href;
}

export function createRouter(view, loaders, ctx, onRoute) {
  let current = null; // { name, screen }
  let lastHash = location.hash;

  async function show() {
    const { name, params } = parse(location.hash);
    if (current && current.name !== name && current.screen.leave && !current.screen.leave()) {
      history.replaceState(null, "", lastHash); // the screen asked to stay (unsaved edit)
      return;
    }
    lastHash = location.hash;
    onRoute(name, params);
    if (current && current.name === name) {
      current.screen.update(params);
      return;
    }
    const mod = await loaders[name]();
    if (current) current.screen.unmount();
    view.replaceChildren();
    const holder = document.createElement("div");
    holder.className = "screen screen-in";
    view.appendChild(holder);
    current = { name, screen: mod.mount(holder, params, ctx) };
  }

  window.addEventListener("hashchange", show);
  return { start: show, current: () => current };
}
