/* Small DOM helpers and the markup of the graph block.
 * The markup is constant: data never goes through innerHTML, only through h(). */

export function h(tag, attrs, kids) {
  var el = document.createElement(tag);
  if (attrs) for (var k in attrs) {
    if (attrs[k] == null || attrs[k] === false) continue;
    if (k === "text") el.textContent = attrs[k];
    else if (k === "html") el.innerHTML = attrs[k]; // constant icon markup only, never data
    else if (k === "on") for (var ev in attrs.on) el.addEventListener(ev, attrs.on[ev]);
    else if (k === "style") el.style.cssText = attrs[k];
    else el.setAttribute(k, attrs[k] === true ? "" : attrs[k]);
  }
  (kids || []).forEach(function (kid) { if (kid != null) el.appendChild(typeof kid === "string" ? document.createTextNode(kid) : kid); });
  return el;
}
export function norm(s) { return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""); }
export function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
// a colour token (#rgb, #rrggbb or rgb()) at an opacity, for the canvas
export function withAlpha(colour, a) {
  var c = String(colour || "").trim(), m;
  if ((m = /^#([0-9a-f]{3})$/i.exec(c))) c = "#" + m[1].split("").map(function (x) { return x + x; }).join("");
  if ((m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})/i.exec(c))) return "rgba(" + parseInt(m[1], 16) + "," + parseInt(m[2], 16) + "," + parseInt(m[3], 16) + "," + a + ")";
  if ((m = /^rgba?\(([^,]+),([^,]+),([^,)]+)/i.exec(c))) return "rgba(" + m[1] + "," + m[2] + "," + m[3] + "," + a + ")";
  return c;
}

// the whole block; `p` prefixes every id so two graphs can live on one page, `I` draws an icon
var KEY_GLYPH = '<circle cx="6" cy="7" r="1.6"/><circle cx="6" cy="12" r="1.6"/><circle cx="6" cy="17" r="1.6"/><path d="M10.5 7h8M10.5 12h8M10.5 17h8"/>';

