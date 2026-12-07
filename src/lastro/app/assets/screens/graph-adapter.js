// The thin adapter between the Map screen and the graph page of src/lastro/graphview.
//
// The screen talks to one interface, the one the graph page will expose as a module:
//     mountGraph(el, { data, lang, theme, onOpenFile(path, line), onSelect(id), onDecide(item) })
//       -> { ask(question), select(id), setTheme(theme), destroy() }
// When the page exposes it (window.LastroGraph.mountGraph, or a module the server lists), the screen
// uses it as it is. Until then this adapter frames the page the app's server writes for the notebook,
// hides the parts the app shows itself (its header buttons, its questions, its side panel and queue),
// and listens for the node the page selects (it writes #node=<id> in its own address).

const HIDE = `
  .bar .brand, #btn-queue, #btn-theme, #btn-side, #side > section:first-child, #panel, #queue { display: none !important; }
  .app { --panel-w: 0px !important; }
`;

export function mountGraph(el, opts) {
  const native = window.LastroGraph && window.LastroGraph.mountGraph;
  if (native) return native(el, opts);
  return frameGraph(el, opts);
}

function frameGraph(el, opts) {
  const frame = document.createElement("iframe");
  frame.className = "graph-frame";
  frame.title = opts.title || "map";
  frame.setAttribute("referrerpolicy", "no-referrer");
  // the page reads #node=<id> when it starts, so a link to a node opens with it selected
  frame.src = opts.data.page + (opts.select ? "#node=" + encodeURIComponent(opts.select) : "");
  el.appendChild(frame);
  let observer = null;
  let lastId = null;
  const pending = { ask: null };

  function win() { return frame.contentWindow; }
  function doc() { try { return frame.contentDocument; } catch (e) { return null; } }

  // The page reads its theme from storage when it starts, and repaints when its own theme button
  // is pressed: so the theme is stored before the frame loads, and a change presses that button.
  try { localStorage.setItem("lastro-theme", opts.theme); } catch (e) { /* storage off: the page follows the system */ }
  function setTheme(theme) {
    const d = doc();
    if (!d || !d.documentElement) return;
    const now = d.documentElement.getAttribute("data-theme");
    const toggle = d.getElementById("btn-theme");
    if (now !== theme && toggle) toggle.click();
    else if (now !== theme) d.documentElement.setAttribute("data-theme", theme);
  }

  function ask(question) {
    if (!doc() || !doc().getElementById("map")) { pending.ask = question; return; }
    win().location.hash = "#ask=" + question;
  }

  function select(id) {
    if (!doc() || !doc().getElementById("map")) return;
    win().location.hash = "#node=" + encodeURIComponent(id);
  }

  function readSelection() {
    const m = /^#node=(.+)$/.exec(win().location.hash || "");
    const id = m ? decodeURIComponent(m[1]) : null;
    if (id && id !== lastId) { lastId = id; opts.onSelect && opts.onSelect(id); }
    if (!id) lastId = null;
  }

  frame.addEventListener("load", () => {
    const d = doc();
    if (!d) return;
    const style = d.createElement("style");
    style.textContent = HIDE;
    d.head.appendChild(style);
    setTheme(opts.theme);
    const panel = d.getElementById("panel");
    if (panel) {
      observer = new MutationObserver(() => {
        if (panel.hasAttribute("data-open")) setTimeout(readSelection, 0);
        else { lastId = null; opts.onSelect && opts.onSelect(null); }
      });
      // a second click while the panel is open only changes its title: watch that too
      observer.observe(panel, { attributes: true, attributeFilter: ["data-open"], subtree: true, childList: true, characterData: true });
    }
    if (pending.ask) { ask(pending.ask); pending.ask = null; }
    setTimeout(readSelection, 300); // a node the address selected at start
  });

  return {
    ask, select, setTheme,
    clear() { const d = doc(); const close = d && d.getElementById("p-close"); if (close) close.click(); },
    destroy() { if (observer) observer.disconnect(); frame.remove(); },
  };
}
