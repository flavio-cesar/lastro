/* Every word the graph shows, in English and Portuguese, and the icon paths.
 * Icons are constant markup (never data): they go in with innerHTML. */

export const STRINGS = {
  en: {
    filters: "Filters", search: "Search the map", searchPh: "Search the map",
    queue: "Queue", theme: "Light or dark", ask: "Ask the map", howToRead: "How to read it", filter: "Filter", reset: "Show everything",
    kind: "Kind", readMode: "How agents read it", agent: "Agent", state: "Situation", minWeight: "Weighs at least",
    pendingOnly: "Only what waits for a decision", allLinks: "Show every link",
    zoomIn: "Zoom in", zoomOut: "Zoom out", fit: "See the whole map", close: "Close",
    queueKicker: "Read only", queueKickerApp: "Queue", queueTitle: "Waiting for your decision",
    presets: [["all", "Everything"], ["holds", "What holds here?"], ["always", "What is always read?"], ["heaviest", "Which rule weighs most?"],
      ["conflict", "Where do notes disagree?"], ["behind", "What was left behind?"], ["pending", "What waits for me?"]],
    notes: function (n) { return n + (n === 1 ? " note" : " notes"); },
    showing: function (a, b) { return a === b ? "All " + b + " on the map are shown" : a + " of the " + b + " on the map are shown"; },
    cat: { rule: "Rule", decision: "Decision", state: "State", memory: "Memory", reference: "Research", source: "File", agent: "Agent", resolution: "Open question", other: "Other" },
    modes: { always: "Always read", on_task: "Read for a task", on_demand: "Only when asked", unreached: "No agent reaches it", none: "Not set" },
    states: { all: "Everything", holds: "Holds now", out: "No longer holds", conflict: "In conflict", stale: "Out of date", behind: "Left behind" },
    everyAgent: "Every agent",
    moreFilters: "More filters", showContext: "Show files and agents",
    parts: { notes: [" note", " notes"], waiting: [" waiting for you", " waiting for you"], blocking: [" blocking", " blocking"] },
    legend: { ring: "Outline: always read", blocking: "Red ring: blocks you, decide first", important: "Amber ring: important, waits for you",
      faded: "Faded: no longer holds", context: "Files and agents stay hidden until a question or a click needs them." },
    inQueue: "In the queue", pairedIn: "in the queue with", tree: "Every note", treeFilter: "Filter the list",
    groups: { rule: "Rules", decision: "Decisions", state: "States", memory: "Memories", reference: "Research", resolution: "Queue", source: "Files", agent: "Agents" },
    showMore: function (n) { return "Show " + n + " more"; },
    weightOf: function (n) { return "weight " + n; },
    whyWeighs: function (n) { return "Why it weighs " + n; },
    line: "line", date: "Date", decidedBy: "Decided by", readBy: "Read by", subject: "Subject",
    history: "History", links: "Connected to", loading: "Loading the detail", noDetail: "This export has no detail for this note.",
    openGroup: function (n) { return "Put the " + n + " notes on the map"; }, closeGroup: "Close the group",
    groupOpen: function (n) { return n + " notes are on the map, at the outer edge."; }, groupHint: "Click to open",
    backToQueue: "Back to the queue",
    prio: { blocking: "Blocking", important: "Important", can_wait: "Can wait" },
    qkind: { conflict: "Conflict", stale_copy: "Old copy", superseded_cited: "Replaced, still cited", newer_memory: "Newer memory", duplicate: "Duplicate", undated: "No date" },
    queueEmpty: "Nothing waits for a decision.",
    openFile: "open in the file", decide: "Decide", decideInApp: "decide in the app",
    decideHint: "Open this notebook with the Lastro app to decide in one click.",
    reads: "Reads at start", readsNone: "Loads nothing at start.",
    files: function (n) { return n + (n === 1 ? " file" : " files"); },
    tokens: function (n) { return n >= 1000 ? (n / 1000).toFixed(n >= 10000 ? 0 : 1) + "k" : String(n); },
    tokensTitle: function (n) { return n + " tokens"; },
    status: { in_force: "holds", revoked: "revoked", suspended: "suspended", superseded: "replaced", proposed: "proposed", unknown: "unknown", open: "open" },
    rel: { MENTIONED_IN: "mentioned in", SUPERSEDES: "replaces", CONFLICTS_WITH: "disagrees with", ABOUT: "about", LOADS: "loads", CITES: "cites",
      SUMMARIZED_IN: "summarised in", DERIVES_FROM: "comes from", NEXT_READ: "read next" },
    relIn: { MENTIONED_IN: "mentions", SUPERSEDES: "replaced by", CONFLICTS_WITH: "disagrees with", ABOUT: "open question", LOADS: "loaded by", CITES: "cited by",
      SUMMARIZED_IN: "summarises", DERIVES_FROM: "source of", NEXT_READ: "read before" },
    suspect: "may disagree with",
    noData: "The map data did not load (data/skeleton.js). Run lastro graph again to write this folder.",
    noCanvas: "This browser cannot draw the map.",
    canvasLabel: function (n) { return "Map of " + n + " notes. Use the search box, the questions on the left or the queue to reach a note with the keyboard."; },
    none: "none", noMatch: "Nothing found",
    key: { law: "Rule", rest: "Decision, state, memory", weigh: "Bigger and brighter: weighs more", colour: "Each colour is one subject",
      lead: "Around the notebook", leadRest: ", one community per subject; the heavy notes lead each one." },
    // qa-mapa
    canvasLabelApp: function (n) { return "Map of " + n + " notes. Use the search box, the questions at the top or the queue to reach a note with the keyboard."; },
    // qa3-mapa
    inNotebook: "in the notebook",
    // qa5-mapa
    mapRegion: "Map",
    // qa10-f2 (symbols, key, ranking, left behind)
    f2File: "File", f2Behind: "Nothing was left behind: every note still holds.",
    f2RankTitle: "Which rule weighs most?", f2RankCount: function (n) { return n + (n === 1 ? " rule that holds" : " rules that hold"); }
  },
  pt: {
    filters: "Filtros", search: "Buscar no mapa", searchPh: "Buscar no mapa",
    queue: "Fila", theme: "Claro ou escuro", ask: "Pergunte ao mapa", howToRead: "Como ler", filter: "Filtrar", reset: "Mostrar tudo",
    kind: "Tipo", readMode: "Como os agentes leem", agent: "Agente", state: "Situação", minWeight: "Peso mínimo",
    pendingOnly: "Só o que espera decisão", allLinks: "Mostrar todas as ligações",
    zoomIn: "Aproximar", zoomOut: "Afastar", fit: "Ver o mapa inteiro", close: "Fechar",
    queueKicker: "Só leitura", queueKickerApp: "Fila", queueTitle: "Esperando a sua decisão",
    presets: [["all", "Tudo"], ["holds", "O que vale aqui?"], ["always", "O que é sempre lido?"], ["heaviest", "Qual regra pesa mais?"],
      ["conflict", "Onde há conflito?"], ["behind", "O que ficou para trás?"], ["pending", "O que espera por mim?"]],
    notes: function (n) { return n + (n === 1 ? " anotação" : " anotações"); },
    showing: function (a, b) { return a === b ? "Aparecem todas as " + b + " do mapa" : "Aparecem " + a + " das " + b + " do mapa"; },
    cat: { rule: "Regra", decision: "Decisão", state: "Estado", memory: "Memória", reference: "Pesquisa", source: "Arquivo", agent: "Agente", resolution: "Pendência", other: "Outro" },
    modes: { always: "Sempre lida", on_task: "Lida por tarefa", on_demand: "Só quando pedem", unreached: "Nenhum agente chega", none: "Sem modo" },
    states: { all: "Tudo", holds: "Vale agora", out: "Não vale mais", conflict: "Em conflito", stale: "Vencido", behind: "Ficou para trás" },
    everyAgent: "Todos os agentes",
    moreFilters: "Mais filtros", showContext: "Mostrar arquivos e agentes",
    parts: { notes: [" anotação", " anotações"], waiting: [" esperando você", " esperando você"], blocking: [" bloqueante", " bloqueantes"] },
    legend: { ring: "Contorno: sempre lida", blocking: "Anel vermelho: trava você, decida primeiro", important: "Anel âmbar: importante, espera você",
      faded: "Apagada: não vale mais", context: "Arquivos e agentes ficam escondidos até uma pergunta ou um clique precisar deles." },
    inQueue: "Na fila", pairedIn: "na fila com", tree: "Todas as anotações", treeFilter: "Filtrar a lista",
    groups: { rule: "Regras", decision: "Decisões", state: "Estados", memory: "Memórias", reference: "Pesquisas", resolution: "Fila", source: "Arquivos", agent: "Agentes" },
    showMore: function (n) { return "Mostrar mais " + n; },
    weightOf: function (n) { return "peso " + n; },
    whyWeighs: function (n) { return "Por que pesa " + n; },
    line: "linha", date: "Data", decidedBy: "Quem decidiu", readBy: "Quem lê", subject: "Assunto",
    history: "Linha do tempo", links: "Ligada a", loading: "Carregando o detalhe", noDetail: "Esta exportação não tem detalhe desta anotação.",
    openGroup: function (n) { return "Abrir as " + n + " no mapa"; }, closeGroup: "Fechar o grupo",
    groupOpen: function (n) { return n + " anotações estão no mapa, na borda."; }, groupHint: "Clique para abrir",
    backToQueue: "Voltar para a fila",
    prio: { blocking: "Bloqueante", important: "Importante", can_wait: "Pode esperar" },
    qkind: { conflict: "Conflito", stale_copy: "Cópia velha", superseded_cited: "Substituída, ainda citada", newer_memory: "Memória mais nova", duplicate: "Duplicada", undated: "Sem data" },
    queueEmpty: "Nada espera decisão.",
    openFile: "abrir no arquivo", decide: "Decidir", decideInApp: "decidir no app",
    decideHint: "Abra este caderno no app do Lastro para decidir com um clique.",
    reads: "Lê ao começar", readsNone: "Não carrega nada ao começar.",
    files: function (n) { return n + (n === 1 ? " arquivo" : " arquivos"); },
    tokens: function (n) { return n >= 1000 ? (n / 1000).toFixed(n >= 10000 ? 0 : 1).replace(".", ",") + " mil" : String(n); },
    tokensTitle: function (n) { return n + " tokens"; },
    status: { in_force: "vale", revoked: "revogada", suspended: "suspensa", superseded: "substituída", proposed: "proposta", unknown: "sem situação", open: "aberta" },
    rel: { MENTIONED_IN: "citada em", SUPERSEDES: "substitui", CONFLICTS_WITH: "discorda de", ABOUT: "sobre", LOADS: "carrega", CITES: "cita",
      SUMMARIZED_IN: "resumida em", DERIVES_FROM: "nasceu de", NEXT_READ: "lida depois" },
    relIn: { MENTIONED_IN: "cita", SUPERSEDES: "substituída por", CONFLICTS_WITH: "discorda de", ABOUT: "pendência", LOADS: "carregado por", CITES: "citado por",
      SUMMARIZED_IN: "resume", DERIVES_FROM: "origem de", NEXT_READ: "lida antes" },
    suspect: "talvez discorde de",
    noData: "Os dados do mapa não carregaram (data/skeleton.js). Rode lastro graph de novo para escrever esta pasta.",
    noCanvas: "Este navegador não consegue desenhar o mapa.",
    canvasLabel: function (n) { return "Mapa de " + n + " anotações. Use a busca, as perguntas à esquerda ou a fila para chegar a uma anotação pelo teclado."; },
    none: "nenhum", noMatch: "Nada encontrado",
    key: { law: "Regra", rest: "Decisão, estado, memória", weigh: "Maior e mais clara: pesa mais", colour: "Cada cor é um assunto",
      lead: "Em volta do caderno", leadRest: ", uma comunidade por assunto; as notas mais pesadas lideram cada uma." },
    // qa-mapa
    canvasLabelApp: function (n) { return "Mapa de " + n + " anotações. Use a busca, as perguntas no topo ou a fila para chegar a uma anotação pelo teclado."; },
    // qa3-mapa
    inNotebook: "no caderno",
    // qa5-mapa
    mapRegion: "Mapa",
    // qa10-f2 (símbolos, legenda, ranking, ficou para trás)
    f2File: "Arquivo", f2Behind: "Nenhuma nota ficou para trás: todas ainda valem.",
    f2RankTitle: "Qual regra pesa mais?", f2RankCount: function (n) { return n + (n === 1 ? " regra que vale" : " regras que valem"); }
  }
};