export function graphMarkup(p, I) {
  var CLOSE = I("i-close"), LENS = I("i-search");
  return '<div class="lt-graph" data-lastro-graph>' +
  '<header class="bar">' +
    '<button class="icon only-small" id="' + p + 'btn-side" type="button" aria-controls="' + p + 'side" aria-expanded="false">' + I("i-filter") + '<span class="sr-only" data-t="filters"></span></button>' +
    '<div class="brand">' + I("i-lastro", "mark") + '<span class="name">lastro</span><span class="notebook" id="' + p + 'notebook"></span></div>' +
    '<p class="summary" id="' + p + 'summary"></p>' +
    '<div class="search">' + LENS + '<label class="sr-only" for="' + p + 'q" data-t="search"></label>' +
      '<input id="' + p + 'q" type="search" autocomplete="off" spellcheck="false" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="' + p + 'q-list">' +
      '<ul class="q-list" id="' + p + 'q-list" role="listbox" hidden></ul></div>' +
    '<button class="btn-queue" id="' + p + 'btn-queue" type="button" aria-controls="' + p + 'queue" aria-expanded="false">' + I("i-decisions") +
      '<span data-t="queue"></span><span class="count" id="' + p + 'queue-count"></span></button>' +
    '<button class="icon btn-theme" id="' + p + 'btn-theme" type="button">' + I("i-theme-dark", "to-dark") + I("i-theme-light", "to-light") + '<span class="sr-only" data-t="theme"></span></button>' +
  '</header>' +
  '<aside class="side" id="' + p + 'side">' +
    '<section aria-labelledby="' + p + 'h-ask"><h2 id="' + p + 'h-ask" data-t="ask"></h2><div class="presets" id="' + p + 'presets"></div><p class="showing" id="' + p + 'showing" aria-live="polite"></p></section>' +
    '<section aria-labelledby="' + p + 'h-tree"><h2 id="' + p + 'h-tree" data-t="tree"></h2>' +
      '<div class="tree-search">' + LENS + '<label class="sr-only" for="' + p + 'tree-q" data-t="treeFilter"></label><input id="' + p + 'tree-q" type="search" autocomplete="off" spellcheck="false"></div>' +
      '<div class="tree" id="' + p + 'tree"></div></section>' +
    '<details class="more"><summary data-t="howToRead"></summary><ul class="legend" id="' + p + 'legend"></ul></details>' +
    '<details class="more"><summary data-t="moreFilters"></summary><div class="filters">' +
      '<fieldset class="chips" id="' + p + 'f-kinds"><legend data-t="kind"></legend></fieldset>' +
      '<fieldset class="chips" id="' + p + 'f-modes"><legend data-t="readMode"></legend></fieldset>' +
      '<div class="field"><label for="' + p + 'f-agent" data-t="agent"></label><div class="select"><select id="' + p + 'f-agent"></select></div></div>' +
      '<div class="field"><label for="' + p + 'f-state" data-t="state"></label><div class="select"><select id="' + p + 'f-state"></select></div></div>' +
      '<div class="field"><label for="' + p + 'f-weight"><span data-t="minWeight"></span> <output id="' + p + 'f-weight-out" for="' + p + 'f-weight">0</output></label>' +
        '<input id="' + p + 'f-weight" type="range" min="0" max="10" step="1" value="0"></div>' +
      '<label class="switch"><input id="' + p + 'f-context" name="context" type="checkbox"><span data-t="showContext"></span></label>' +
      '<label class="switch"><input id="' + p + 'f-pending" name="pending" type="checkbox"><span data-t="pendingOnly"></span></label>' +
      '<label class="switch"><input id="' + p + 'f-edges" name="all-links" type="checkbox"><span data-t="allLinks"></span></label>' +
    '</div></details>' +
  '</aside>' +
  '<main class="stage" id="' + p + 'stage">' +
    '<canvas class="map" id="' + p + 'map" tabindex="0" role="img"></canvas>' +
    '<canvas class="overlay" id="' + p + 'overlay" aria-hidden="true"></canvas>' +
    '<canvas class="labels" id="' + p + 'labels" aria-hidden="true"></canvas>' +
    // the name of the note under the pointer when no card fits by it; the canvas already says the selected
    // note out loud, and a pointer is not how a screen reader moves: read once, not twice
    '<div class="strip" id="' + p + 'strip" aria-hidden="true"></div>' +
    '<div class="key" id="' + p + 'key" aria-hidden="true"></div>' +
    // on a phone the key folds away behind this button, so it never sits on the notes
    '<button class="icon key-btn only-small" id="' + p + 'key-btn" type="button" aria-controls="' + p + 'key" aria-expanded="false">' + I(KEY_GLYPH) +
      '<span class="sr-only" data-t="howToRead"></span></button>' +
    '<div class="zoom" role="group">' +
      '<button class="icon" id="' + p + 'z-in" type="button">' + I("i-zoom-in") + '<span class="sr-only" data-t="zoomIn"></span></button>' +
      '<button class="icon" id="' + p + 'z-out" type="button">' + I("i-zoom-out") + '<span class="sr-only" data-t="zoomOut"></span></button>' +
      '<button class="icon" id="' + p + 'z-fit" type="button">' + I("i-fit") + '<span class="sr-only" data-t="fit"></span></button>' +
    '</div>' +
    '<div class="message" id="' + p + 'message" hidden></div>' +
  '</main>' +
  '<aside class="panel" id="' + p + 'panel" aria-labelledby="' + p + 'p-title">' +
    '<div class="panel-head"><p class="kind" id="' + p + 'p-kind"></p><button class="icon" id="' + p + 'p-close" type="button">' + CLOSE + '<span class="sr-only" data-t="close"></span></button></div>' +
    '<h2 class="panel-title" id="' + p + 'p-title" tabindex="-1"></h2><div id="' + p + 'p-body"></div>' +
  '</aside>' +
  '<aside class="panel" id="' + p + 'queue" aria-labelledby="' + p + 'q-title">' +
    '<div class="panel-head"><p class="kind" id="' + p + 'q-kicker"></p><button class="icon" id="' + p + 'q-close" type="button">' + CLOSE + '<span class="sr-only" data-t="close"></span></button></div>' +
    '<h2 class="panel-title" id="' + p + 'q-title" tabindex="-1" data-t="queueTitle"></h2><ol class="queue-list" id="' + p + 'q-items"></ol>' +
  '</aside>' +
  '<div class="sr-only" id="' + p + 'live" aria-live="polite"></div>' +
  '</div>';
}
