/* Lastro graph page.
 *
 * Canvas 2D drawn by hand: no library, no build step, no network, no modules,
 * so the folder opens from disk with two clicks. The data arrive by <script>:
 *   window.LASTRO_GRAPH            data/skeleton.js (graph-data contract v1)
 *   window.LASTRO_DETAILS[group]   data/detail-<group>.js, added on a click
 * Positions come from the export (lastro.graphview.layout): nothing moves by
 * itself, the same data always give the same map.
 */
(function () {
  "use strict";

  var STRINGS = {
    en: {
      filters: "Filters", search: "Search the map", searchPh: "Search a note, file or subject",
      queue: "Queue", theme: "Light or dark", ask: "Ask the map", howToRead: "How to read it", filter: "Filter", reset: "Show everything",
      kind: "Kind", readMode: "How agents read it", agent: "Agent", state: "Situation", minWeight: "Weighs at least",
      pendingOnly: "Only what waits for a decision", allLinks: "Show every link",
      zoomIn: "Zoom in", zoomOut: "Zoom out", fit: "See the whole map", close: "Close",
      queueKicker: "Read only", queueTitle: "Waiting for your decision",
      queueHint: "Copy the command and run it, or give the sentence to your agent.",
      presets: [["all", "Everything"], ["holds", "What holds here?"], ["always", "What is always read?"], ["heaviest", "Which law weighs most?"],
        ["conflict", "Where do notes disagree?"], ["behind", "What was left behind?"], ["pending", "What waits for me?"]],
      notes: function (n) { return n + (n === 1 ? " note" : " notes"); },
      conflicts: function (n) { return n + (n === 1 ? " conflict" : " conflicts"); },
      waiting: function (n) { return n + " waiting for you"; },
      showing: function (a, b) { return a === b ? "All " + b + " on the map are shown" : a + " of the " + b + " on the map are shown"; },
      cat: { rule: "Law", decision: "Decision", state: "State", memory: "Memory", reference: "Research", source: "File", agent: "Agent", resolution: "Open question", other: "Other" },
      rings: ["laws", "decisions", "states", "memories", "open questions", "files", "agents", "research"],
      modes: { always: "Always read", on_task: "Read for a task", on_demand: "Only when asked", unreached: "No agent reaches it", none: "Not set" },
      states: { all: "Everything", holds: "Holds now", out: "No longer holds", conflict: "In conflict", stale: "Out of date", behind: "Left behind" },
      everyAgent: "Every agent",
      moreFilters: "More filters", showContext: "Show files and agents",
      parts: { notes: [" note", " notes"], conflicts: [" conflict", " conflicts"], waiting: [" waiting for you", " waiting for you"], blocking: [" blocking", " blocking"] },
      legend: { lead: "Closer to the centre", leadRest: " = more authority.", order: "From the centre out", each: "Each slice is one subject.",
        size: "Bigger: weighs more", ring: "Outline: always read", blocking: "Red ring: blocks you, decide first", important: "Amber ring: important, waits for you",
        conflict: "Red line: the two disagree", replaced: "Dashed line: replaced", faded: "Faded: no longer holds", pending: "Waits for your decision",
        context: "Files and agents stay hidden until a question or a click needs them." },
      inQueue: "In the queue", pairedIn: "in the queue with", tree: "Every note", treeFilter: "Filter the list",
      groups: { rule: "Laws", decision: "Decisions", state: "States", memory: "Memories", reference: "Research", resolution: "Queue", source: "Files", agent: "Agents" },
      showMore: function (n) { return "Show " + n + " more"; },
      weightOf: function (n) { return "weight " + n; },
      whyWeighs: function (n) { return "Why it weighs " + n; },
      quote: "In the source", where: "File", line: "line", date: "Date", decidedBy: "Decided by", readBy: "Read by", subject: "Subject",
      history: "History", links: "Connected to", loading: "Loading the detail", noDetail: "This export has no detail for this note.",
      moreLinks: function (n) { return "Show " + n + " more"; },
      openGroup: function (n) { return "Put the " + n + " notes on the map"; }, closeGroup: "Close the group",
      groupOpen: function (n) { return n + " notes are on the map, at the outer edge."; }, groupHint: "Click to open",
      backToQueue: "Back to the queue",
      prio: { blocking: "Blocking", important: "Important", can_wait: "Can wait" },
      qkind: { conflict: "Conflict", stale_copy: "Old copy", superseded_cited: "Replaced, still cited", newer_memory: "Newer memory", duplicate: "Duplicate", undated: "No date" },
      copyCmd: "Copy command", copySay: "Copy sentence", copied: "Copied", queueEmpty: "Nothing waits for a decision.",
      sayFallback: function (id, p) { return "Lastro has an open question " + id + ": " + p + ". Tell me what to keep."; },
      status: { in_force: "holds", revoked: "revoked", suspended: "suspended", superseded: "replaced", proposed: "proposed", unknown: "unknown", open: "open" },
      rel: { MENTIONED_IN: "mentioned in", SUPERSEDES: "replaces", CONFLICTS_WITH: "disagrees with", ABOUT: "about", LOADS: "loads", CITES: "cites",
        SUMMARIZED_IN: "summarised in", DERIVES_FROM: "comes from", NEXT_READ: "read next" },
      relIn: { MENTIONED_IN: "mentions", SUPERSEDES: "replaced by", CONFLICTS_WITH: "disagrees with", ABOUT: "open question", LOADS: "loaded by", CITES: "cited by",
        SUMMARIZED_IN: "summarises", DERIVES_FROM: "source of", NEXT_READ: "read before" },
      suspect: "may disagree with",
      noData: "The map data did not load (data/skeleton.js). Run lastro graph again to write this folder.",
      noCanvas: "This browser cannot draw the map.",
      canvasLabel: function (n) { return "Map of " + n + " notes. Use the search box, the questions on the left or the queue to reach a note with the keyboard."; },
      none: "none", noMatch: "Nothing found", tipOpen: "click to see why"
    },
    pt: {
      filters: "Filtros", search: "Buscar no mapa", searchPh: "Busque uma anotação, arquivo ou assunto",
      queue: "Fila", theme: "Claro ou escuro", ask: "Pergunte ao mapa", howToRead: "Como ler", filter: "Filtrar", reset: "Mostrar tudo",
      kind: "Tipo", readMode: "Como os agentes leem", agent: "Agente", state: "Situação", minWeight: "Peso mínimo",
      pendingOnly: "Só o que espera decisão", allLinks: "Mostrar todas as ligações",
      zoomIn: "Aproximar", zoomOut: "Afastar", fit: "Ver o mapa inteiro", close: "Fechar",
      queueKicker: "Só leitura", queueTitle: "Esperando a sua decisão",
      queueHint: "Copie o comando e rode, ou passe a frase para o seu agente.",
      presets: [["all", "Tudo"], ["holds", "O que vale aqui?"], ["always", "O que é sempre lido?"], ["heaviest", "Qual lei pesa mais?"],
        ["conflict", "Onde há conflito?"], ["behind", "O que ficou para trás?"], ["pending", "O que espera por mim?"]],
      notes: function (n) { return n + (n === 1 ? " anotação" : " anotações"); },
      conflicts: function (n) { return n + (n === 1 ? " conflito" : " conflitos"); },
      waiting: function (n) { return n + " esperando você"; },
      showing: function (a, b) { return a === b ? "Aparecem todas as " + b + " do mapa" : "Aparecem " + a + " das " + b + " do mapa"; },
      cat: { rule: "Lei", decision: "Decisão", state: "Estado", memory: "Memória", reference: "Pesquisa", source: "Arquivo", agent: "Agente", resolution: "Pendência", other: "Outro" },
      rings: ["leis", "decisões", "estados", "memórias", "pendências", "arquivos", "agentes", "pesquisas"],
      modes: { always: "Sempre lida", on_task: "Lida por tarefa", on_demand: "Só quando pedem", unreached: "Nenhum agente chega", none: "Sem modo" },
      states: { all: "Tudo", holds: "Vale agora", out: "Não vale mais", conflict: "Em conflito", stale: "Vencido", behind: "Ficou para trás" },
      everyAgent: "Todos os agentes",
      moreFilters: "Mais filtros", showContext: "Mostrar arquivos e agentes",
      parts: { notes: [" anotação", " anotações"], conflicts: [" conflito", " conflitos"], waiting: [" esperando você", " esperando você"], blocking: [" bloqueante", " bloqueantes"] },
      legend: { lead: "Mais perto do centro", leadRest: " = manda mais.", order: "Do centro para fora", each: "Cada fatia é um assunto.",
        size: "Maior: pesa mais", ring: "Contorno: sempre lida", blocking: "Anel vermelho: trava você, decida primeiro", important: "Anel âmbar: importante, espera você",
        conflict: "Linha vermelha: as duas discordam", replaced: "Linha tracejada: substituída", faded: "Apagada: não vale mais", pending: "Espera a sua decisão",
        context: "Arquivos e agentes ficam escondidos até uma pergunta ou um clique precisar deles." },
      inQueue: "Na fila", pairedIn: "na fila com", tree: "Todas as anotações", treeFilter: "Filtrar a lista",
      groups: { rule: "Leis", decision: "Decisões", state: "Estados", memory: "Memórias", reference: "Pesquisas", resolution: "Fila", source: "Arquivos", agent: "Agentes" },
      showMore: function (n) { return "Mostrar mais " + n; },
      weightOf: function (n) { return "peso " + n; },
      whyWeighs: function (n) { return "Por que pesa " + n; },
      quote: "Na fonte", where: "Arquivo", line: "linha", date: "Data", decidedBy: "Quem decidiu", readBy: "Quem lê", subject: "Assunto",
      history: "Linha do tempo", links: "Ligada a", loading: "Carregando o detalhe", noDetail: "Esta exportação não tem detalhe desta anotação.",
      moreLinks: function (n) { return "Mostrar mais " + n; },
      openGroup: function (n) { return "Abrir as " + n + " no mapa"; }, closeGroup: "Fechar o grupo",
      groupOpen: function (n) { return n + " anotações estão no mapa, na borda."; }, groupHint: "Clique para abrir",
      backToQueue: "Voltar para a fila",
      prio: { blocking: "Bloqueante", important: "Importante", can_wait: "Pode esperar" },
      qkind: { conflict: "Conflito", stale_copy: "Cópia velha", superseded_cited: "Substituída, ainda citada", newer_memory: "Memória mais nova", duplicate: "Duplicada", undated: "Sem data" },
      copyCmd: "Copiar comando", copySay: "Copiar frase", copied: "Copiado", queueEmpty: "Nada espera decisão.",
      sayFallback: function (id, p) { return "O Lastro tem uma pendência " + id + ": " + p + ". Diga o que manter."; },
      status: { in_force: "vale", revoked: "revogada", suspended: "suspensa", superseded: "substituída", proposed: "proposta", unknown: "sem situação", open: "aberta" },
      rel: { MENTIONED_IN: "citada em", SUPERSEDES: "substitui", CONFLICTS_WITH: "discorda de", ABOUT: "sobre", LOADS: "carrega", CITES: "cita",
        SUMMARIZED_IN: "resumida em", DERIVES_FROM: "nasceu de", NEXT_READ: "lida depois" },
      relIn: { MENTIONED_IN: "cita", SUPERSEDES: "substituída por", CONFLICTS_WITH: "discorda de", ABOUT: "pendência", LOADS: "carregado por", CITES: "citado por",
        SUMMARIZED_IN: "resume", DERIVES_FROM: "origem de", NEXT_READ: "lida antes" },
      suspect: "talvez discorde de",
      noData: "Os dados do mapa não carregaram (data/skeleton.js). Rode lastro graph de novo para escrever esta pasta.",
      noCanvas: "Este navegador não consegue desenhar o mapa.",
      canvasLabel: function (n) { return "Mapa de " + n + " anotações. Use a busca, as perguntas à esquerda ou a fila para chegar a uma anotação pelo teclado."; },
      none: "nenhum", noMatch: "Nada encontrado", tipOpen: "clique para ver o porquê"
    }
  };

  var PRESET_ICONS = {
    all: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/>',
    holds: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    always: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
    heaviest: '<path d="M12 4v16M6 20h12M5 8h14M5 8l-2.5 6h5zM19 8l-2.5 6h5z"/>',
    conflict: '<path d="M4 8h13l-3-3M20 16H7l3 3"/>',
    behind: '<circle cx="12" cy="12" r="8"/><path d="M12 7.5V12l3 2"/>',
    pending: '<path d="M12 3.5l8.5 8.5-8.5 8.5L3.5 12z"/>'
  };
  var COPY_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/></svg>';

  var doc = document;
  var root = doc.documentElement;
  var LANG = /^pt/i.test(root.lang || "") ? "pt" : "en";
  var T = STRINGS[LANG];
  var FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif';
  var DETAILS = (window.LASTRO_DETAILS = window.LASTRO_DETAILS || {});
  var GROUP_NAME = /^[a-z0-9][a-z0-9-]*$/;

  var FLAG = { always_read: 1, conflict: 2, stale: 4, out_of_force: 8, pending: 16, global: 32, heavy: 64 };
  var CATS = ["rule", "decision", "state", "memory", "reference", "source", "agent", "resolution"];
  var NOTE_CATS = ["rule", "decision", "state", "memory", "reference"];
  var CAT_OF_TYPE = { Rule: "rule", Decision: "decision", State: "state", Memory: "memory", Reference: "reference", Group: "reference",
    Source: "source", Agent: "agent", Resolution: "resolution" };
  var SHAPE_OF_TYPE = { Source: 1, Resolution: 2, Agent: 3, Group: 4 };
  var EDGE_STATE = { normal: 0, conflict: 1, superseded: 2, suspect: 3 };
  var OUT_STATUS = { revoked: 1, superseded: 1, suspended: 1 };
  var PRIO_ORDER = { blocking: 0, important: 1, can_wait: 2 };
  var LEVELS = 11;
  var DIM = 0.09; // what is out of focus falls this far: the eye goes straight to what is lit
  var BAND_PAD = 2;

  // --- depth ---------------------------------------------------------------------
  // A calm field with light gathered at the centre, where the notebook sits as an
  // orb. Communities around it; inside each, the heavy notes lead in size, light and
  // label. Laws are seals (a core inside a fine ring), the rest are points. Files and
  // agents sit back, smaller and hazier. Hubs wear a soft halo (a glow in the dark,
  // a short shadow in the light). Two small sprites per theme do it, one drawImage
  // per visible note; on a slow device or a giant map it falls back to flat.
  var TILT = 1;
  var RING_DEPTH = [1, 1, 1, 1, 1, 0.85, 1, 0.9, 0.7];
  var RING_HAZE = [1, 1, 1, 1, 1, 0.55, 0.85, 0.7, 0.5];
  var ORB = 46; // the notebook's orb, in layout units; the layout keeps 80 free round it for the orb and its name
  var rich = true;

  // --- motion ------------------------------------------------------------------
  // Springs in closed form, so a value is a pure function of the time since its
  // change: nothing drifts, nothing integrates node by node.
  //   fast    k 400, critical: a state change (filter, highlight), 2% in 0.29 s
  //   camera  k 170, d 26 (about critical): the eye travels, 2% in 0.45 s
  //   wheel   k 320, d 30: follows the hand, almost no lag
  //   pop     k 180, d 17: a node arriving, about 8% past its size, then still
  // Order of reading, one thing at a time: the rings bloom from the centre out,
  // then the conflict lines draw, then the names appear. On a click the camera
  // moves first, the links grow out of the note, and each neighbour lights up
  // when its link reaches it.
  var W_FAST = 20;
  var CAM = { focus: [170, 26], wheel: [320, 30] };
  var POP = { w: Math.sqrt(180), z: 17 / (2 * Math.sqrt(180)) };
  var ENTRY = { first: -0.06, ringStep: 0.075, sweep: 0.14, fade: 0.12, edgesAt: 0.78, edgesFor: 0.42, labelsAt: 1.05 };
  function clock() { return performance.now() / 1000; }
  function crit(from, to, tau, w) {
    if (tau <= 0) return from;
    var wt = w * tau;
    return wt > 12 ? to : to + (from - to) * (1 + wt) * Math.exp(-wt);
  }
  function popSpring(tau) {
    if (tau <= 0) return 0;
    if (tau > 0.9) return 1;
    var wd = POP.w * Math.sqrt(1 - POP.z * POP.z);
    return 1 - Math.exp(-POP.z * POP.w * tau) * (Math.cos(wd * tau) + (POP.z * POP.w / wd) * Math.sin(wd * tau));
  }
  function bump(tau) { var wt = 12 * tau; return tau <= 0 || wt > 9 ? 0 : wt * Math.exp(1 - wt); } // peaks at 1 after 83 ms
  function easeOut(p) { p = p < 0 ? 0 : p > 1 ? 1 : p; return 1 - Math.pow(1 - p, 3); }
  function ramp(ts, from, length) { return ts <= from ? 0 : ts >= from + length ? 1 : (ts - from) / length; }

  function $(id) { return doc.getElementById(id); }
  function h(tag, attrs, kids) {
    var el = doc.createElement(tag);
    if (attrs) for (var k in attrs) {
      if (attrs[k] == null || attrs[k] === false) continue;
      if (k === "text") el.textContent = attrs[k];
      else if (k === "html") el.innerHTML = attrs[k]; // constant icon markup only, never data
      else if (k === "on") for (var ev in attrs.on) el.addEventListener(ev, attrs.on[ev]);
      else if (k === "style") el.style.cssText = attrs[k];
      else el.setAttribute(k, attrs[k] === true ? "" : attrs[k]);
    }
    (kids || []).forEach(function (kid) { if (kid != null) el.appendChild(typeof kid === "string" ? doc.createTextNode(kid) : kid); });
    return el;
  }
  function norm(s) { return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""); }
  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
  function announce(text) { var live = $("live"); live.textContent = ""; setTimeout(function () { live.textContent = text; }, 30); }
  function message(text) { var box = $("message"); box.hidden = false; box.replaceChildren(h("p", { text: text })); }

  doc.querySelectorAll("[data-t]").forEach(function (el) {
    var value = T[el.getAttribute("data-t")];
    if (typeof value === "string") el.textContent = value;
  });
  ["btn-theme", "z-in", "z-out", "z-fit", "p-close", "q-close", "btn-side"].forEach(function (id) {
    var label = { "btn-theme": T.theme, "z-in": T.zoomIn, "z-out": T.zoomOut, "z-fit": T.fit, "p-close": T.close, "q-close": T.close, "btn-side": T.filters }[id];
    $(id).setAttribute("title", label);
  });
  $("q").setAttribute("placeholder", T.searchPh);

  // --- theme -----------------------------------------------------------------
  try {
    var saved = window.localStorage && localStorage.getItem("lastro-theme");
    if (saved === "dark" || saved === "light") root.setAttribute("data-theme", saved);
  } catch (e) { /* storage may be off for files */ }

  var G = window.LASTRO_GRAPH;
  var canvas = $("map");
  var ctx = canvas.getContext && canvas.getContext("2d");
  if (!G || !Array.isArray(G.nodes) || !Array.isArray(G.edges)) { message(T.noData); return; }
  if (!ctx) { message(T.noCanvas); return; }

  // --- the model: plain arrays, typed where the drawing loops read them -----
  var nodes = [], edges = [], byId = new Map();
  var N = 0, E = 0;
  var X, Y, R, FL, STY, RING, FADED, VT, VC, ET, EC, HIDE, SX, SY, SR, AL, labelW, labelText;
  // per node, for the springs: where a value started (V0, E0), when (VS, ESS),
  // when the node entered the map (ENT), when it last pulsed (PING), its angle (ANG, 0..1 from the top)
  var V0, VS, E0, ESS, ENT, PING, ANG;
  var animUntil = 0, entranceEnd = 0, edgesIn = { at: 0, len: 0 }, labelsAt = 0, selT = -1, entryT0 = 0;
  var ES, EE, EST, adjStart, adjList;
  // ETY: what an edge is (EDGE_TYPE); EQ: for a pair line, the queue item it comes from.
  // NPR: what a note asks of the person (0 nothing, 1 waits, 2 important, 3 blocking); NPROB: it is in a disagreement
  var ETY, EQ, NPR, NPROB, ALERTS = [], HUB = new Uint8Array(0);
  var EDGE_TYPE = { LOADS: 1, PAIR: 2, CONFLICTS_WITH: 3, SUPERSEDES: 4, ABOUT: 5, MENTIONED_IN: 6 };
  var PRIO_RANK = { can_wait: 1, important: 2, blocking: 3 };
  function isContext(i) { var t = nodes[i].type; return t === "Source" || t === "Agent"; }
  function isQueue(i) { return nodes[i].type === "Resolution"; }
  // the name a person reads: a file without its root folder, its hash or its extension
  function humanLabel(n) {
    var text = String(n.label || n.id);
    if (n.type !== "Source") return text;
    text = text.split(" · ")[0].split("#")[0].replace(/\\/g, "/");
    var name = text.slice(text.lastIndexOf("/") + 1).replace(/\.(md|markdown|txt)$/i, "");
    return name.replace(/[-_]+/g, " ").trim() || text;
  }
  var EDGE_STYLES = 7;
  function edgeStyleOf(e) {
    if (ETY[e] !== 2) return EST[e];
    var rank = EQ[e] >= 0 ? NPR[EQ[e]] : 1;
    return rank >= 3 ? 4 : rank === 2 ? 5 : 6;
  }
  // which lines the question being asked is about; none when nothing is asked
  function edgeMode() {
    if (activePreset === "always") return "loads";
    if (activePreset === "conflict" || activePreset === "pending" || filters.state === "conflict" || filters.pending) return "problems";
    if (activePreset === "behind" || filters.state === "behind" || filters.state === "out") return "behind";
    return "none";
  }
  function edgeInMode(e, mode) {
    var ty = ETY[e];
    return mode === "loads" ? ty === 1 : mode === "problems" ? ty === 2 || ty === 3 : mode === "behind" ? ty === 4 : false;
  }
  var styles = [], styleIndex = new Map();
  var maxSize = 1, grid = new Map(), CELL = 32;
  var ringStats = [], sectors = [], rOuterNotes = 0, rFit = 1;
  var groupNode = new Map(); // group name -> index of the Group node standing for it
  var openGroups = new Set(), mergedGroups = new Set();
  var bySize = null, normLabels = null;

  function catOf(node) {
    if (CATS.indexOf(node.category) >= 0) return node.category;
    return CAT_OF_TYPE[node.type] || "other";
  }

  // A note takes the colour of its community (the five biggest subjects get the
  // five hues, the rest share a quiet slate); its kind shows in its form: a law is
  // a seal, the others are points. Files, agents and the queue keep their own tone.
  var familyOf = {}, FAMILY_SLOTS = ["f-1", "f-2", "f-3", "f-4", "f-5"];
  function assignFamilies(list) {
    var counts = {};
    list.forEach(function (n) { if (NOTE_CATS.indexOf(catOf(n)) >= 0) counts[n.sector] = (counts[n.sector] || 0) + 1; });
    var ranked = Object.keys(counts).filter(function (s) { return s !== "other"; })
      .sort(function (a, b) { return counts[b] - counts[a] || (a < b ? -1 : 1); });
    familyOf = {};
    ranked.forEach(function (s, k) { familyOf[s] = FAMILY_SLOTS[k] || "f-other"; });
  }
  // Hubs: the notes that carry a label card at rest. The heaviest of the whole
  // notebook (about the square root of how many notes there are, 6 to 14) and the
  // heaviest of each community, when it weighs enough to lead it.
  function computeHubs() {
    HUB = new Uint8Array(N);
    var claims = [];
    for (var i = 0; i < N; i++) {
      if (NOTE_CATS.indexOf(catOf(nodes[i])) >= 0 && nodes[i].type !== "Group" && !FADED[i] && !HIDE[i]) claims.push(i);
    }
    claims.sort(function (a, b) { return (nodes[b].weight || 0) - (nodes[a].weight || 0) || (nodes[a].id < nodes[b].id ? -1 : 1); });
    // the heaviest notes, at most two per community so every subject gets its voice,
    // and each community's leader when it weighs enough
    var cap = Math.max(5, Math.min(10, Math.round(Math.sqrt(claims.length) / 1.5))), per = {}, taken = 0;
    claims.forEach(function (c) {
      var s = nodes[c].sector, w = nodes[c].weight || 0;
      if ((per[s] || 0) >= 2) return;
      if (taken < cap || (!per[s] && w >= 7)) { HUB[c] = 1; per[s] = (per[s] || 0) + 1; taken++; }
    });
    bySize = null;
  }
  function colourKey(node) {
    var c = catOf(node);
    return NOTE_CATS.indexOf(c) >= 0 && node.type !== "Group" ? (familyOf[node.sector] || "f-other") : "c-" + c;
  }
  function styleOf(node) {
    var shape = node.type === "Rule" ? 5 : SHAPE_OF_TYPE[node.type] || 0;
    var key = colourKey(node) + "|" + shape;
    if (!styleIndex.has(key)) { styleIndex.set(key, styles.length); styles.push({ key: colourKey(node), shape: shape, color: "#999" }); }
    return styleIndex.get(key);
  }

  function rebuild() {
    var oldVC = VC, oldEC = EC, oldIndex = new Map();
    for (var o = 0; o < N; o++) oldIndex.set(nodes[o].id, o);
    N = nodes.length; E = edges.length;
    X = new Float32Array(N); Y = new Float32Array(N); R = new Float32Array(N); FL = new Uint8Array(N); STY = new Uint8Array(N);
    RING = new Uint8Array(N); FADED = new Uint8Array(N); VT = new Float32Array(N); VC = new Float32Array(N); ET = new Float32Array(N);
    EC = new Float32Array(N); HIDE = new Uint8Array(N); SX = new Float32Array(N); SY = new Float32Array(N); SR = new Float32Array(N);
    AL = new Float32Array(N); labelW = new Float32Array(N); labelText = new Array(N);
    V0 = new Float32Array(N); VS = new Float64Array(N); E0 = new Float32Array(N); ESS = new Float64Array(N);
    ENT = new Float64Array(N).fill(-1); PING = new Float64Array(N).fill(-1); ANG = new Float32Array(N);
    byId.clear(); groupNode.clear(); grid.clear(); maxSize = 1;
    for (var i = 0; i < N; i++) {
      var n = nodes[i];
      byId.set(n.id, i);
      X[i] = n.x; Y[i] = n.y; R[i] = Math.max(1, n.size); RING[i] = n.ring;
      var f = 0;
      (n.flags || []).forEach(function (name) { f |= FLAG[name] || 0; });
      FL[i] = f;
      STY[i] = styleOf(n);
      FADED[i] = (f & (FLAG.out_of_force | FLAG.stale)) || OUT_STATUS[n.status] ? 1 : 0;
      if (n.type === "Group") groupNode.set(n.group, i);
      if (R[i] > maxSize) maxSize = R[i];
      var prev = oldIndex.has(n.id) ? oldIndex.get(n.id) : -1;
      VC[i] = VT[i] = V0[i] = prev >= 0 ? oldVC[prev] : (oldVC ? 0 : 1);
      EC[i] = ET[i] = E0[i] = prev >= 0 ? oldEC[prev] : 1;
      var turn = Math.atan2(X[i], -Y[i]) / (Math.PI * 2);
      ANG[i] = turn < 0 ? turn + 1 : turn;
      labelW[i] = -1;
      var text = humanLabel(n);
      labelText[i] = text.length > 36 ? text.slice(0, 34).trim() + "…" : text;
    }
    for (i = 0; i < N; i++) {
      var g = nodes[i].group;
      HIDE[i] = groupNode.has(g) && nodes[i].type !== "Group" && !openGroups.has(g) ? 1 : 0;
    }
    ES = new Int32Array(E); EE = new Int32Array(E); EST = new Uint8Array(E); ETY = new Uint8Array(E); EQ = new Int32Array(E).fill(-1);
    NPR = new Uint8Array(N); NPROB = new Uint8Array(N);
    var degree = new Int32Array(N + 1), kept = 0;
    for (var e = 0; e < E; e++) {
      var s = byId.get(edges[e].source), t = byId.get(edges[e].target);
      if (s === undefined || t === undefined) { ES[e] = -1; continue; }
      ES[e] = s; EE[e] = t; EST[e] = EDGE_STATE[edges[e].state] || 0;
      ETY[e] = EDGE_TYPE[edges[e].type] || 0;
      if (edges[e].queue && byId.has(edges[e].queue)) EQ[e] = byId.get(edges[e].queue);
      degree[s]++; degree[t]++; kept++;
    }
    for (i = 0; i < N; i++) if (FL[i] & FLAG.pending) NPR[i] = 1; // waits; its priority comes with the queue's detail
    adjStart = new Int32Array(N + 1);
    for (i = 0; i < N; i++) adjStart[i + 1] = adjStart[i] + degree[i];
    adjList = new Int32Array(adjStart[N]);
    var fill = adjStart.slice(0, N);
    for (e = 0; e < E; e++) {
      if (ES[e] < 0) continue;
      adjList[fill[ES[e]]++] = e;
      adjList[fill[EE[e]]++] = e;
    }
    CELL = Math.max(24, maxSize * 2);
    for (i = 0; i < N; i++) {
      var key = Math.floor(X[i] / CELL) * 65536 + Math.floor(Y[i] / CELL);
      var cell = grid.get(key);
      if (cell) cell.push(i); else grid.set(key, [i]);
    }
    bySize = null; normLabels = null;
    measureRings();
    readColors();
  }

  // The frame of the map is what is on it (the orb, the notes; files and agents
  // only when shown, the queue never), and each community's centre and reach, for
  // its name. "See everything" fills about 84% of the free area with that frame.
  var box = { x0: -ORB, y0: -ORB, x1: ORB, y1: ORB * 1.7 };
  function measureRings() {
    ringStats = [];
    var sec = new Map();
    rOuterNotes = ORB; rFit = ORB;
    box = { x0: -ORB, y0: -ORB, x1: ORB, y1: ORB * 1.7 };
    for (var i = 0; i < N; i++) {
      if (HIDE[i] || isQueue(i) || (isContext(i) && !filters.context)) continue;
      var r = R[i];
      box.x0 = Math.min(box.x0, X[i] - r); box.x1 = Math.max(box.x1, X[i] + r);
      box.y0 = Math.min(box.y0, Y[i] - r); box.y1 = Math.max(box.y1, Y[i] + r);
      rFit = Math.max(rFit, Math.hypot(X[i], Y[i]) + r);
      if (nodes[i].type === "Agent") continue;
      var s = sec.get(nodes[i].sector) || { name: nodes[i].sector, sx: 0, sy: 0, n: 0, members: [] };
      s.sx += X[i]; s.sy += Y[i]; s.n++; s.members.push(i);
      sec.set(s.name, s);
    }
    rOuterNotes = rFit;
    sectors = Array.from(sec.values()).map(function (s) {
      var x = s.sx / s.n, y = s.sy / s.n, reach = 0;
      s.members.forEach(function (i) { reach = Math.max(reach, Math.hypot(X[i] - x, Y[i] - y) + R[i]); });
      return { name: s.name, x: x, y: y, r: reach, n: s.n, members: s.members };
    });
  }

  function readColors() {
    var cs = getComputedStyle(root);
    var get = function (name) { return cs.getPropertyValue(name).trim() || "#888"; };
    styles.forEach(function (s) { s.color = get("--" + s.key); });
    colors = {
      surface: get("--surface"), band: get("--band"), bandLit: get("--band-lit"), line: get("--line"), ink: get("--ink"),
      ink2: get("--ink-2"), ink3: get("--ink-3"), edge: get("--edge"), conflict: get("--c-conflict"), pending: get("--c-resolution"),
      reference: get("--c-reference"), pool: get("--light-pool"), vignette: get("--vignette"), page: get("--page"),
      particle: get("--particle"), orbCore: get("--orb-core"), orbRim: get("--orb-rim"), panel: get("--panel-solid"), card: get("--card"), cardLine: get("--card-line")
    };
    famColour = {};
    FAMILY_SLOTS.concat(["f-other"]).forEach(function (key) { famColour[key] = get("--" + key); });
    stage = null; // the still background is redrawn for the new theme
    dark = cs.getPropertyValue("color-scheme").trim() === "dark";
    makeSprites();
  }
  var colors = {}, dark = false, sprites = {}, famColour = {};

  // Two small pictures drawn once per theme and stamped under and over each note:
  // a soft contact shadow (the light comes from above, so it falls just below) and
  // the volume of a sphere lit from the upper left. Light sits in the scene, never
  // as a glow on the interface.
  function makeSprites() {
    var size = 64, half = size / 2;
    var shadow = doc.createElement("canvas"); shadow.width = shadow.height = size;
    var g = shadow.getContext("2d");
    var sh = g.createRadialGradient(half, half, 0, half, half, half);
    sh.addColorStop(0, dark ? "rgba(0,0,0,0.55)" : "rgba(40,36,30,0.22)");
    sh.addColorStop(0.55, dark ? "rgba(0,0,0,0.22)" : "rgba(40,36,30,0.08)");
    sh.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = sh; g.fillRect(0, 0, size, size);
    var ball = doc.createElement("canvas"); ball.width = ball.height = size;
    g = ball.getContext("2d");
    g.beginPath(); g.arc(half, half, half, 0, Math.PI * 2); g.clip();
    var lit = g.createRadialGradient(half * 0.62, half * 0.55, 0, half * 0.62, half * 0.55, half * 0.9);
    lit.addColorStop(0, dark ? "rgba(255,255,255,0.34)" : "rgba(255,255,255,0.42)");
    lit.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = lit; g.fillRect(0, 0, size, size);
    var rim = g.createRadialGradient(half, half, half * 0.55, half, half, half);
    rim.addColorStop(0, "rgba(0,0,0,0)");
    rim.addColorStop(1, dark ? "rgba(0,0,0,0.32)" : "rgba(20,16,40,0.2)");
    g.fillStyle = rim; g.fillRect(0, 0, size, size);
    var glow = doc.createElement("canvas"); glow.width = glow.height = size;
    g = glow.getContext("2d");
    var gl = g.createRadialGradient(half, half, 0, half, half, half);
    gl.addColorStop(0, "rgba(255,255,255,0.55)"); gl.addColorStop(0.35, "rgba(255,255,255,0.18)"); gl.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = gl; g.fillRect(0, 0, size, size);
    sprites = { shadow: shadow, ball: ball, glow: glow };
  }

  // the stage: a deep field (navy at night, warm paper by day), a soft pool of light
  // around the orb, a dust of faint particles and a vignette. The still part is drawn
  // once per size and theme into its own canvas, so a frame only stamps it.
  var stage = null, stageKey = "";
  function stagePlate() {
    var key = W + "x" + H + ":" + DPR + ":" + dark + ":" + rich;
    if (stage && stageKey === key) return stage;
    stageKey = key;
    stage = doc.createElement("canvas");
    stage.width = Math.max(1, Math.round(W * DPR)); stage.height = Math.max(1, Math.round(H * DPR));
    var g = stage.getContext("2d");
    g.setTransform(DPR, 0, 0, DPR, 0, 0);
    var field = g.createLinearGradient(0, 0, 0, H);
    field.addColorStop(0, colors.surface); field.addColorStop(1, colors.page);
    g.fillStyle = field; g.fillRect(0, 0, W, H);
    if (rich) {
      // particles at fixed pseudo-random places: the same every time, never moving
      var seed = 7, rnd = function () { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
      var count = Math.round(W * H / 5200);
      g.fillStyle = colors.particle;
      for (var p = 0; p < count; p++) {
        var x = rnd() * W, y = rnd() * H, r = rnd() < 0.85 ? 0.6 : 1.1;
        g.globalAlpha = 0.25 + rnd() * 0.75;
        g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fill();
      }
      g.globalAlpha = 1;
      var edge = g.createRadialGradient(W / 2, H / 2, Math.min(W, H) * 0.42, W / 2, H / 2, Math.hypot(W, H) * 0.62);
      edge.addColorStop(0, "rgba(0,0,0,0)"); edge.addColorStop(1, colors.vignette);
      g.fillStyle = edge; g.fillRect(0, 0, W, H);
    }
    return stage;
  }
  var pools = null, poolsKey = "";
  function poolPlate() {
    var key = dark + ":" + sectors.length + ":" + box.x0 + ":" + box.y1;
    if (pools && poolsKey === key) return pools;
    poolsKey = key;
    var x0 = box.x0 - 40, y0 = box.y0 - 40, w = box.x1 - box.x0 + 80, h = box.y1 - box.y0 + 80;
    var scale = Math.min(1, 900 / Math.max(w, h));
    var canvas = doc.createElement("canvas");
    canvas.width = Math.max(1, Math.round(w * scale)); canvas.height = Math.max(1, Math.round(h * scale));
    var g = canvas.getContext("2d");
    sectors.forEach(function (s) {
      if (s.n < 3 || s.name === "agents") return;
      var key2 = familyOf[s.name] || "f-other";
      if (!dark && key2 === "f-other") return; // by day a grey pool reads as a stain
      var sx = (s.x - x0) * scale, sy = (s.y - y0) * scale, sr = (s.r + 14) * scale;
      var halo = g.createRadialGradient(sx, sy, 0, sx, sy, sr);
      halo.addColorStop(0, famColour[key2]); halo.addColorStop(1, "rgba(0,0,0,0)");
      g.globalAlpha = dark ? 0.1 : 0.05;
      g.fillStyle = halo;
      g.beginPath(); g.arc(sx, sy, sr, 0, Math.PI * 2); g.fill();
    });
    pools = { canvas: canvas, x0: x0, y0: y0, w: w, h: h };
    return pools;
  }
  // the notebook, at the centre: a lit orb with a fine ring and a dotted orbit, its
  // name under it. It is the anchor of the composition and the way back ("see all").
  function drawOrb(cx, cy, k, ts, entering, focusing) {
    var born = entering ? popSpring(ts - (entryT0 - 0.05)) : 1;
    if (born <= 0) return;
    var core = ORB * 0.4 * k * born, ring = ORB * 0.6 * k * born, orbit = ORB * 0.86 * k * born;
    ctx.globalAlpha = focusing ? 0.35 : 1;
    var halo = ctx.createRadialGradient(cx, cy, core * 0.5, cx, cy, ORB * 1.9 * k);
    halo.addColorStop(0, colors.orbRim); halo.addColorStop(1, "rgba(0,0,0,0)");
    ctx.globalAlpha *= dark ? 0.32 : 0.22;
    ctx.fillStyle = halo;
    ctx.beginPath(); ctx.arc(cx, cy, ORB * 1.9 * k, 0, Math.PI * 2); ctx.fill();
    ctx.globalAlpha = focusing ? 0.35 : 1;
    var body = ctx.createRadialGradient(cx - core * 0.35, cy - core * 0.4, core * 0.1, cx, cy, core);
    body.addColorStop(0, colors.orbCore); body.addColorStop(1, colors.orbRim);
    ctx.fillStyle = body;
    ctx.beginPath(); ctx.arc(cx, cy, core, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = colors.orbRim; ctx.lineWidth = 1.2;
    ctx.beginPath(); ctx.arc(cx, cy, ring, 0, Math.PI * 2); ctx.stroke();
    ctx.globalAlpha *= 0.7; ctx.lineWidth = 1.6; ctx.setLineDash([1.2, 5.5]); ctx.lineCap = "round";
    ctx.beginPath(); ctx.arc(cx, cy, orbit, 0, Math.PI * 2); ctx.stroke();
    ctx.setLineDash([]);
    ctx.globalAlpha = (focusing ? 0.35 : 1) * (entering ? ramp(ts, entryT0 + 0.3, 0.4) : 1);
    if (core > 6) {
      var y = cy + orbit + 15;
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.font = "650 13.5px " + FONT; ctx.fillStyle = colors.ink;
      ctx.fillText(G.notebook, cx, y);
      ctx.font = "11.5px " + FONT; ctx.fillStyle = colors.ink2;
      var sub = T.notes(noteCount());
      ctx.fillText(sub, cx, y + 16);
      var w = Math.max(ctx.measureText(sub).width, 80);
      ringBoxes.push(cx - w / 2 - 6, y - 10, w + 12, 36);
    }
    ctx.globalAlpha = 1;
  }
  function paintBackground(cx, cy, k) {
    ctx.drawImage(stagePlate(), 0, 0, W, H);
    var reach = Math.max(160, rFit * k * (dark ? 1.1 : 1.5));
    var pool = ctx.createRadialGradient(cx, cy, 0, cx, cy, reach);
    pool.addColorStop(0, colors.pool);
    pool.addColorStop(1, "rgba(0,0,0,0)");
    ctx.globalAlpha = dark ? 0.75 : 0.5;
    ctx.fillStyle = pool;
    ctx.fillRect(0, 0, W, H);
    ctx.globalAlpha = 1;
  }

  // --- camera ----------------------------------------------------------------
  var W = 0, H = 0, DPR = 1;
  var cam = { x: 0, y: 0, k: 1 }, tgt = { x: 0, y: 0, k: 1 };
  var userMoved = false;

  var camV = { x: 0, y: 0, z: 0 }, camSpring = CAM.focus;
  function fitK() {
    var bw = Math.max(1, box.x1 - box.x0), bh = Math.max(1, box.y1 - box.y0);
    var freeW = W - (panelOpen() && W > 760 ? Math.min(420, W * 0.45) : 0);
    var freeH = H - sheetH(); // on a phone, the part above the bottom sheet
    return Math.max(0.02, Math.min(freeW * 0.84 / bw, freeH * 0.84 / bh));
  }
  function insetX() { return panelOpen() && W > 760 ? Math.min(420, W * 0.45) / 2 : 0; }
  // on a phone the panel is a sheet from the bottom: aim at the part of the map above it
  function sheetH() {
    // its content arrives after the camera sets off, so count on its full height (64vh in the CSS)
    return W > 760 || !panelOpen() ? 0 : H * 0.64 + 8;
  }
  // the map sits a little above the middle: the optical centre, not the geometric one
  function opticalY(k) { return H * 0.025 / (k * TILT); }
  function fit(instant) {
    tgt.k = fitK(); tgt.x = (box.x0 + box.x1) / 2 + insetX() / tgt.k; tgt.y = (box.y0 + box.y1) / 2 + opticalY(tgt.k) + sheetH() / 2 / tgt.k;
    camSpring = CAM.focus;
    if (instant) { cam.x = tgt.x; cam.y = tgt.y; cam.k = tgt.k; camV.x = camV.y = camV.z = 0; }
    kick();
  }
  function zoomAt(sx, sy, factor) {
    var base = fitK();
    var k = clamp(tgt.k * factor, base * 0.5, base * 60);
    var wx = (sx - W / 2) / tgt.k + tgt.x, wy = (sy - H / 2) / (tgt.k * TILT) + tgt.y;
    tgt.k = k; tgt.x = wx - (sx - W / 2) / k; tgt.y = wy - (sy - H / 2) / (k * TILT);
    camSpring = CAM.wheel;
    userMoved = true;
    kick();
  }
  function focusNode(i, minK) {
    var k = Math.max(tgt.k, minK || fitK() * 1.8);
    tgt.k = Math.min(k, fitK() * 60);
    tgt.x = X[i] + insetX() / tgt.k; tgt.y = Y[i] + sheetH() / 2 / (tgt.k * TILT);
    camSpring = CAM.focus;
    userMoved = true;
    kick();
  }
  function holdCamera() { tgt.x = cam.x; tgt.y = cam.y; tgt.k = cam.k; camV.x = camV.y = camV.z = 0; }
  // a damped spring on x, y and the log of the zoom, in small fixed steps
  function stepCamera(dt) {
    var k = camSpring[0], d = camSpring[1], steps = Math.ceil(dt / 8), h = dt / 1000 / steps;
    var z = Math.log(cam.k), tz = Math.log(tgt.k);
    for (var s = 0; s < steps; s++) {
      camV.x += (-k * (cam.x - tgt.x) - d * camV.x) * h; cam.x += camV.x * h;
      camV.y += (-k * (cam.y - tgt.y) - d * camV.y) * h; cam.y += camV.y * h;
      camV.z += (-k * (z - tz) - d * camV.z) * h; z += camV.z * h;
    }
    cam.k = Math.exp(z);
    var px = Math.abs(tgt.x - cam.x) * cam.k + Math.abs(tgt.y - cam.y) * cam.k + Math.abs(tz - z) * 400;
    var speed = (Math.abs(camV.x) + Math.abs(camV.y)) * cam.k + Math.abs(camV.z) * 400;
    if (px < 0.08 && speed < 0.5) { cam.x = tgt.x; cam.y = tgt.y; cam.k = tgt.k; camV.x = camV.y = camV.z = 0; return false; }
    return true;
  }

  // what the filters and the focus ask for, as springs from the moment of the change
  function updateValues(ts) {
    for (var i = 0; i < N; i++) {
      VC[i] = crit(V0[i], VT[i], ts - VS[i], W_FAST);
      EC[i] = crit(E0[i], ET[i], ts - ESS[i], W_FAST);
    }
  }
  function schedule(until) { if (until > animUntil) animUntil = until; }

  var raf = 0, lastT = 0, baseDirty = true, pulse = { i: -1, t: 0 }, frameMax = 0, entranceReported = false;
  function kick() { baseDirty = true; if (!raf) raf = requestAnimationFrame(frame); }
  function kickOverlay() { if (!raf) raf = requestAnimationFrame(frame); }
  function frame() {
    raf = 0;
    // one clock for everything: the springs were started with performance.now(),
    // and some browsers (headless ones with virtual time) stamp frames on another base
    var now = performance.now();
    var dt = lastT ? Math.min(1000, now - lastT) : 16; // the springs take the real time that passed, in 8 ms steps
    lastT = now;
    var ts = now / 1000;
    var moving = stepCamera(dt);
    var drifting = stepParallax(dt);
    var animating = ts < animUntil;
    if (moving || drifting || animating || baseDirty) {
      var t0 = performance.now();
      if (animating || baseDirty) updateValues(ts);
      draw(now);
      baseDirty = false;
      var spent = performance.now() - t0;
      frameMax = Math.max(frameMax, spent);
      // a device that cannot hold the opening at 40 frames a second gets the flat map
      if (rich && !entranceReported && spent > 24 && ts > entryT0 + 0.15 && ++slowFrames >= 3) {
        rich = false; root.setAttribute("data-quality", "flat");
      }
    }
    drawOverlay(now);
    if (!entranceReported && ts > entranceEnd) {
      entranceReported = true;
      root.setAttribute("data-entrance-done-ms", String(Math.round(performance.now())));
      root.setAttribute("data-frame-max-ms", frameMax.toFixed(1));
    }
    // the top layer keeps breathing (the note in focus, the alerts): one circle each per frame
    if (moving || drifting || animating || selected >= 0 || hoverI >= 0 || alertsOnScreen || !entranceReported) kick2(); else lastT = 0;
  }
  var slowFrames = 0, alertsOnScreen = 0;
  // parallax: while the hand drags, far rings trail a few pixels behind, then settle back
  var para = { x: 0, y: 0, tx: 0, ty: 0 };
  function stepParallax(dt) {
    var a = 1 - Math.exp(-dt / 90), decay = Math.exp(-dt / 140);
    para.tx *= decay; para.ty *= decay;
    para.x += (para.tx - para.x) * a; para.y += (para.ty - para.y) * a;
    if (Math.abs(para.x) + Math.abs(para.y) + Math.abs(para.tx) + Math.abs(para.ty) < 0.05) { para.x = para.y = para.tx = para.ty = 0; return false; }
    return true;
  }
  function kick2() { if (!raf) raf = requestAnimationFrame(frame); }

  var overlay = $("overlay"), octx = overlay.getContext("2d");
  function resize() {
    var rect = canvas.getBoundingClientRect();
    if (rect.width === W && rect.height === H) return;
    DPR = Math.min(window.devicePixelRatio || 1, 2);
    W = Math.max(1, rect.width); H = Math.max(1, rect.height);
    canvas.width = overlay.width = Math.round(W * DPR); canvas.height = overlay.height = Math.round(H * DPR);
    if (!userMoved) fit(true);
    kick();
  }

  // --- drawing ---------------------------------------------------------------
  var nodeOrder, nodeBucket, edgeOrder, edgeBucket, drawnCount = 0;
  function ensureScratch() {
    if (!nodeOrder || nodeOrder.length !== N) { nodeOrder = new Int32Array(N); nodeBucket = new Int32Array(N); }
    if (!edgeOrder || edgeOrder.length !== E) { edgeOrder = new Int32Array(E); edgeBucket = new Int32Array(E); }
  }

  // edges are gentle curves: a quadratic whose control point sits off the middle by
  // 16% of the length, always to the same side, so parallel links fan instead of stacking.
  // `t` below 1 draws only the first part (the link growing out of its note).
  function bend(ax, ay, bx, by) {
    var dx = bx - ax, dy = by - ay;
    return [(ax + bx) / 2 - dy * 0.16, (ay + by) / 2 + dx * 0.16];
  }
  function curveTo(ax, ay, bx, by, t) {
    var c = bend(ax, ay, bx, by);
    if (t >= 1) { ctx.quadraticCurveTo(c[0], c[1], bx, by); return; }
    var q0x = ax + (c[0] - ax) * t, q0y = ay + (c[1] - ay) * t;
    var q1x = c[0] + (bx - c[0]) * t, q1y = c[1] + (by - c[1]) * t;
    ctx.quadraticCurveTo(q0x, q0y, q0x + (q1x - q0x) * t, q0y + (q1y - q0y) * t);
  }
  function curvePoint(ax, ay, bx, by, t) {
    var c = bend(ax, ay, bx, by), u = 1 - t;
    return [u * u * ax + 2 * u * t * c[0] + t * t * bx, u * u * ay + 2 * u * t * c[1] + t * t * by];
  }
  function round(i) { var s = styles[STY[i]].shape; return s === 0 || s === 5; }
  function edgeTone(i) { return styles[STY[i]] ? styles[STY[i]].color : colors.edge; }

  function shapePath(shape, x, y, r) {
    if (r < 1.2) { ctx.rect(x - 1, y - 1, 2, 2); return; }
    if (shape === 1) { var q = r * 0.86; ctx.rect(x - q, y - q, q * 2, q * 2); }
    else if (shape === 2) { var d = r * 1.18; ctx.moveTo(x, y - d); ctx.lineTo(x + d, y); ctx.lineTo(x, y + d); ctx.lineTo(x - d, y); ctx.closePath(); }
    else if (shape === 5) { var c5 = r * 0.6; ctx.moveTo(x + c5, y); ctx.arc(x, y, c5, 0, Math.PI * 2); } // a law: the core of its seal
    else if (shape === 3) { var s = r * 0.9; if (ctx.roundRect) ctx.roundRect(x - s, y - s, s * 2, s * 2, s * 0.32); else ctx.rect(x - s, y - s, s * 2, s * 2); }
    else { ctx.moveTo(x + r, y); ctx.arc(x, y, r, 0, Math.PI * 2); }
  }

  function focusActive() { return selected >= 0 || hoverI >= 0 || searchSet !== null; }
  // the note in focus: the one clicked, else the one under the pointer
  function focusIndex() { return selected >= 0 ? selected : hoverI; }

  function draw(now) {
    ensureScratch();
    var k = cam.k, ky = k * TILT, cx = W / 2 - cam.x * k, cy = H / 2 - cam.y * ky;
    var ts = now / 1000, entering = ts < entranceEnd;
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    paintBackground(cx, cy, k);

    // where each note lands on the screen: the disc's tilt, its depth (outer rings
    // sit back a touch) and, while the hand drags, a parallax that lets the far
    // rings trail behind the near ones
    var px = para.x, py = para.y;
    for (var i = 0; i < N; i++) {
      var lag = Math.min(1.4, Math.hypot(X[i], Y[i]) / Math.max(1, rFit)) * 0.9; // the farther from the orb, the more it trails
      SX[i] = cx + X[i] * k + px * lag;
      SY[i] = cy + Y[i] * ky + py * lag;
    }

    // each community sits on a faint pool of its own colour: a shape, not a grid.
    // The pools are painted once (per theme and filter) into a canvas in map units and
    // only stamped here, so moving the camera costs one drawImage
    var focusing = focusActive();
    if (rich) {
      var plate = poolPlate();
      if (plate) {
        ctx.globalAlpha = (entering ? ramp(ts, entryT0 + 0.25, 0.6) : 1) * (focusing ? 0.4 : 1);
        ctx.drawImage(plate.canvas, cx + plate.x0 * k, cy + plate.y0 * ky, plate.w * k, plate.h * ky);
        ctx.globalAlpha = 1;
      }
    }
    ringBoxes.length = 0;
    drawOrb(cx, cy, k, ts, entering, focusing);

    // edges, in buckets of state and opacity; drawn only for the question asked
    var focus = focusActive(), showAll = filters.allLinks, FI = focusIndex();
    var drawIn = ts < edgesIn.at + edgesIn.len ? easeOut(ramp(ts, edgesIn.at, edgesIn.len)) : 1;
    var NS = EDGE_STYLES, counts = new Int32Array(NS * 6), mode = edgeMode();
    for (var e = 0; e < E; e++) {
      edgeBucket[e] = -1;
      var s = ES[e];
      if (s < 0 || drawIn <= 0) continue;
      var t = EE[e], state = edgeStyleOf(e);
      // calm by default: a line is drawn only when the question asked is about it
      if (!showAll && !edgeInMode(e, mode)) continue;
      if (s === FI || t === FI) continue; // drawn on their own, growing out of the note in focus
      var vis = Math.min(VC[s], VC[t]);
      if (vis < 0.02) continue;
      var emph = focus ? DIM + (1 - DIM) * Math.min(EC[s], EC[t]) : 1;
      var level = Math.round(vis * emph * 5);
      if (!level) continue;
      var x1 = SX[s], y1 = SY[s], x2 = SX[t], y2 = SY[t];
      if ((x1 < 0 && x2 < 0) || (x1 > W && x2 > W) || (y1 < 0 && y2 < 0) || (y1 > H && y2 > H)) continue;
      edgeBucket[e] = state * 6 + level;
      counts[state * 6 + level]++;
    }
    var starts = new Int32Array(NS * 6), acc = 0;
    for (var b = 0; b < NS * 6; b++) { starts[b] = acc; acc += counts[b]; }
    var put = starts.slice();
    for (e = 0; e < E; e++) if (edgeBucket[e] >= 0) edgeOrder[put[edgeBucket[e]]++] = e;
    var edgeStyle = [
      [colors.edge, 1, null, 0.4],                // a plain link
      [colors.conflict, 2.2, null, 0.95],         // two notes that disagree
      [colors.ink2, 1.5, [5, 4], 0.85],           // replaced
      [colors.pending, 1.4, [1.5, 3.5], 0.9],     // may be a problem
      [colors.conflict, 2.2, null, 0.95],         // a queue pair that blocks
      [colors.pending, 2, null, 0.95],            // a queue pair that matters
      [colors.ink2, 1.2, [3, 3], 0.7]             // a queue pair that can wait
    ];
    ctx.lineCap = "round";
    for (b = 0; b < NS * 6; b++) {
      if (!counts[b]) continue;
      var es = edgeStyle[Math.floor(b / 6)];
      ctx.strokeStyle = es[0]; ctx.lineWidth = es[1]; ctx.setLineDash(es[2] || []);
      ctx.globalAlpha = es[3] * (b % 6) / 5;
      ctx.beginPath();
      for (var j = starts[b], end = starts[b] + counts[b]; j < end; j++) {
        e = edgeOrder[j];
        var ax = SX[ES[e]], ay = SY[ES[e]];
        ctx.moveTo(ax, ay);
        curveTo(ax, ay, SX[EE[e]], SY[EE[e]], drawIn);
      }
      ctx.stroke();
    }
    ctx.setLineDash([]);
    // the links of the note in focus (clicked, or under the pointer) grow out of it, one after the other
    if (FI >= 0) {
      var sxs = SX[FI], sys = SY[FI];
      for (j = adjStart[FI]; j < adjStart[FI + 1]; j++) {
        e = adjList[j];
        var other = ES[e] === FI ? EE[e] : ES[e];
        if (VC[other] < 0.3) continue;
        var grown = easeOut(ramp(ts, linkStart(j - adjStart[FI]), 0.26));
        if (grown <= 0) continue;
        var si = edgeStyleOf(e), es2 = edgeStyle[si], tone = si === 0 ? edgeTone(other) : es2[0];
        var lit = 0.95 * Math.min(VC[FI], VC[other]);
        // a luminous line: a wide faint stroke under a fine bright one, curving gently
        ctx.strokeStyle = tone; ctx.setLineDash(es2[2] || []);
        ctx.lineWidth = es2[1] + 4; ctx.globalAlpha = lit * (dark ? 0.16 : 0.1);
        ctx.beginPath(); ctx.moveTo(sxs, sys); curveTo(sxs, sys, SX[other], SY[other], grown); ctx.stroke();
        ctx.lineWidth = es2[1] + 0.3; ctx.globalAlpha = lit;
        ctx.beginPath(); ctx.moveTo(sxs, sys); curveTo(sxs, sys, SX[other], SY[other], grown); ctx.stroke();
      }
      ctx.setLineDash([]);
    }

    // nodes, in buckets of style and opacity
    var S = styles.length, ncounts = new Int32Array(S * LEVELS);
    var pinging = ts < pingUntil;
    for (i = 0; i < N; i++) {
      nodeBucket[i] = -1; AL[i] = 0;
      var v = VC[i];
      if (v < 0.01) continue;
      var grow = 1;
      var arrive = 1, ring = RING[i];
      if (entering && ENT[i] >= 0) {
        var age = ts - ENT[i];
        if (age <= 0) continue;
        grow = popSpring(age); arrive = age < ENTRY.fade ? age / ENTRY.fade : 1;
      }
      if (pinging && PING[i] >= 0) grow *= 1 + 0.32 * bump(ts - PING[i]);
      // depth of field: what is out of focus steps back, a little smaller and fainter
      var depth = RING_DEPTH[ring] || 0.7, haze = RING_HAZE[ring] || 0.5;
      if (focus) { var f = EC[i]; depth *= 0.86 + 0.14 * f; haze = haze + (1 - haze) * f; }
      var sx = SX[i], sy = SY[i], sr = Math.max(R[i] * k * depth, 1.6) * grow;
      SR[i] = sr;
      if (sr < 0.3 || sx + sr < -4 || sx - sr > W + 4 || sy + sr < -4 || sy - sr > H + 4) continue;
      var alpha = v * arrive * haze * (FADED[i] ? (i === FI ? 0.7 : 0.3) : 1) * (focus ? DIM + (1 - DIM) * EC[i] : 1);
      var lv = Math.round(alpha * 10);
      AL[i] = alpha;
      if (!lv) continue;
      nodeBucket[i] = STY[i] * LEVELS + lv;
      ncounts[nodeBucket[i]]++;
    }
    var nstarts = new Int32Array(S * LEVELS);
    acc = 0;
    for (b = 0; b < S * LEVELS; b++) { nstarts[b] = acc; acc += ncounts[b]; }
    var nput = nstarts.slice();
    for (i = 0; i < N; i++) if (nodeBucket[i] >= 0) nodeOrder[nput[nodeBucket[i]]++] = i;
    drawnCount = acc;
    // light: the hubs (and, in focus, the note and its neighbours) wear a soft halo of
    // their own colour; at night it glows, by day it is a faint warm shade
    var haloOn = function (i) { return HUB[i] ? !focus || EC[i] > 0.5 : focus && EC[i] > 0.6 && FI >= 0; };
    for (j = 0; j < acc; j++) {
      i = nodeOrder[j];
      if (AL[i] < 0.3 || !haloOn(i)) continue;
      var hr = SR[i] * (i === FI ? 4 : 3.1);
      var hg = ctx.createRadialGradient(SX[i], SY[i], SR[i] * 0.4, SX[i], SY[i], hr);
      hg.addColorStop(0, styles[STY[i]].color); hg.addColorStop(1, "rgba(0,0,0,0)");
      ctx.globalAlpha = AL[i] * (dark ? 0.42 : 0.2);
      ctx.fillStyle = hg;
      ctx.beginPath(); ctx.arc(SX[i], SY[i], hr, 0, Math.PI * 2); ctx.fill();
    }
    // a short contact shadow under each round note that is big enough to have one
    if (rich) {
      for (j = 0; j < acc; j++) {
        i = nodeOrder[j];
        var rr = SR[i];
        if (rr < 3 || AL[i] < 0.35 || !round(i)) continue;
        ctx.globalAlpha = AL[i];
        ctx.drawImage(sprites.shadow, SX[i] - rr * 1.25, SY[i] - rr * 0.95 + rr * 0.45, rr * 2.5, rr * 2.3);
      }
    }
    for (b = 0; b < S * LEVELS; b++) {
      if (!ncounts[b]) continue;
      var style = styles[Math.floor(b / LEVELS)];
      ctx.fillStyle = style.color; ctx.globalAlpha = (b % LEVELS) / 10;
      ctx.beginPath();
      for (j = nstarts[b], end = nstarts[b] + ncounts[b]; j < end; j++) {
        i = nodeOrder[j];
        shapePath(style.shape, SX[i], SY[i], SR[i]);
      }
      ctx.fill();
    }
    // the ring of each law's seal, in its colour: one stroke per colour and opacity
    for (b = 0; b < S * LEVELS; b++) {
      if (!ncounts[b] || styles[Math.floor(b / LEVELS)].shape !== 5) continue;
      ctx.strokeStyle = styles[Math.floor(b / LEVELS)].color; ctx.globalAlpha = Math.min(1, (b % LEVELS) / 10 * 1.1);
      ctx.lineWidth = Math.max(1, k * 1.1);
      ctx.beginPath();
      for (j = nstarts[b], end = nstarts[b] + ncounts[b]; j < end; j++) {
        i = nodeOrder[j];
        if (SR[i] < 2.4) continue;
        ctx.moveTo(SX[i] + SR[i] * 0.92, SY[i]); ctx.arc(SX[i], SY[i], SR[i] * 0.92, 0, Math.PI * 2);
      }
      ctx.stroke();
    }
    // volume: the same light from above-left on every round note
    if (rich) {
      for (j = 0; j < acc; j++) {
        i = nodeOrder[j];
        rr = SR[i];
        if (rr < 3.2 || AL[i] < 0.35 || !round(i)) continue;
        ctx.globalAlpha = AL[i];
        var br = styles[STY[i]].shape === 5 ? rr * 0.6 : rr;
        ctx.drawImage(sprites.ball, SX[i] - br, SY[i] - br, br * 2, br * 2);
      }
    }
    ctx.globalAlpha = 1;
    // marks on top: always-read outline, alert ring, open-group dash
    ctx.globalAlpha = 1;
    ctx.strokeStyle = colors.ink2; ctx.lineWidth = 1; ctx.globalAlpha = 0.75;
    ctx.beginPath();
    for (j = 0; j < acc; j++) {
      i = nodeOrder[j];
      if ((FL[i] & FLAG.always_read) && AL[i] > 0.55 && SR[i] >= 2.6) {
        var rr = SR[i] + 2.2;
        if (STY[i] !== undefined && styles[STY[i]].shape === 1) ctx.rect(SX[i] - rr * 0.9, SY[i] - rr * 0.9, rr * 1.8, rr * 1.8);
        else { ctx.moveTo(SX[i] + rr, SY[i]); ctx.arc(SX[i], SY[i], rr, 0, Math.PI * 2); }
      }
    }
    ctx.stroke();
    // what needs the person: one ring in the alert colour, on the note itself.
    // Red blocks, amber matters; what can wait stays quiet (the queue lists it)
    for (var rank = 3; rank >= 2; rank--) {
      ctx.strokeStyle = rank === 3 ? colors.conflict : colors.pending;
      ctx.lineWidth = rank === 3 ? 2.4 : 2;
      ctx.beginPath();
      for (j = 0; j < acc; j++) {
        i = nodeOrder[j];
        if (NPR[i] !== rank || AL[i] < 0.3) continue;
        var ar = SR[i] + ((FL[i] & FLAG.always_read) ? 4.6 : 3);
        ctx.moveTo(SX[i] + ar, SY[i]); ctx.arc(SX[i], SY[i], ar, 0, Math.PI * 2);
      }
      ctx.stroke();
    }
    groupNode.forEach(function (gi, name) {
      if (AL[gi] < 0.2) return;
      ctx.globalAlpha = AL[gi];
      ctx.strokeStyle = colors.reference; ctx.lineWidth = 1.4; ctx.setLineDash(openGroups.has(name) ? [] : [3, 3]);
      ctx.beginPath(); ctx.arc(SX[gi], SY[gi], SR[gi] + 4, 0, Math.PI * 2); ctx.stroke();
      ctx.setLineDash([]);
      if (SR[gi] >= 11) {
        ctx.fillStyle = "#ffffff"; ctx.font = "700 " + Math.round(SR[gi] * 0.62) + "px " + FONT;
        ctx.textAlign = "center"; ctx.textBaseline = "middle";
        ctx.fillText(String(nodes[gi].weight != null ? nodes[gi].weight : ""), SX[gi], SY[gi] + 0.5);
      }
      ctx.globalAlpha = 1;
    });
    ctx.globalAlpha = 1;
    // names come last, once the shapes have settled, so nothing jumps while the eye reads
    var namesIn = ts < labelsAt + 0.25 ? ramp(ts, labelsAt, 0.25) : 1;
    if (namesIn > 0) drawLabels(cx, cy, k, focus, namesIn);
  }

  // the top layer: hover ring, the selected note with its click pulse and a slow breath.
  // It is redrawn alone every frame while a note is selected; the map below is not.
  function drawOverlay(now) {
    octx.setTransform(DPR, 0, 0, DPR, 0, 0);
    octx.clearRect(0, 0, W, H);
    var ts = now / 1000;
    // what needs the person breathes: a soft ripple leaves each alert ring every 2.6 s,
    // offset per note so they never pulse in step. Small, slow, and only on what asks for a decision
    alertsOnScreen = 0;
    if (entranceReported) {
      for (var a = 0; a < ALERTS.length; a++) {
        var n = ALERTS[a];
        if (nodeBucket[n] < 0 || AL[n] < 0.3) continue;
        alertsOnScreen++;
        var phase = (ts / 2.6 + n * 0.137) % 1, base = SR[n] + ((FL[n] & FLAG.always_read) ? 4.6 : 3);
        octx.strokeStyle = NPR[n] === 3 ? colors.conflict : colors.pending;
        octx.globalAlpha = 0.45 * (1 - phase) * (1 - phase) * Math.min(1, AL[n] * 1.3);
        octx.lineWidth = 2;
        octx.beginPath(); octx.arc(SX[n], SY[n], base + 9 * easeOut(phase), 0, Math.PI * 2); octx.stroke();
      }
    }
    // flow: once a link of the note in focus has grown, two small lights travel along
    // it, away from the note, so the eye reads where it leads (slow, never busy)
    var FI = focusIndex();
    if (FI >= 0 && nodeBucket[FI] >= 0) {
      for (var fj = adjStart[FI]; fj < adjStart[FI + 1]; fj++) {
        var fe = adjList[fj], to = ES[fe] === FI ? EE[fe] : ES[fe];
        if (VC[to] < 0.3 || isQueue(to)) continue;
        var since = ts - linkStart(fj - adjStart[FI]) - 0.26;
        if (since <= 0) continue;
        octx.fillStyle = edgeStyleOf(fe) === 0 ? edgeTone(to) : (edgeStyleOf(fe) === 4 || edgeStyleOf(fe) === 1 ? colors.conflict : colors.pending);
        for (var dot2 = 0; dot2 < 2; dot2++) {
          var u = (since * 0.42 + dot2 * 0.5 + fj * 0.071) % 1;
          var pt = curvePoint(SX[FI], SY[FI], SX[to], SY[to], u);
          var fade = Math.sin(u * Math.PI);
          octx.globalAlpha = 0.25 * fade; octx.beginPath(); octx.arc(pt[0], pt[1], 5, 0, Math.PI * 2); octx.fill();
          octx.globalAlpha = 0.95 * fade; octx.beginPath(); octx.arc(pt[0], pt[1], 1.9, 0, Math.PI * 2); octx.fill();
        }
      }
      octx.globalAlpha = 1;
    }
    octx.strokeStyle = colors.ink;
    if (hovered >= 0 && hovered !== selected && nodeBucket[hovered] >= 0 && AL[hovered] > 0.2) {
      octx.lineWidth = 1.6; octx.globalAlpha = 0.75;
      octx.beginPath(); octx.arc(SX[hovered], SY[hovered], SR[hovered] + 3.5, 0, Math.PI * 2); octx.stroke();
    }
    if (selected >= 0 && nodeBucket[selected] >= 0 && VC[selected] > 0.05) {
      var x = SX[selected], y = SY[selected], r = SR[selected];
      octx.globalAlpha = 1; octx.lineWidth = 2.2;
      octx.beginPath(); octx.arc(x, y, r + 4.5, 0, Math.PI * 2); octx.stroke();
      var breath = 0.5 - 0.5 * Math.cos((ts - selT) * Math.PI * 2 / 2.8); // one breath every 2.8 s, starting still
      octx.globalAlpha = 0.10 + 0.10 * breath; octx.lineWidth = 5;
      octx.beginPath(); octx.arc(x, y, r + 9 + 2.5 * breath, 0, Math.PI * 2); octx.stroke();
      var p = pulse.i === selected ? (now - pulse.t) / 700 : 1;
      if (p < 1) {
        octx.globalAlpha = 0.5 * (1 - p) * (1 - p); octx.lineWidth = 2;
        octx.beginPath(); octx.arc(x, y, r + 5 + 30 * easeOut(p), 0, Math.PI * 2); octx.stroke();
      }
    }
    octx.globalAlpha = 1;
  }

  // Ring names are not written on the map: the legend reads it from the centre out, and the
  // gaps between the bands stay empty. Nothing keeps labels off them any more.
  var ringBoxes = [];

  // Labels go only where they fit: never over another label, a node, a ring
  // name or the zoom buttons. A grid of screen cells keeps this cheap.
  var occRects = [], occGrid = new Map(), OCC = 40;
  function occCells(x, y, w, hgt, visit) {
    var c1 = Math.floor((x + w) / OCC), r0 = Math.floor(y / OCC), r1 = Math.floor((y + hgt) / OCC);
    for (var c = Math.floor(x / OCC); c <= c1; c++) for (var r = r0; r <= r1; r++) if (visit(c * 8192 + r) === false) return false;
    return true;
  }
  function occAdd(x, y, w, hgt) {
    var id = occRects.length;
    occRects.push(x, y, w, hgt);
    occCells(x, y, w, hgt, function (key) { var cell = occGrid.get(key); if (cell) cell.push(id); else occGrid.set(key, [id]); });
  }
  function fits(x, y, w, hgt) {
    return occCells(x, y, w, hgt, function (key) {
      var cell = occGrid.get(key);
      if (!cell) return true;
      for (var q = 0; q < cell.length; q++) {
        var p = cell[q];
        if (x < occRects[p] + occRects[p + 2] && x + w > occRects[p] && y < occRects[p + 1] + occRects[p + 3] && y + hgt > occRects[p + 1]) return false;
      }
      return true;
    });
  }
  var labelled = new Int32Array(0), labelPass = 0;
  function drawLabels(cx, cy, k, focus, namesIn) {
    if (labelled.length !== N) labelled = new Int32Array(N);
    occRects.length = 0; occGrid.clear();
    occAdd(8, H - 132, 50, 124); // the zoom buttons
    var key = $("key");
    if (key && key.offsetWidth) occAdd(W - key.offsetWidth - 20, H - key.offsetHeight - 20, key.offsetWidth + 20, key.offsetHeight + 20);
    if (panelOpen() && W > 760) occAdd(W - Math.min(400, W - 24) - 24, 0, Math.min(400, W - 24) + 24, H); // under the side panel
    var sheet = sheetH();
    if (sheet) occAdd(0, H - sheet, W, sheet); // under the bottom sheet
    for (var rb = 0; rb < ringBoxes.length; rb += 4) occAdd(ringBoxes[rb], ringBoxes[rb + 1], ringBoxes[rb + 2], ringBoxes[rb + 3]);
    var orbR = ORB * 0.86 * k; occAdd(cx - orbR, cy - orbR, orbR * 2, orbR * 2); // labels keep off the orb
    ctx.textBaseline = "middle";
    ctx.lineJoin = "round";
    var FI = focusIndex();
    // labels by importance: the note in focus and its neighbours (as cards), the hubs
    // (as cards), then, only as the eye comes closer, plain names of what fits
    var first = [];
    if (FI >= 0) {
      first.push(FI);
      for (var j = adjStart[FI]; j < adjStart[FI + 1]; j++) { var e = adjList[j]; first.push(ES[e] === FI ? EE[e] : ES[e]); }
    } else if (searchSet) first = searchList.slice(0, 30);
    if (!bySize) {
      bySize = new Int32Array(N);
      for (var i = 0; i < N; i++) bySize[i] = i;
      var pri = function (n) { return (HUB[n] ? 1000 : 0) + (nodes[n].type === "Agent" || nodes[n].type === "Group" ? 500 : 0) + R[n]; };
      bySize.sort(function (a, b) { return pri(b) - pri(a) || (nodes[a].id < nodes[b].id ? -1 : 1); });
    }
    labelPass++;
    var shown = 0, limit = 160;
    var tryLabel = function (n, force) {
      if (labelled[n] === labelPass) return; // a neighbour linked twice is still named once
      labelled[n] = labelPass;
      if (AL[n] < (force ? 0.2 : 0.55) || nodeBucket[n] < 0 || isQueue(n)) return;
      var card = force || HUB[n] || nodes[n].type === "Group";
      // a plain name only once the eye has come closer (zoomed in) and the note is big on the screen
      var minR = card ? 0 : cam.k > fitK() * 1.5 ? 9 : 1e9;
      if (SR[n] < minR) return;
      var alpha = Math.min(1, AL[n] * 1.15) * namesIn * (card ? 1 : Math.min(1, 0.3 + (SR[n] - minR) / 4));
      if (card) { if (drawCard(n, alpha)) shown++; return; }
      ctx.font = "12px " + FONT; ctx.textAlign = "left";
      if (labelW[n] < 0) labelW[n] = ctx.measureText(labelText[n]).width;
      var w = labelW[n], hh = 15, gap = SR[n] + 5, x = SX[n] + gap, y = SY[n] - hh / 2;
      var room = function (lx) { return lx >= 2 && lx + w <= W - 2 && y >= 2 && y + hh <= H - 2 && fits(lx - 2, y, w + 4, hh); };
      if (!room(x)) { x = SX[n] - gap - w; if (!room(x)) return; }
      occAdd(x - 2, y, w + 4, hh);
      ctx.globalAlpha = alpha;
      ctx.strokeStyle = colors.surface; ctx.lineWidth = 3.5; ctx.strokeText(labelText[n], x, SY[n]);
      ctx.fillStyle = colors.ink; ctx.fillText(labelText[n], x, SY[n]);
      shown++;
    };
    // cards first (the note in focus, its neighbours, the hubs): they may sit over the
    // points of a community, with their own ground, but never over another card
    for (j = 0; j < first.length && shown < limit; j++) tryLabel(first[j], true);
    for (j = 0; j < N && shown < limit; j++) if (HUB[bySize[j]] || nodes[bySize[j]].type === "Group") tryLabel(bySize[j], false);
    // then the notes themselves become obstacles, and plain names go only where they fit
    var closer = cam.k > fitK() * 1.5; // plain names exist only once the eye has come closer
    for (var d = 0; closer && d < drawnCount; d++) {
      var dn = nodeOrder[d];
      if (AL[dn] > 0.25) occAdd(SX[dn] - SR[dn] - 1, SY[dn] - SR[dn] - 1, SR[dn] * 2 + 2, SR[dn] * 2 + 2);
    }
    for (j = 0; closer && j < N && shown < limit; j++) tryLabel(bySize[j], false);
    // community names last, at the outer edge of each, where nothing else sits
    ctx.font = "600 12.5px " + FONT; ctx.textAlign = "center";
    sectors.forEach(function (s) {
      if (s.n < 3 || s.name === "agents") return;
      if (!s.members.some(function (m) { return VT[m] > 0.5; })) return; // a community the question left empty goes unnamed
      var text = sectorName(s.name), w = ctx.measureText(text).width;
      var len = Math.hypot(s.x, s.y) || 1, ux = s.x / len, uy = s.y / len;
      var x = cx + (s.x + ux * (s.r + 10)) * k, y = cy + (s.y + uy * (s.r + 10)) * k + (uy > 0 ? 8 : -8);
      if (x - w / 2 < 4 || x + w / 2 > W - 4 || y < 10 || y > H - 10 || !fits(x - w / 2 - 4, y - 9, w + 8, 18)) return;
      occAdd(x - w / 2 - 4, y - 9, w + 8, 18);
      ctx.globalAlpha = namesIn * (focus ? 0.45 : 0.9);
      ctx.fillStyle = famColour[familyOf[s.name] || "f-other"] || colors.ink2;
      ctx.fillText(text, x, y);
    });
    ctx.globalAlpha = 1;
  }

  // A label card: the note's title and one supporting line (its kind and weight, or
  // what it waits for), on a small panel beside it. Cards never cover one another.
  function drawCard(n, alpha) {
    var title = labelText[n], node = nodes[n];
    var sub = (T.cat[catOf(node)] || node.type) + (node.weight != null && node.type !== "Group" && node.type !== "Agent" ? " · " + T.weightOf(node.weight) : "");
    if (NPR[n] >= 2) sub = T.prio[NPR[n] === 3 ? "blocking" : "important"] + " · " + sub;
    ctx.font = "600 12px " + FONT;
    var tw = ctx.measureText(title).width;
    ctx.font = "11px " + FONT;
    var sw = ctx.measureText(sub).width;
    var w = Math.max(tw, sw) + 18, hh = 36, gap = SR[n] + 8;
    var x = SX[n] + gap, y = SY[n] - hh / 2;
    var room = function (lx) { return lx >= 4 && lx + w <= W - 4 && y >= 4 && y + hh <= H - 4 && fits(lx, y, w, hh); };
    if (!room(x)) { x = SX[n] - gap - w; if (!room(x)) return false; }
    occAdd(x, y, w, hh);
    ctx.globalAlpha = alpha * 0.92;
    ctx.fillStyle = colors.card;
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(x, y, w, hh, 7); else ctx.rect(x, y, w, hh);
    ctx.fill();
    ctx.globalAlpha = alpha;
    ctx.strokeStyle = NPR[n] >= 2 ? (NPR[n] === 3 ? colors.conflict : colors.pending) : colors.cardLine;
    ctx.lineWidth = 1; ctx.stroke();
    // a fine stem of the note's colour on the card's near edge ties it to its note
    ctx.fillStyle = styles[STY[n]].color;
    ctx.fillRect(x < SX[n] ? x + w - 2.5 : x, y + 7, 2.5, hh - 14);
    ctx.textAlign = "left";
    ctx.font = "600 12px " + FONT; ctx.fillStyle = colors.ink; ctx.fillText(title, x + 10, y + 13);
    ctx.font = "11px " + FONT; ctx.fillStyle = NPR[n] >= 2 ? (NPR[n] === 3 ? colors.conflict : colors.pending) : colors.ink2;
    ctx.fillText(sub, x + 10, y + 26);
    return true;
  }

  // --- filters ---------------------------------------------------------------
  var filters = { cats: null, modes: null, agent: "", state: "all", minWeight: 0, pending: false, allLinks: false, context: false };
  var activePreset = "all";

  function passes(i) {
    var n = nodes[i], f = FL[i];
    if (isQueue(i)) return false; // an open question is a mark on the notes it is about, not a node of its own
    if (isContext(i) && !filters.context) return false; // files and agents are context, shown when asked for
    if (filters.cats && !filters.cats.has(catOf(n))) return false;
    if (filters.modes && !filters.modes.has(n.read_mode || "none") && !(isContext(i) && n.type === "Agent")) return false;
    if (filters.agent && !(n.type === "Agent" ? n.label === filters.agent : (n.agents || []).indexOf(filters.agent) >= 0)) return false;
    if ((n.weight || 0) < filters.minWeight && n.type !== "Agent" && n.type !== "Group") return false;
    if (filters.pending && !NPR[i]) return false;
    var out = (f & FLAG.out_of_force) || OUT_STATUS[n.status];
    switch (filters.state) {
      case "holds": return !FADED[i];
      case "out": return !!out;
      case "stale": return !!(f & FLAG.stale);
      case "conflict": return !!(f & FLAG.conflict) || !!NPROB[i];
      case "behind": return !!FADED[i];
    }
    return true;
  }

  // A filter answers in a wave from the centre out, the order the map is read in:
  // what leaves goes at once, what arrives comes ring after ring (and, with
  // `sweep`, round the ring from the top, as when a closed group opens).
  // The note in focus brings its neighbours along, whatever the filter hides.
  function applyFilters(sweep) {
    var count = 0, total = 0, ts = clock(), near = new Uint8Array(N);
    if (selected >= 0) {
      near[selected] = 1;
      for (var j = adjStart[selected]; j < adjStart[selected + 1]; j++) {
        var other = ES[adjList[j]] === selected ? EE[adjList[j]] : ES[adjList[j]];
        if (!isQueue(other)) near[other] = 1;
      }
    }
    for (var i = 0; i < N; i++) {
      var g = nodes[i].group;
      HIDE[i] = groupNode.has(g) && nodes[i].type !== "Group" && !openGroups.has(g) ? 1 : 0;
      var ok = !HIDE[i] && (near[i] || passes(i));
      var target = ok ? 1 : 0;
      if (target !== VT[i]) {
        V0[i] = crit(V0[i], VT[i], ts - VS[i], W_FAST);
        VT[i] = target;
        VS[i] = ts + (target ? Math.min(RING[i], 6) * 0.035 + ANG[i] * (sweep || 0.06) : 0);
        schedule(VS[i] + 0.62);
      }
      if (!HIDE[i] && !isQueue(i) && (!isContext(i) || filters.context)) { total++; if (ok) count++; }
    }
    if (selected >= 0 && !VT[selected]) clearSelection();
    else setEmphasis();
    $("showing").textContent = T.showing(count, total);
    measureRings();
    kick();
  }

  function setEmphasis(delays) {
    var ts = clock(), focus = focusActive(), want = new Uint8Array(N), fi = focusIndex();
    if (fi >= 0) {
      want[fi] = 1;
      for (var j = adjStart[fi]; j < adjStart[fi + 1]; j++) { var e = adjList[j]; want[ES[e]] = 1; want[EE[e]] = 1; }
    } else if (searchSet) searchSet.forEach(function (i) { want[i] = 1; });
    for (var i = 0; i < N; i++) {
      var target = !focus || want[i] ? 1 : 0;
      var delay = delays && delays.has(i) ? delays.get(i) : 0;
      if (target === ET[i] && !delay) continue;
      // a neighbour starts dim and lights up when its link reaches it: cause, then reaction
      E0[i] = delay ? 0 : crit(E0[i], ET[i], ts - ESS[i], W_FAST);
      ET[i] = target;
      ESS[i] = ts + delay;
      schedule(ESS[i] + 0.62);
    }
    kick();
  }

  // when the link to the n-th neighbour starts growing, after the camera has set off
  function linkStart(order) { return focusT + (selected >= 0 ? 0.12 : 0.04) + Math.min(order, 10) * (selected >= 0 ? 0.035 : 0.02); }
  // Hover works like a quick look: after a short intent (so passing over the map
  // does not flicker), the note under the pointer and its neighbours stay lit,
  // their links grow out, and the rest steps back. A click keeps it; leaving
  // lets everything come back on the same spring.
  var hoverTimer = 0;
  function hoverIntent(i) {
    clearTimeout(hoverTimer);
    hoverTimer = setTimeout(function () { setHover(i); }, i >= 0 ? 70 : 160);
  }
  function setHover(i) {
    if (selected >= 0 || i === hoverI || (i >= 0 && isQueue(i))) return;
    hoverI = i;
    focusT = clock();
    var delays = new Map();
    if (i >= 0) {
      for (var j = adjStart[i]; j < adjStart[i + 1]; j++) {
        var e = adjList[j], other = ES[e] === i ? EE[e] : ES[e];
        if (!delays.has(other)) delays.set(other, linkStart(j - adjStart[i]) + 0.12 - focusT);
      }
    }
    setEmphasis(delays);
  }
  var pingUntil = 0;
  // when a question changes, its lines draw themselves in, a moment after the rest has faded
  function linesAnswer() { var ts = clock(); edgesIn = { at: ts + 0.18, len: 0.5 }; schedule(ts + 0.75); }
  function ping(i, at) { PING[i] = at; if (at + 0.8 > pingUntil) pingUntil = at + 0.8; schedule(at + 0.8); }

  function setPreset(name) {
    activePreset = name;
    var hadContext = filters.context;
    filters = { cats: null, modes: null, agent: "", state: "all", minWeight: 0, pending: false, allLinks: filters.allLinks,
      context: name === "always" }; // "what is always read?" is the one question about files and agents
    if (selected >= 0 && name !== "heaviest") clearSelection();
    linesAnswer();
    if (name === "holds") filters.state = "holds";
    if (name === "always") filters.modes = new Set(["always"]);
    if (name === "conflict") filters.state = "conflict";
    if (name === "behind") filters.state = "behind";
    if (name === "pending") filters.pending = true;
    if (name === "heaviest") filters.cats = new Set(["rule"]);
    syncControls();
    applyFilters();
    if (hadContext !== filters.context && name !== "all") fit(); // the frame follows what is on the map
    if (name === "heaviest") {
      var best = -1;
      for (var i = 0; i < N; i++) {
        if (catOf(nodes[i]) !== "rule" || FADED[i] || HIDE[i]) continue;
        if (best < 0 || (nodes[i].weight || 0) > (nodes[best].weight || 0)) best = i;
      }
      if (best >= 0) select(best, { focus: true });
    } else if (name === "pending") { openQueue(); fit(); } // the map steps aside for the queue
    else if (name === "all") { clearSelection(); fit(); }
  }

  var catCounts = {}, modeCounts = {};
  function buildControls() {
    nodes.forEach(function (n) {
      var c = catOf(n); catCounts[c] = (catCounts[c] || 0) + (n.type === "Group" ? (n.weight || 0) : 1);
      var m = n.read_mode || "none"; modeCounts[m] = (modeCounts[m] || 0) + 1;
    });
    var presets = $("presets");
    T.presets.forEach(function (p) {
      if (p[0] === "pending" && !nodes.some(function (n) { return n.type === "Resolution"; })) return;
      presets.appendChild(h("button", { type: "button", "data-preset": p[0], "aria-pressed": p[0] === activePreset ? "true" : "false",
        on: { click: function () { setPreset(p[0]); } } }, [h("span", { html: '<svg viewBox="0 0 24 24" aria-hidden="true">' + PRESET_ICONS[p[0]] + "</svg>" }), p[1]]));
    });
    var kinds = $("f-kinds");
    NOTE_CATS.concat(["other"]).forEach(function (c) { // files, agents and the queue have their own switches
      if (!catCounts[c]) return;
      kinds.appendChild(h("label", { class: "chip" }, [
        h("input", { type: "checkbox", value: c, checked: true, on: { change: readControls } }),
        dot(c), T.cat[c], h("span", { class: "n", text: String(catCounts[c]) })
      ]));
    });
    var modes = $("f-modes");
    ["always", "on_task", "on_demand", "unreached", "none"].forEach(function (m) {
      if (!modeCounts[m]) return;
      modes.appendChild(h("label", { class: "chip" }, [
        h("input", { type: "checkbox", value: m, checked: true, on: { change: readControls } }), T.modes[m], h("span", { class: "n", text: String(modeCounts[m]) })
      ]));
    });
    var agents = [];
    nodes.forEach(function (n) {
      if (n.type === "Agent" && agents.indexOf(n.label) < 0) agents.push(n.label);
    });
    nodes.forEach(function (n) { (n.agents || []).forEach(function (a) { if (agents.indexOf(a) < 0) agents.push(a); }); });
    var agentSel = $("f-agent");
    agentSel.appendChild(h("option", { value: "", text: T.everyAgent }));
    agents.forEach(function (a) { agentSel.appendChild(h("option", { value: a, text: a })); });
    agentSel.addEventListener("change", readControls);
    var stateSel = $("f-state");
    ["all", "holds", "out", "stale", "conflict", "behind"].forEach(function (s) { stateSel.appendChild(h("option", { value: s, text: T.states[s] })); });
    stateSel.addEventListener("change", readControls);
    var maxW = 1;
    nodes.forEach(function (n) { if (n.type !== "Group" && (n.weight || 0) > maxW) maxW = n.weight; });
    $("f-weight").max = String(maxW);
    $("f-weight").addEventListener("input", readControls);
    $("f-pending").addEventListener("change", readControls);
    $("f-context").addEventListener("change", function () { readControls(); fit(); });
    filters.allLinks = false; // only the links that mean something, until asked: no hairball
    $("f-edges").checked = filters.allLinks;
    $("f-edges").addEventListener("change", function () {
      filters.allLinks = $("f-edges").checked;
      if (filters.allLinks) linesAnswer(); // the links draw in, not pop
      kick();
    });
  }

  // a kind, as a neutral glyph (colour belongs to communities): a law is a seal,
  // the other notes are points of decreasing weight; files, agents and the queue keep their tone
  function dot(cat, extra) {
    if (NOTE_CATS.indexOf(cat) >= 0) return h("span", { class: "dot kind-" + cat + (extra ? " " + extra : ""), "aria-hidden": "true" });
    var shape = cat === "source" ? " square" : cat === "resolution" ? " diamond" : cat === "agent" ? " square" : "";
    return h("span", { class: "dot" + shape + (extra ? " " + extra : ""), style: "background: var(--c-" + cat + ")", "aria-hidden": "true" });
  }
  // one note: its community's colour, and the seal if it is a law
  function noteDot(i, extra) {
    var n = nodes[i];
    if (NOTE_CATS.indexOf(catOf(n)) < 0 || n.type === "Group") return dot(catOf(n), extra);
    return h("span", { class: "dot" + (n.type === "Rule" ? " seal" : "") + (extra ? " " + extra : ""),
      style: "--dc: var(--" + colourKey(n) + ")", "aria-hidden": "true" });
  }

  function readControls() {
    var cats = new Set(), modes = new Set(), allCats = true, allModes = true;
    $("f-kinds").querySelectorAll("input").forEach(function (el) { if (el.checked) cats.add(el.value); else allCats = false; });
    $("f-modes").querySelectorAll("input").forEach(function (el) { if (el.checked) modes.add(el.value); else allModes = false; });
    filters.cats = allCats ? null : cats;
    filters.modes = allModes ? null : modes;
    filters.agent = $("f-agent").value;
    filters.state = $("f-state").value;
    filters.minWeight = +$("f-weight").value;
    filters.pending = $("f-pending").checked;
    filters.context = $("f-context").checked;
    $("f-weight-out").textContent = String(filters.minWeight);
    linesAnswer();
    activePreset = null;
    doc.querySelectorAll("[data-preset]").forEach(function (b) { b.setAttribute("aria-pressed", "false"); });
    applyFilters();
  }

  function syncControls() {
    $("f-kinds").querySelectorAll("input").forEach(function (el) { el.checked = !filters.cats || filters.cats.has(el.value); });
    $("f-modes").querySelectorAll("input").forEach(function (el) { el.checked = !filters.modes || filters.modes.has(el.value); });
    $("f-agent").value = filters.agent;
    $("f-state").value = filters.state;
    $("f-weight").value = String(filters.minWeight);
    $("f-weight-out").textContent = String(filters.minWeight);
    $("f-pending").checked = filters.pending;
    $("f-context").checked = filters.context;
    doc.querySelectorAll("[data-preset]").forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-preset") === activePreset ? "true" : "false"); });
  }

  var KEYTXT = {
    en: { law: "Law", rest: "Decision, state, memory", weigh: "Bigger and brighter: weighs more", colour: "Each colour is one subject",
      lead: "Around the notebook", leadRest: ", one community per subject; the heavy notes lead each one." },
    pt: { law: "Lei", rest: "Decisão, estado, memória", weigh: "Maior e mais clara: pesa mais", colour: "Cada cor é um assunto",
      lead: "Em volta do caderno", leadRest: ", uma comunidade por assunto; as notas mais pesadas lideram cada uma." }
  }[LANG];
  // the map key, in the map's own corner: what is law, what weighs, what needs you
  function buildKey() {
    var key = $("key");
    var rows = [
      h("p", null, [h("span", { class: "dot seal", style: "--dc: var(--ink-2)" }), KEYTXT.law,
        h("span", { class: "dot", style: "--dc: var(--ink-2); margin-left: 10px" }), KEYTXT.rest]),
      h("p", null, [h("span", { class: "dot small", style: "--dc: var(--ink-3)" }), h("span", { class: "dot big", style: "--dc: var(--ink-2)" }), KEYTXT.weigh]),
      h("p", null, [h("span", { class: "dot", style: "--dc: var(--f-1)" }), h("span", { class: "dot", style: "--dc: var(--f-2)" }),
        h("span", { class: "dot", style: "--dc: var(--f-3)" }), KEYTXT.colour])
    ];
    if (nodes.some(function (n) { return n.type === "Resolution"; })) {
      rows.push(h("p", null, [h("span", { class: "dot alert blocking" }), T.prio.blocking, h("span", { class: "dot alert important", style: "margin-left: 10px" }), T.prio.important]));
    }
    key.replaceChildren.apply(key, rows);
  }
  function buildLegend() {
    var legend = $("legend");
    legend.appendChild(h("li", { class: "lead" }, [h("b", { text: KEYTXT.lead }), KEYTXT.leadRest]));
    var row = function (glyph, text) { legend.appendChild(h("li", null, [h("span", { class: "glyph", "aria-hidden": "true" }, glyph), text])); };
    row([h("span", { class: "dot seal", style: "--dc: var(--ink-2)" })], KEYTXT.law);
    row([h("span", { class: "dot", style: "--dc: var(--ink-2)" })], KEYTXT.rest);
    row([h("span", { class: "dot small", style: "--dc: var(--ink-3)" }), h("span", { class: "dot big", style: "--dc: var(--ink-2); margin-left: 3px" })], KEYTXT.weigh);
    // the communities that have their own colour, biggest first
    Object.keys(familyOf).sort(function (a, b) { return familyOf[a] < familyOf[b] ? -1 : 1; }).forEach(function (s) {
      if (familyOf[s] === "f-other") return;
      row([h("span", { class: "dot", style: "--dc: var(--" + familyOf[s] + ")" })], sectorName(s));
    });
    if (nodes.some(function (n) { return n.type === "Resolution"; })) {
      row([h("span", { class: "dot alert blocking" })], T.legend.blocking);
      row([h("span", { class: "dot alert important" })], T.legend.important);
    }
    row([h("span", { class: "dot ringed", style: "--dc: var(--ink-3)" })], T.legend.ring);
    row([h("span", { class: "dot faded", style: "--dc: var(--ink-2)" })], T.legend.faded);
    legend.appendChild(h("li", { class: "note", text: T.legend.context }));
  }

  // --- selection, panel and details ----------------------------------------
  var selected = -1, hovered = -1, hoverI = -1, focusT = 0, searchSet = null, searchList = [];
  var loading = {}, missing = {};
  var fromQueue = false;

  function panelOpen() { return $("panel").hasAttribute("data-open") || $("queue").hasAttribute("data-open"); }
  function openPanel(id) {
    ["panel", "queue"].forEach(function (p) {
      var el = $(p), open = p === id;
      if (open) { el.setAttribute("data-open", ""); el.removeAttribute("inert"); el.setAttribute("aria-hidden", "false"); }
      else { el.removeAttribute("data-open"); el.setAttribute("inert", ""); el.setAttribute("aria-hidden", "true"); }
    });
    $("btn-queue").setAttribute("aria-expanded", id === "queue" ? "true" : "false");
  }

  function ensureGroup(group, done) {
    if (DETAILS[group]) { done(DETAILS[group]); return; }
    if (missing[group] || !GROUP_NAME.test(group)) { done(null); return; }
    if (loading[group]) { loading[group].push(done); return; }
    loading[group] = [done];
    var script = doc.createElement("script");
    script.src = "data/detail-" + group + ".js";
    script.onload = script.onerror = function () {
      var waiting = loading[group];
      delete loading[group];
      if (!DETAILS[group]) missing[group] = true;
      waiting.forEach(function (fn) { fn(DETAILS[group] || null); });
    };
    doc.head.appendChild(script);
  }

  function select(i, opts) {
    opts = opts || {};
    if (i < 0 || i >= N) return;
    selected = i;
    hovered = -1;
    pulse = { i: i, t: performance.now() };
    selT = clock(); focusT = selT; hoverI = -1; clearTimeout(hoverTimer);
    if (searchSet) { searchSet = null; searchList = []; }
    // the sequence of a click: the note pulses and the camera sets off; each link
    // grows out of the note; the neighbour at its end lights up and swells a little
    var delays = new Map();
    ping(i, selT);
    for (var j = adjStart[i]; j < adjStart[i + 1]; j++) {
      var e = adjList[j], other = ES[e] === i ? EE[e] : ES[e];
      var reach = linkStart(j - adjStart[i]) + 0.2;
      if (!delays.has(other)) { delays.set(other, reach - selT); ping(other, reach); }
    }
    applyFilters(); // its neighbours come onto the map, files included
    setEmphasis(delays);
    fromQueue = !!opts.fromQueue;
    renderPanel(i);
    openPanel("panel");
    if (opts.focus !== false) focusNode(i); // after the panel opens, so the note lands beside it
    if (opts.keyboard) $("p-title").focus({ preventScroll: true });
    try { history.replaceState(null, "", "#node=" + encodeURIComponent(nodes[i].id)); } catch (e) { /* file urls may refuse */ }
    announce(T.cat[catOf(nodes[i])] + ": " + nodes[i].label);
    kick();
  }

  function clearSelection() {
    if (selected < 0 && !$("panel").hasAttribute("data-open")) return;
    selected = -1;
    if ($("panel").hasAttribute("data-open")) openPanel(null);
    applyFilters(); // the neighbours it brought along go back
    try { history.replaceState(null, "", location.pathname + location.search); } catch (e) { /* ignore */ }
  }

  function statusText(n) {
    var parts = [T.cat[catOf(n)] || n.type];
    if (n.status && T.status[n.status]) parts.push(T.status[n.status]);
    if ((n.flags || []).indexOf("stale") >= 0) parts.push(T.states.stale.toLowerCase());
    if (n.weight != null && n.type !== "Group" && n.type !== "Agent") parts.push(T.weightOf(n.weight));
    var at = byId.get(n.id);
    if (at !== undefined && NPR[at] >= 2) parts.push(T.prio[NPR[at] === 3 ? "blocking" : "important"].toLowerCase());
    return parts.join(" · ");
  }

  function nodeButton(j, rel, relClass) {
    var n = nodes[j];
    return h("li", null, [h("button", { type: "button", on: { click: function () { select(j, { keyboard: true, fromQueue: fromQueue }); } } }, [
      noteDot(j, FADED[j] ? "faded" : ""), h("span", { class: "txt", text: humanLabel(n) }), rel ? h("span", { class: "rel" + (relClass ? " " + relClass : ""), text: rel }) : null
    ])]);
  }

  function renderPanel(i) {
    var n = nodes[i];
    var kind = $("p-kind");
    kind.replaceChildren(noteDot(i, FADED[i] ? "faded" : ""), statusText(n));
    $("p-title").textContent = humanLabel(n);
    var body = $("p-body");
    body.replaceChildren();
    if (fromQueue) body.appendChild(h("p", { class: "back" }, [h("button", { class: "link", type: "button", text: "← " + T.backToQueue, on: { click: openQueue } })]));
    if (n.type === "Group") { renderGroup(i, body); return; }
    var holder = h("div", null, [h("p", { class: "loading", text: T.loading })]);
    body.appendChild(holder);
    body.appendChild(renderLinks(i));
    ensureGroup(n.group, function (d) {
      if (selected !== i) return;
      holder.replaceChildren();
      var det = d && d.nodes ? d.nodes[n.id] : null;
      if (!det) holder.appendChild(h("p", { class: "loading-none hint", text: T.noDetail }));
      det = det || {};
      if (det.statement && det.statement.replace(/\.$/, "") !== n.label) holder.appendChild(h("p", { text: det.statement }));
      if (det.quote) {
        holder.appendChild(h("h3", { text: T.quote }));
        holder.appendChild(h("blockquote", { class: "quote", style: "--qc: var(--c-" + catOf(n) + ")", text: det.quote }));
      }
      // what the person has to decide about this note comes before the facts
      var asks = queueAbout(i);
      if (asks.length) {
        holder.appendChild(h("h3", { text: T.inQueue + " (" + asks.length + ")" }));
        asks.forEach(function (q) {
          holder.appendChild(h("div", { class: "ask " + (q.priority || "") }, [
            h("p", { class: "top" }, [h("span", { class: "prio " + (q.priority || "") }, [h("i", { "aria-hidden": "true" }), T.prio[q.priority] || ""]),
              q.kind ? h("span", { text: " \u00b7 " + (T.qkind[q.kind] || q.kind) }) : null]),
            h("p", { class: "proposal", text: q.proposal || "" }),
            queueActions(q)
          ]));
        });
      }
      var facts = h("dl", { class: "facts" });
      var fact = function (label, value) { if (value) { facts.appendChild(h("dt", { text: label })); facts.appendChild(h("dd", null, [value])); } };
      if (det.source) fact(T.where, h("code", { text: det.source + (det.line ? " · " + T.line + " " + det.line : "") }));
      fact(T.date, det.date);
      fact(T.decidedBy, det.decided_by);
      if (n.type !== "Agent") fact(T.readBy, (n.agents && n.agents.length ? n.agents.join(", ") : T.none) + (n.read_mode ? " · " + (T.modes[n.read_mode] || n.read_mode).toLowerCase() : ""));
      fact(T.subject, sectorName(n.sector));
      if (facts.childNodes.length) holder.appendChild(facts);
      if (n.weight != null && n.type !== "Agent") {
        holder.appendChild(h("h3", { text: T.whyWeighs(n.weight) }));
        holder.appendChild(h("div", { class: "weight" }, [h("span", { class: "num", text: String(n.weight) }), h("p", { text: det.weight_why || "—" })]));
      }
      if (n.type === "Resolution") {
        var entry = queueEntries().filter(function (q) { return q.id === n.id; })[0];
        if (entry) holder.appendChild(queueActions(entry));
      }
      if (det.timeline && det.timeline.length) {
        holder.appendChild(h("h3", { text: T.history }));
        holder.appendChild(h("ol", { class: "timeline" }, det.timeline.map(function (step) {
          return h("li", null, [step.date ? h("time", { text: step.date }) : null, step.event + (step.by ? " · " + step.by : "")]);
        })));
      }
    });
  }

  function renderLinks(i) {
    var box = h("div");
    var rows = [];
    for (var j = adjStart[i]; j < adjStart[i + 1]; j++) {
      var e = adjList[j], out = ES[e] === i, other = out ? EE[e] : ES[e];
      if (HIDE[other] || isQueue(other)) continue; // the queue items are listed above, with their actions
      var type = edges[e].type, state = EST[e];
      var rel = type === "PAIR" ? T.pairedIn : state === 3 ? T.suspect : (out ? T.rel[type] : T.relIn[type]) || type.toLowerCase().replace(/_/g, " ");
      rows.push({ j: other, rel: rel, cls: state === 1 ? "conflict" : "", order: [3, 0, 1, 2][state] * 1e6 - (nodes[other].weight || 0) });
    }
    if (!rows.length) return box;
    rows.sort(function (a, b) { return a.order - b.order; });
    box.appendChild(h("h3", { text: T.links + " (" + rows.length + ")" }));
    var list = h("ul", { class: "links" });
    var show = function (from, to) { rows.slice(from, to).forEach(function (r) { list.appendChild(nodeButton(r.j, r.rel, r.cls)); }); };
    show(0, 12);
    box.appendChild(list);
    if (rows.length > 12) {
      var more = h("button", { class: "link more", type: "button", text: T.moreLinks(rows.length - 12), on: { click: function () { show(12, rows.length); more.remove(); } } });
      box.appendChild(more);
    }
    return box;
  }

  function renderGroup(i, body) {
    var n = nodes[i], open = openGroups.has(n.group), count = n.weight || 0;
    ensureGroup(n.group, function (d) {
      if (selected !== i) return;
      var det = d && d.nodes ? d.nodes[n.id] : null;
      if (det && det.statement) body.appendChild(h("p", { text: det.statement }));
      if (open) body.appendChild(h("p", { class: "hint", text: T.groupOpen(count) }));
      if (d && d.members) {
        body.appendChild(h("button", { class: "btn" + (open ? "" : " action"), type: "button", text: open ? T.closeGroup : T.openGroup(count),
          on: { click: function () { toggleGroup(i); } } }));
      } else body.appendChild(h("p", { class: "hint", text: T.noDetail }));
    });
  }

  function toggleGroup(gi) {
    var name = nodes[gi].group;
    if (openGroups.has(name)) {
      openGroups.delete(name);
      applyFilters();
      renderPanel(gi);
      return;
    }
    ensureGroup(name, function (d) {
      if (!d || !d.members) return;
      if (!mergedGroups.has(name)) {
        mergedGroups.add(name);
        var keepId = nodes[gi].id;
        d.members.nodes.forEach(function (m) { if (!byId.has(m.id)) nodes.push(m); });
        d.members.edges.forEach(function (m) { edges.push(m); });
        rebuild();
        selected = byId.get(keepId);
        hovered = -1; searchSet = null; searchList = [];
        applyQueue(); // the rings and the alert list follow the new indices
        computeHubs();
      }
      openGroups.add(name);
      applyFilters(0.45); // the notes arrive round the outer ring, from the top
      renderPanel(selected);
      if (!userMoved || cam.k < fitK() * 1.2) fit();
    });
  }

  // --- the queue ---------------------------------------------------------------
  function queueEntries() {
    var seen = {}, list = [];
    Object.keys(DETAILS).forEach(function (g) {
      (DETAILS[g].queue || []).forEach(function (q) { if (!seen[q.id]) { seen[q.id] = 1; list.push(q); } });
    });
    nodes.forEach(function (n) {
      if (n.type === "Resolution" && !seen[n.id]) { seen[n.id] = 1; list.push({ id: n.id, proposal: n.label }); }
    });
    return list.sort(function (a, b) {
      var pa = a.priority in PRIO_ORDER ? PRIO_ORDER[a.priority] : 3, pb = b.priority in PRIO_ORDER ? PRIO_ORDER[b.priority] : 3;
      return pa - pb || (a.id < b.id ? -1 : 1);
    });
  }

  function copyText(text, button) {
    var label = button.querySelector(".label"), old = label.textContent;
    var done = function () {
      button.classList.add("done"); label.textContent = T.copied; announce(T.copied);
      setTimeout(function () { button.classList.remove("done"); label.textContent = old; }, 1600);
    };
    var fallback = function () {
      var area = h("textarea", { style: "position:fixed;left:-9999px;top:0", "aria-hidden": "true" });
      area.value = text; doc.body.appendChild(area); area.select();
      try { doc.execCommand("copy"); } catch (e) { /* nothing else to try */ }
      area.remove(); done();
    };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, fallback);
    else fallback();
  }

  function queueActions(q) {
    var command = q.command || "lastro decide " + q.id + " --approve";
    var say = q.say || T.sayFallback(q.id, q.proposal || "");
    var cmdBtn = h("button", { class: "btn action", type: "button", html: COPY_ICON });
    cmdBtn.appendChild(h("span", { class: "label", text: T.copyCmd }));
    cmdBtn.addEventListener("click", function () { copyText(command, cmdBtn); });
    var sayBtn = h("button", { class: "btn", type: "button", html: COPY_ICON });
    sayBtn.appendChild(h("span", { class: "label", text: T.copySay }));
    sayBtn.addEventListener("click", function () { copyText(say, sayBtn); });
    return h("div", null, [h("code", { text: command }), h("div", { class: "actions" }, [cmdBtn, sayBtn])]);
  }

  function renderQueue() {
    var list = $("q-items");
    var entries = queueEntries();
    list.replaceChildren();
    if (!entries.length) { list.appendChild(h("li", { class: "hint", text: T.queueEmpty })); return; }
    entries.forEach(function (q) {
      var about = h("ul", { class: "about links" });
      (q.about || []).forEach(function (id) { if (byId.has(id)) about.appendChild(nodeButton(byId.get(id), null)); });
      // the item is not on the map: it lives on the notes it is about, so a click goes to the first of them
      var self = (q.about || []).map(function (id) { return byId.get(id); }).filter(function (x) { return x !== undefined; })[0];
      list.appendChild(h("li", null, [
        h("div", { class: "top" }, [
          h("span", { class: "prio " + (q.priority || ""), text: "" }, [h("i", { "aria-hidden": "true" }), T.prio[q.priority] || ""]),
          q.kind ? h("span", { text: "· " + (T.qkind[q.kind] || q.kind) }) : null
        ]),
        self !== undefined ? h("p", { class: "proposal" }, [h("button", { class: "link", type: "button", style: "color: inherit; text-decoration: none; text-align: left; font: inherit",
          text: q.proposal || nodes[self].label, on: { click: function () { select(self, { keyboard: true, fromQueue: true }); } } })]) : h("p", { class: "proposal", text: q.proposal || q.id }),
        about,
        queueActions(q)
      ]));
    });
  }

  function openQueue() {
    selected = -1;
    setEmphasis();
    openPanel("queue");
    renderQueue();
    $("q-title").focus({ preventScroll: true });
    var groups = new Set();
    nodes.forEach(function (n) { if (n.type === "Resolution") groups.add(n.group); });
    var left = groups.size;
    groups.forEach(function (g) { ensureGroup(g, function () { if (--left === 0 && $("queue").hasAttribute("data-open")) renderQueue(); }); });
  }

  // --- search ----------------------------------------------------------------
  var searchIndex = -1, searchTimer = 0;
  function runSearch() {
    var q = norm($("q").value.trim());
    var list = $("q-list");
    searchIndex = -1;
    if (q.length < 2) {
      searchSet = null; searchList = [];
      list.hidden = true; $("q").setAttribute("aria-expanded", "false");
      setEmphasis();
      return;
    }
    if (!normLabels) normLabels = nodes.map(function (n) { return norm(n.label + " " + n.id + " " + n.sector); });
    var hits = [];
    for (var i = 0; i < N; i++) {
      if (!VT[i]) continue;
      var at = normLabels[i].indexOf(q);
      if (at >= 0) hits.push({ i: i, score: (at === 0 ? 0 : 1) * 1000 - (nodes[i].weight || 0) });
    }
    hits.sort(function (a, b) { return a.score - b.score || (nodes[a.i].id < nodes[b.i].id ? -1 : 1); });
    searchList = hits.map(function (x) { return x.i; });
    searchSet = new Set(searchList.slice(0, 500));
    if (selected >= 0) { selected = -1; if ($("panel").hasAttribute("data-open")) openPanel(null); }
    setEmphasis();
    list.replaceChildren();
    if (!hits.length) list.appendChild(h("li", { class: "empty", role: "option", "aria-disabled": "true", text: T.noMatch }));
    hits.slice(0, 8).forEach(function (x, k) {
      var n = nodes[x.i];
      list.appendChild(h("li", { role: "option", id: "q-opt-" + k, "aria-selected": "false",
        on: { mousedown: function (ev) { ev.preventDefault(); pickSearch(x.i); } } },
        [noteDot(x.i), h("span", { class: "txt", text: humanLabel(n) }), h("span", { class: "meta", text: T.cat[catOf(n)] })]));
    });
    list.hidden = false;
    $("q").setAttribute("aria-expanded", "true");
  }
  function pickSearch(i) {
    $("q-list").hidden = true;
    $("q").setAttribute("aria-expanded", "false");
    select(i, { keyboard: true });
  }
  function moveSearch(step) {
    var items = $("q-list").querySelectorAll("li[role=option]:not([aria-disabled])");
    if (!items.length) return;
    searchIndex = (searchIndex + step + items.length) % items.length;
    items.forEach(function (li, k) { li.setAttribute("aria-selected", k === searchIndex ? "true" : "false"); });
    $("q").setAttribute("aria-activedescendant", items[searchIndex].id);
  }

  // --- pointer, wheel and keys -----------------------------------------------
  function hitTest(px, py) {
    var k = cam.k, wx = (px - W / 2) / k + cam.x, wy = (py - H / 2) / (k * TILT) + cam.y;
    var tol = 5 / k, reach = maxSize + tol + 2 / k;
    var c0 = Math.floor((wx - reach) / CELL), c1 = Math.floor((wx + reach) / CELL);
    var r0 = Math.floor((wy - reach) / CELL), r1 = Math.floor((wy + reach) / CELL);
    var best = -1, bestD = Infinity;
    for (var cx = c0; cx <= c1; cx++) for (var cy = r0; cy <= r1; cy++) {
      var cell = grid.get(cx * 65536 + cy);
      if (!cell) continue;
      for (var j = 0; j < cell.length; j++) {
        var i = cell[j];
        if (VT[i] < 0.5 || HIDE[i]) continue;
        var d = Math.hypot(X[i] - wx, (Y[i] - wy) * TILT) - Math.max(R[i], 1.6 / k) - tol;
        if (d <= 0 && d < bestD) { bestD = d; best = i; }
      }
    }
    return best;
  }

  var pointers = new Map(), drag = null, pinch = null;
  function point(ev) { var r = canvas.getBoundingClientRect(); return { x: ev.clientX - r.left, y: ev.clientY - r.top }; }
  canvas.addEventListener("pointerdown", function (ev) {
    canvas.setPointerCapture(ev.pointerId);
    pointers.set(ev.pointerId, point(ev));
    if (pointers.size === 1) { var p = point(ev); drag = { x: p.x, y: p.y, cx: cam.x, cy: cam.y, moved: 0 }; }
    else if (pointers.size === 2) {
      var pts = Array.from(pointers.values());
      var mx = (pts[0].x + pts[1].x) / 2, my = (pts[0].y + pts[1].y) / 2;
      pinch = { d: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1, k: cam.k, wx: (mx - W / 2) / cam.k + cam.x, wy: (my - H / 2) / (cam.k * TILT) + cam.y };
      drag = null;
    }
  });
  canvas.addEventListener("pointermove", function (ev) {
    var p = point(ev);
    if (pointers.has(ev.pointerId)) pointers.set(ev.pointerId, p);
    if (pinch && pointers.size >= 2) {
      var pts = Array.from(pointers.values());
      var d = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
      var mx = (pts[0].x + pts[1].x) / 2, my = (pts[0].y + pts[1].y) / 2, base = fitK();
      camV.x = camV.y = camV.z = 0;
      cam.k = tgt.k = clamp(pinch.k * d / pinch.d, base * 0.5, base * 60);
      cam.x = tgt.x = pinch.wx - (mx - W / 2) / cam.k;
      cam.y = tgt.y = pinch.wy - (my - H / 2) / (cam.k * TILT);
      userMoved = true; kick();
      return;
    }
    if (drag) {
      var dx = p.x - drag.x, dy = p.y - drag.y;
      drag.moved = Math.max(drag.moved, Math.abs(dx) + Math.abs(dy));
      if (drag.moved > 4) {
        canvas.classList.add("dragging");
        cam.x = tgt.x = drag.cx - dx / cam.k; cam.y = tgt.y = drag.cy - dy / (cam.k * TILT); camV.x = camV.y = camV.z = 0;
        para.tx = clamp(para.tx - (p.x - (drag.lx || p.x)) * 0.9, -12, 12); para.ty = clamp(para.ty - (p.y - (drag.ly || p.y)) * 0.9, -12, 12);
        drag.lx = p.x; drag.ly = p.y;
        userMoved = true; hideTip(); kick();
      }
      return;
    }
    var hit = hitTest(p.x, p.y);
    if (hit !== hovered) { hovered = hit; canvas.classList.toggle("over", hit >= 0); kickOverlay(); hoverIntent(hit); }
    if (hit >= 0) showTip(hit, p); else hideTip();
  });
  function endPointer(ev) {
    var wasDrag = drag, p = point(ev);
    pointers.delete(ev.pointerId);
    if (pointers.size < 2) pinch = null;
    if (pointers.size === 0) {
      canvas.classList.remove("dragging");
      drag = null;
      if (wasDrag && wasDrag.moved <= 4 && ev.type === "pointerup") {
        var hit = hitTest(p.x, p.y);
        var onOrb = Math.hypot(p.x - (W / 2 - cam.x * cam.k), p.y - (H / 2 - cam.y * cam.k)) < ORB * 0.9 * cam.k;
        if (hit >= 0) select(hit, { focus: true });
        else if (onOrb) setPreset("all"); // the notebook itself: back to everything
        else { clearSelection(); if ($("queue").hasAttribute("data-open")) openPanel(null); }
        $("side").removeAttribute("data-open");
      }
    }
  }
  canvas.addEventListener("pointerup", endPointer);
  canvas.addEventListener("pointercancel", endPointer);
  canvas.addEventListener("pointerleave", function () { if (!drag) { hovered = -1; hideTip(); kickOverlay(); hoverIntent(-1); } });
  canvas.addEventListener("wheel", function (ev) {
    ev.preventDefault();
    var p = point(ev), unit = ev.deltaMode === 1 ? 16 : ev.deltaMode === 2 ? H : 1;
    zoomAt(p.x, p.y, Math.exp(-ev.deltaY * unit * 0.0016));
  }, { passive: false });
  canvas.addEventListener("dblclick", function (ev) { var p = point(ev); zoomAt(p.x, p.y, 2); });
  canvas.addEventListener("keydown", function (ev) {
    var step = 80 / cam.k;
    if (ev.key === "ArrowLeft") tgt.x -= step;
    else if (ev.key === "ArrowRight") tgt.x += step;
    else if (ev.key === "ArrowUp") tgt.y -= step;
    else if (ev.key === "ArrowDown") tgt.y += step;
    else if (ev.key === "+" || ev.key === "=") { zoomAt(W / 2, H / 2, 1.4); return; }
    else if (ev.key === "-") { zoomAt(W / 2, H / 2, 1 / 1.4); return; }
    else if (ev.key === "0") { fit(); return; }
    else return;
    ev.preventDefault(); userMoved = true; kick();
  });

  var tip = $("tip");
  function showTip(i, p) {
    var n = nodes[i];
    tip.replaceChildren(h("b", { text: humanLabel(n) }), h("span", { text: n.type === "Group" ? T.groupHint : statusText(n) }));
    tip.hidden = false;
    // small and just above the pointer, so the notes around stay in sight
    var x = p.x + 12, y = p.y - tip.offsetHeight - 10, w = tip.offsetWidth;
    if (x + w > W - 8) x = p.x - w - 12;
    if (y < 6) y = p.y + 16;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }
  function hideTip() { tip.hidden = true; }

  // --- wiring ----------------------------------------------------------------
  $("z-in").addEventListener("click", function () { zoomAt(W / 2, H / 2, 1.5); });
  $("z-out").addEventListener("click", function () { zoomAt(W / 2, H / 2, 1 / 1.5); });
  $("z-fit").addEventListener("click", function () { userMoved = false; fit(); });
  $("p-close").addEventListener("click", function () { clearSelection(); canvas.focus({ preventScroll: true }); });
  $("q-close").addEventListener("click", function () { openPanel(null); $("btn-queue").focus(); });
  $("btn-queue").addEventListener("click", function () { if ($("queue").hasAttribute("data-open")) openPanel(null); else openQueue(); });
  $("btn-side").addEventListener("click", function () {
    var side = $("side"), open = !side.hasAttribute("data-open");
    if (open) side.setAttribute("data-open", ""); else side.removeAttribute("data-open");
    $("btn-side").setAttribute("aria-expanded", open ? "true" : "false");
  });
  $("btn-theme").addEventListener("click", function () {
    var dark = root.getAttribute("data-theme") ? root.getAttribute("data-theme") === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    root.setAttribute("data-theme", dark ? "light" : "dark");
    try { localStorage.setItem("lastro-theme", dark ? "light" : "dark"); } catch (e) { /* ignore */ }
    readColors(); kick();
  });
  if (window.matchMedia) window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () { readColors(); kick(); });
  var q = $("q");
  q.addEventListener("input", function () { clearTimeout(searchTimer); searchTimer = setTimeout(runSearch, 110); });
  q.addEventListener("keydown", function (ev) {
    if (ev.key === "ArrowDown") { ev.preventDefault(); moveSearch(1); }
    else if (ev.key === "ArrowUp") { ev.preventDefault(); moveSearch(-1); }
    else if (ev.key === "Enter") {
      ev.preventDefault();
      var pick = searchIndex >= 0 ? searchIndex : 0;
      if (searchList[pick] !== undefined) pickSearch(searchList[pick]);
    } else if (ev.key === "Escape") { q.value = ""; runSearch(); }
  });
  q.addEventListener("blur", function () { setTimeout(function () { $("q-list").hidden = true; q.setAttribute("aria-expanded", "false"); }, 120); });
  doc.addEventListener("keydown", function (ev) {
    var typing = /^(INPUT|SELECT|TEXTAREA)$/.test((ev.target && ev.target.tagName) || "");
    if (ev.key === "/" && !typing) { ev.preventDefault(); q.focus(); return; }
    if (ev.key === "Escape" && !typing) {
      if ($("queue").hasAttribute("data-open")) { openPanel(null); $("btn-queue").focus(); }
      else if (selected >= 0) { clearSelection(); canvas.focus({ preventScroll: true }); }
      else if ($("side").hasAttribute("data-open")) $("side").removeAttribute("data-open");
    }
  });
  window.addEventListener("hashchange", fromHash);
  function fromHash() {
    var ask = /^#ask=([a-z]+)$/.exec(location.hash || ""); // a link to a question: #ask=pending
    if (ask && PRESET_ICONS[ask[1]]) { setPreset(ask[1]); return; }
    var m = /^#node=(.+)$/.exec(location.hash || "");
    if (!m) return;
    var i = byId.get(decodeURIComponent(m[1]));
    if (i !== undefined && i !== selected) select(i, { focus: true });
  }

  // --- every note, as a tree by kind -------------------------------------------
  // The list a person scans: one folder per kind, with its count, opened on demand
  // and filled lazily (150 at a time), so a giant map costs nothing until asked.
  // Pointing at an item lights it on the map; a click flies there.
  var TREE_ORDER = ["rule", "decision", "state", "memory", "reference", "resolution", "source", "agent"];
  var treeGroups = [];
  function buildTree() {
    var box = $("tree"), byCat = {};
    box.replaceChildren();
    treeGroups = [];
    nodes.forEach(function (n, i) {
      if (n.type === "Group" || HIDE[i]) return;
      var c = catOf(n);
      (byCat[c] = byCat[c] || []).push(i);
    });
    TREE_ORDER.forEach(function (c) {
      var list = byCat[c];
      if (!list) return;
      list.sort(function (a, b) {
        return (NPR[b] - NPR[a]) || ((nodes[b].weight || 0) - (nodes[a].weight || 0)) || (humanLabel(nodes[a]) < humanLabel(nodes[b]) ? -1 : 1);
      });
      var count = h("span", { class: "n", text: String(list.length) });
      var head = h("button", { class: "tree-head", type: "button", "aria-expanded": "false" },
        [h("span", { class: "chev", "aria-hidden": "true" }), dot(c), h("span", { class: "name", text: T.groups[c] || c }), count]);
      var ul = h("ul", { class: "tree-list", hidden: true });
      var group = { cat: c, list: list, head: head, ul: ul, count: count, shown: list };
      head.addEventListener("click", function () { openGroup(group, head.getAttribute("aria-expanded") !== "true"); });
      treeGroups.push(group);
      box.appendChild(h("div", { class: "tree-group" }, [head, ul]));
    });
  }
  function openGroup(group, open) {
    group.head.setAttribute("aria-expanded", open ? "true" : "false");
    group.ul.hidden = !open;
    if (open) fillGroup(group, 0);
  }
  function fillGroup(group, from) {
    if (!from) group.ul.replaceChildren();
    var list = group.shown, to = Math.min(list.length, from + 150);
    for (var k = from; k < to; k++) group.ul.appendChild(treeItem(list[k]));
    if (to < list.length) {
      var more = h("li", null, [h("button", { class: "link more", type: "button", text: T.showMore(list.length - to),
        on: { click: function () { more.remove(); fillGroup(group, to); } } })]);
      group.ul.appendChild(more);
    }
  }
  function treeItem(i) {
    var n = nodes[i];
    var mark = NPR[i] >= 2 ? h("span", { class: "dot alert " + (NPR[i] === 3 ? "blocking" : "important"), title: T.prio[NPR[i] === 3 ? "blocking" : "important"] }) : null;
    return h("li", null, [h("button", { class: "tree-item", type: "button", title: humanLabel(n),
      on: {
        click: function () { openFromTree(i); },
        mouseenter: function () { if (VT[i] && !isQueue(i)) hoverIntent(i); },
        mouseleave: function () { hoverIntent(-1); },
        focus: function () { if (VT[i] && !isQueue(i)) hoverIntent(i); },
        blur: function () { hoverIntent(-1); }
      } }, [noteDot(i, FADED[i] ? "faded" : ""), h("span", { class: "txt", text: humanLabel(n) }), mark])]);
  }
  function openFromTree(i) {
    if (isQueue(i)) { // a queue item lives on its notes: go to the first one
      var q = queueEntries().filter(function (e) { return e.id === nodes[i].id; })[0];
      var first = q && (q.about || []).map(function (id) { return byId.get(id); }).filter(function (x) { return x !== undefined; })[0];
      if (first === undefined) for (var j = adjStart[i]; j < adjStart[i + 1]; j++) { var e = adjList[j]; first = ES[e] === i ? EE[e] : ES[e]; break; }
      if (first !== undefined) select(first, { focus: true, keyboard: true });
      return;
    }
    select(i, { focus: true, keyboard: true });
    if (W <= 760) $("side").removeAttribute("data-open");
  }
  function filterTree() {
    var q = norm($("tree-q").value.trim());
    treeGroups.forEach(function (group) {
      group.shown = q.length < 2 ? group.list : group.list.filter(function (i) { return norm(humanLabel(nodes[i])).indexOf(q) >= 0; });
      group.count.textContent = q.length < 2 ? String(group.list.length) : group.shown.length + " / " + group.list.length;
      group.head.parentNode.hidden = q.length >= 2 && !group.shown.length;
      openGroup(group, q.length >= 2 && group.shown.length > 0);
    });
  }

  // --- slices, the queue on the notes, the sentence at the top -------------------
  var SECTOR_NAMES = window.LASTRO_SECTORS || {};
  function sectorName(key) { return SECTOR_NAMES[key] || key; }
  function noteCount() {
    var n = 0;
    nodes.forEach(function (x) { if (x.type === "Group") n += x.weight || 0; else if (NOTE_CATS.indexOf(catOf(x)) >= 0 && x.type !== "Group") n++; });
    return n;
  }
  function queueAbout(i) {
    var near = {};
    for (var j = adjStart[i]; j < adjStart[i + 1]; j++) {
      var e = adjList[j], other = ES[e] === i ? EE[e] : ES[e];
      if (isQueue(other)) near[nodes[other].id] = 1;
    }
    return queueEntries().filter(function (q) { return near[q.id] || (q.about || []).indexOf(nodes[i].id) >= 0; });
  }
  var PROBLEM_KINDS = { conflict: 1, duplicate: 1, newer_memory: 1 };
  // the priority of each queue item lands on the notes it is about, as the ring they wear
  function applyQueue() {
    queueEntries().forEach(function (q) {
      var r = byId.get(q.id), rank = PRIO_RANK[q.priority] || 1;
      var ends = (q.about || []).map(function (id) { return byId.get(id); }).filter(function (x) { return x !== undefined; });
      if (r !== undefined) {
        NPR[r] = Math.max(NPR[r], rank);
        for (var j = adjStart[r]; j < adjStart[r + 1]; j++) { var e = adjList[j]; ends.push(ES[e] === r ? EE[e] : ES[e]); }
      }
      ends.forEach(function (a) {
        if (a === r) return;
        NPR[a] = Math.max(NPR[a], rank);
        if (PROBLEM_KINDS[q.kind]) NPROB[a] = 1;
      });
    });
    ALERTS = [];
    for (var x = 0; x < N; x++) if (NPR[x] >= 2 && !isQueue(x)) ALERTS.push(x);
    summarise();
    buildTree(); // the folders show what blocks first, with its ring
    if (filters.pending || filters.state === "conflict") applyFilters();
    kick();
  }
  function summarise() {
    var waiting = 0, blocking = 0;
    nodes.forEach(function (n, i) {
      if (n.type !== "Resolution" || !((n.flags || []).indexOf("pending") >= 0 || NPR[i])) return;
      waiting++;
      if (NPR[i] === 3) blocking++;
    });
    // the numbers are the words that matter in the sentence: they carry the weight
    var part = function (n, key) { return h("span", null, [h("b", { text: String(n) }), T.parts[key][n === 1 ? 0 : 1]]); };
    var dotSep = function () { return h("span", { class: "sep", "aria-hidden": "true", text: "·" }); };
    var summary = $("summary");
    summary.replaceChildren(part(noteCount(), "notes"));
    if (waiting) summary.append(dotSep(), part(waiting, "waiting"));
    if (blocking) summary.append(h("span", { class: "warn" }, [h("b", { text: String(blocking) }), T.parts.blocking[blocking === 1 ? 0 : 1]]));
    $("queue-count").textContent = String(waiting);
  }

  // --- start -----------------------------------------------------------------
  nodes = G.nodes.slice();
  edges = G.edges.slice();
  // A queue item is not drawn: it becomes a line between the notes it is about
  // (shown only when a question or a click asks for it) and a ring on each of them.
  (function pairLines() {
    var types = new Map(), about = new Map();
    nodes.forEach(function (n) { types.set(n.id, n.type); });
    edges.forEach(function (e) {
      if (e.type !== "ABOUT" || types.get(e.source) !== "Resolution") return;
      if (!about.has(e.source)) about.set(e.source, []);
      about.get(e.source).push(e.target);
    });
    about.forEach(function (ends, rid) {
      for (var k = 1; k < ends.length; k++) {
        edges.push({ id: "pair:" + rid + ":" + k, source: ends[0], target: ends[k], type: "PAIR", state: "normal", queue: rid });
      }
    });
  })();
  assignFamilies(nodes);
  rebuild();
  computeHubs();
  rich = N <= 4000; // a giant map starts flat: one fill per note, no sprites
  root.setAttribute("data-quality", rich ? "rich" : "flat");
  for (var i0 = 0; i0 < N; i0++) { VT[i0] = V0[i0] = VC[i0] = HIDE[i0] ? 0 : 1; }
  openPanel(null);
  buildControls();
  buildLegend();
  buildKey();
  $("tree-q").setAttribute("placeholder", T.treeFilter);
  $("tree-q").addEventListener("input", function () { clearTimeout(treeTimer); treeTimer = setTimeout(filterTree, 120); });
  var treeTimer = 0;
  applyFilters();
  buildTree();
  for (i0 = 0; i0 < N; i0++) { V0[i0] = VC[i0] = VT[i0]; VS[i0] = 0; } // the opening below does the arriving

  // the opening: rings bloom from the centre out and round from the top; then
  // the names. No line is drawn until a question asks for one. Frame 0 is
  // never empty: the laws are already arriving.
  entryT0 = clock();

  for (i0 = 0; i0 < N; i0++) {
    // the map opens from the notebook outwards: the orb, then each note by its distance from it
    var reachOf = Math.hypot(X[i0], Y[i0]) / Math.max(1, rFit);
    ENT[i0] = entryT0 + 0.08 + Math.min(1, reachOf) * 0.7 + ANG[i0] * 0.06;
  }
  entranceEnd = entryT0 + 0.08 + 0.7 + 0.06 + 0.62;
  edgesIn = { at: entryT0 + ENTRY.edgesAt, len: ENTRY.edgesFor };
  labelsAt = entryT0 + Math.min(ENTRY.labelsAt, entranceEnd - entryT0 - 0.2);
  schedule(Math.max(entranceEnd, labelsAt + 0.3));

  $("notebook").textContent = G.notebook;
  doc.title = "Lastro \u00b7 " + G.notebook;
  summarise();
  canvas.setAttribute("aria-label", T.canvasLabel(noteCount()));
  // the queue's detail is small and says what blocks: it comes at once, not on a click
  var queueGroups = new Set();
  nodes.forEach(function (n) { if (n.type === "Resolution") queueGroups.add(n.group); });
  queueGroups.forEach(function (g) { ensureGroup(g, applyQueue); });

  resize();
  cam.k = tgt.k * 0.88; // the camera arrives with the rings and settles on its spring
  var t0 = performance.now();
  updateValues(t0 / 1000);
  draw(t0);
  root.setAttribute("data-draw-ms", (performance.now() - t0).toFixed(1));
  root.setAttribute("data-first-draw-ms", String(Math.round(performance.now())));
  root.setAttribute("data-nodes", String(N));
  root.setAttribute("data-edges", String(E));
  if (performance.memory) root.setAttribute("data-js-heap-mb", (performance.memory.usedJSHeapSize / 1048576).toFixed(1));
  kick();
  if (window.ResizeObserver) new ResizeObserver(function () { resize(); }).observe($("stage"));
  else window.addEventListener("resize", resize);
  fromHash();
})();