// An icon is a symbol of the brand sprite (lastro/brand/icons.svg, "i-..."), or a path
// where the sprite has none. The static page carries the symbols it uses inline
// (export.py); the app points `icons` at the sprite file.
export const PRESET_ICONS = {
  all: "i-show-map", holds: "i-ok", always: "i-reader", heaviest: "i-law", conflict: "i-conflict", behind: "i-superseded", pending: "i-decisions"
};
export const ICONS = {
  file: "i-file", open: "i-open-reader", decide: "i-decision", eye: "i-reader", blocking: "i-blocking", important: "i-important",
  folder: '<path d="M3.5 7.5v11h17v-9h-8.5l-2-2.5h-6.5z"/>',
  date: '<rect x="4" y="5.5" width="16" height="14" rx="2"/><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4"/>',
  person: '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5"/>',
  tag: '<path d="M3.5 12.5V4.5h8l9 9-8 8z"/><circle cx="8" cy="9" r="1.4"/>',
  wait: '<path d="M12 4.5l7.5 7.5-7.5 7.5L4.5 12z"/>'
};

export function iconSvg(sprite, icon, cls) {
  var body = icon.indexOf("i-") === 0 ? '<use href="' + sprite + "#" + icon + '"/>' : icon;
  return '<svg viewBox="0 0 24 24" aria-hidden="true"' + (cls ? ' class="' + cls + '"' : "") + ">" + body + "</svg>";
}
