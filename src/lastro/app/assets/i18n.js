// The words of the screens, in English and Portuguese. Short on purpose: icons carry the rest.

const STRINGS = {
  en: {
    decisions: "Decisions", reader: "Reader", map: "Map", readOnly: "Read only", theme: "Light or dark", demo: "Invented notebook",
    waiting: (n) => (n === 1 ? "1 waits for you" : `${n} wait for you`), blocking: (n) => `${n} blocking`,
    cardsItems: (c, i, b) => `${c} ${c === 1 ? "card" : "cards"} · ${i} ${i === 1 ? "item" : "items"}${b ? ` (${b} blocking)` : ""}: twin items share one card`,
    nothing: "Nothing waits for you", nothingHint: "Every item is decided. Your agents read the answers on their next round.",
    all: "All", prio: { blocking: "Blocking", important: "Important", can_wait: "Can wait" },
    groups: { blocking: "Blocking", important: "Important", can_wait: "Can wait" },
    showGroup: (n) => `Show ${n}`, hideGroup: "Hide",
    filters: { blocking: "Blocking", conflict: "Conflict", replaced: "Replaced", duplicate: "Repeated", memory: "Memory" },
    kinds: { conflict: "Conflict", superseded_cited: "Replaced", stale_copy: "Old copy", newer_memory: "Newer memory", duplicate: "Repeated", undated: "Undated" },
    keeps: "stays", openFile: "Open in the file", later: "Later", opinion: "Your view (optional)",
    editText: "The text that should be in the file", confirmEdit: "Record", cancel: "Cancel",
    proposal: "Lastro's proposal", decided: (label) => `Decided: ${label}`, deferred: "Left for later", undo: "Undo",
    failed: "Not recorded", retry: "Try again", line: "line", copies: (n) => `${n} copies`,
    side: { always: "read always", on_task: "read for a task", on_demand: "only linked", unreached: "nobody reads" },
    cat: { rule: "Rule", decision: "Decision", state: "State", memory: "Memory", source: "File", agent: "Agent", reference: "Research" },
    status: { active: "in force", superseded: "replaced", archived: "archived", draft: "draft", under_review: "under review" },
    // reader
    searchNotes: "Search notes", noFile: "Pick a note", noFileHint: "Or start where something waits for you:",
    read: "Read", edit: "Edit", save: "Save", review: "Check the change", write: "Write to the file", back: "Back to editing",
    saved: "Saved", unchanged: "Nothing changed", changed: (n) => (n === 1 ? "1 line changed" : `${n} lines changed`),
    conflictDisk: "The file changed on disk. Open it again and redo the edit.", reload: "Open again",
    notWritable: "Lastro does not write here", frontmatter: "Properties",
    knows: "What Lastro knows", readers: "Who reads it", nobodyReads: "No agent loads this file", noFacts: "No rule, decision or memory read on these lines",
    decide: "Decide", seeOnMap: "See on the map", files: "Notes", facts: "Facts", leave: "Leave without saving?",
    memoryRoot: "agent memory", notebookRoot: "notebook", loading: "Loading", empty: "Empty",
    // map
    holds: "What holds", agents: "What each agent reads", conflicts: "Where notes disagree", more: "More",
    everything: "Everything", heaviest: "Which rule weighs most", behind: "What was left behind", pending: "What waits for me",
    openReader: "Open in the reader", close: "Close", weight: "weight", noSource: "This node has no file of its own",
    // errors
    offline: "The local server is not answering. Is `lastro app` still running?", errorTitle: "Something failed",
    noteDrawer: "The note beside the decision", openReaderFull: "Open in the Reader (full screen)", decideLater: "Decide later", answers: "Answers", suggested: "Suggested", option: "Option", otherLabel: "Your answer: the text that should be in the file", otherPlaceholder: "Write the rule as it should read", recordThis: "Record this answer", filter: "Filter",
    // qa-telas
    darkTheme: "Dark theme", trail: "Trail", searchByName: "Search by name", searchNone: "No note with that name", clearSearch: "Clear the search",
    fileErr: { gone: "This file is not there any more.", notebook: "This notebook is not part of the workspace.", outside: "This file leaves its notebook.",
      excluded: "The notebook's profile leaves this file out.", notNote: "Only Markdown and text notes open here.", large: "This note is too large to open here.",
      encoding: "This file is not UTF-8 text.", path: "This path does not name a note.", readOnly: "Read only: nothing is written." },
    // qa-decisoes
    ruleText: "New text of the rule", textKept: "New text kept. It goes into the file when you apply.",
    key: (k) => `Key ${k}`,
    // qa2-telas
    textKeptAt: (p) => `New text kept. It goes into ${p} when you apply.`,
    textKeptBelow: (p) => `New text kept. It goes below ${p} when you apply.`,
    textKeptEither: (a, b) => `New text kept. It goes into ${a} or ${b} when you apply.`,
    onlyNote: "Only this note", seeAll: "See all", noteDone: "Nothing else waits on this note",
    // qa3-telas
    onNote: "On this note",
    // qa5-telas
    sameRule: "Same rule in another file",
    // F3 (QA-2026-12-10): side panels, new rule
    gripTree: "Width of the files", gripFacts: "Width of the panel", gripNote: "Width of the note",
    foldTree: "Files", foldFacts: "What Lastro knows", foldNote: "Fold the note", unfoldNote: "Show the note",
    newRule: "New rule", ruleNotebook: "Notebook", ruleLabel: "The rule", rulePlaceholder: "What to do, in one sentence",
    ruleSave: "Save as draft", ruleSaved: (nb) => `Draft saved in ${nb}. It holds only once you approve it.`,
    ruleExists: "This rule is already in the notebook. Nothing was written.",
    // F1 (QA 10/12): the map's own menu on the right button
    ctxMenu: "Map menu", ctxOpen: "Open note", ctxDecisions: "See this note's decisions", ctxNeighbours: "Focus on its neighbours",
    ctxCopy: "Copy path", ctxCopied: "Path copied", ctxNewRuleNear: "New rule tied to this note", ctxNewRule: "New rule",
    ctxCenter: "Center the map", ctxKey: "Show or hide the legend", ctxShowContext: "Show files and agents", ctxHideContext: "Hide files and agents",
  },
  pt: {
    decisions: "Decisões", reader: "Leitor", map: "Mapa", readOnly: "Só leitura", theme: "Claro ou escuro", demo: "Caderno fictício",
    waiting: (n) => (n === 1 ? "1 espera você" : `${n} esperam você`), blocking: (n) => (n === 1 ? "1 bloqueante" : `${n} bloqueantes`),
    cardsItems: (c, i, b) => `${c} ${c === 1 ? "cartão" : "cartões"} · ${i} ${i === 1 ? "item" : "itens"}${b ? ` (${b} ${b === 1 ? "bloqueante" : "bloqueantes"})` : ""}: itens gêmeos dividem um cartão`,
    nothing: "Nada espera você", nothingHint: "Tudo decidido. Seus agentes leem as respostas na próxima rodada.",
    all: "Todas", prio: { blocking: "Bloqueante", important: "Importante", can_wait: "Pode esperar" },
    groups: { blocking: "Bloqueantes", important: "Importantes", can_wait: "Podem esperar" },
    showGroup: (n) => `Mostrar ${n}`, hideGroup: "Esconder",
    filters: { blocking: "Bloqueantes", conflict: "Conflito", replaced: "Substituída", duplicate: "Repetida", memory: "Memória" },
    kinds: { conflict: "Conflito", superseded_cited: "Substituída", stale_copy: "Cópia antiga", newer_memory: "Memória mais nova", duplicate: "Repetida", undated: "Sem data" },
    keeps: "fica", openFile: "Abrir no arquivo", later: "Depois", opinion: "Sua opinião (opcional)",
    editText: "O texto que deve ficar no arquivo", confirmEdit: "Gravar", cancel: "Cancelar",
    proposal: "Proposta do Lastro", decided: (label) => `Decidido: ${label}`, deferred: "Ficou para depois", undo: "Desfazer",
    failed: "Não foi gravado", retry: "Tentar de novo", line: "linha", copies: (n) => `${n} cópias`,
    side: { always: "lida sempre", on_task: "lida por tarefa", on_demand: "só por link", unreached: "ninguém lê" },
    cat: { rule: "Regra", decision: "Decisão", state: "Estado", memory: "Memória", source: "Arquivo", agent: "Agente", reference: "Pesquisa" },
    status: { active: "em vigor", superseded: "substituída", archived: "arquivada", draft: "rascunho", under_review: "em revisão" },
    searchNotes: "Buscar notas", noFile: "Escolha uma nota", noFileHint: "Ou comece onde algo espera você:",
    read: "Ler", edit: "Editar", save: "Salvar", review: "Conferir a mudança", write: "Gravar no arquivo", back: "Voltar a editar",
    saved: "Salvo", unchanged: "Nada mudou", changed: (n) => (n === 1 ? "1 linha mudou" : `${n} linhas mudaram`),
    conflictDisk: "O arquivo mudou no disco. Abra de novo e refaça a edição.", reload: "Abrir de novo",
    notWritable: "O Lastro não grava aqui", frontmatter: "Propriedades",
    knows: "O que o Lastro sabe", readers: "Quem lê", nobodyReads: "Nenhum agente carrega este arquivo", noFacts: "Nenhuma regra, decisão ou memória lida nestas linhas",
    decide: "Decidir", seeOnMap: "Ver no mapa", files: "Notas", facts: "Fatos", leave: "Sair sem salvar?",
    memoryRoot: "memória de agente", notebookRoot: "caderno", loading: "Carregando", empty: "Vazio",
    holds: "O que vale", agents: "O que cada agente lê", conflicts: "Onde há conflito", more: "Mais",
    everything: "Tudo", heaviest: "Qual regra pesa mais", behind: "O que ficou para trás", pending: "O que espera por mim",
    openReader: "Abrir no leitor", close: "Fechar", weight: "peso", noSource: "Este ponto não tem arquivo próprio",
    offline: "O servidor local não responde. O `lastro app` ainda está aberto?", errorTitle: "Algo falhou",
    noteDrawer: "A nota ao lado da decisão", openReaderFull: "Abrir no Leitor (tela cheia)", decideLater: "Decidir depois", answers: "Respostas", suggested: "Sugerida", option: "Opção", otherLabel: "Sua resposta: o texto que deve ficar no arquivo", otherPlaceholder: "Escreva a regra como ela deve ficar", recordThis: "Gravar esta resposta", filter: "Filtro",
    // qa-telas
    darkTheme: "Tema escuro", trail: "Trilha", searchByName: "Buscar pelo nome", searchNone: "Nenhuma nota com esse nome", clearSearch: "Limpar a busca",
    fileErr: { gone: "Este arquivo não existe mais.", notebook: "Este caderno não faz parte do espaço de trabalho.", outside: "Este arquivo sai do caderno.",
      excluded: "O perfil do caderno deixa este arquivo de fora.", notNote: "Só notas em Markdown ou texto abrem aqui.", large: "Esta nota é grande demais para abrir aqui.",
      encoding: "Este arquivo não é texto UTF-8.", path: "Este caminho não aponta para uma nota.", readOnly: "Só leitura: nada é gravado." },
    // qa-decisoes
    ruleText: "Texto novo da regra", textKept: "Texto novo guardado. Entra no arquivo quando você aplicar.",
    key: (k) => `Tecla ${k}`,
    // qa2-telas
    textKeptAt: (p) => `Texto novo guardado. Entra em ${p} quando você aplicar.`,
    textKeptBelow: (p) => `Texto novo guardado. Entra abaixo de ${p} quando você aplicar.`,
    textKeptEither: (a, b) => `Texto novo guardado. Entra em ${a} ou em ${b} quando você aplicar.`,
    onlyNote: "Só desta nota", seeAll: "Ver todas", noteDone: "Nada mais espera nesta nota",
    // qa3-telas
    onNote: "Nesta nota",
    // qa5-telas
    sameRule: "Mesma regra em outro arquivo",
    // F3 (QA-2026-12-10): laterais, nova regra
    gripTree: "Largura dos arquivos", gripFacts: "Largura do painel", gripNote: "Largura da nota",
    foldTree: "Arquivos", foldFacts: "O que o Lastro sabe", foldNote: "Recolher a nota", unfoldNote: "Mostrar a nota",
    newRule: "Nova regra", ruleNotebook: "Caderno", ruleLabel: "A regra", rulePlaceholder: "O que fazer, em uma frase",
    ruleSave: "Guardar rascunho", ruleSaved: (nb) => `Rascunho guardado em ${nb}. Só vale depois que você aprovar.`,
    ruleExists: "Essa regra já está no caderno. Nada foi gravado.",
    // F1 (QA 10/12): o menu do próprio mapa no botão direito
    ctxMenu: "Menu do mapa", ctxOpen: "Abrir nota", ctxDecisions: "Ver decisões desta nota", ctxNeighbours: "Focar nos vizinhos",
    ctxCopy: "Copiar caminho", ctxCopied: "Caminho copiado", ctxNewRuleNear: "Nova regra ligada a esta nota", ctxNewRule: "Nova regra",
    ctxCenter: "Centralizar mapa", ctxKey: "Mostrar ou esconder a legenda", ctxShowContext: "Mostrar arquivos e agentes", ctxHideContext: "Esconder arquivos e agentes",
  },
};

let lang = "en";

export function setLang(value) {
  lang = value === "pt" ? "pt" : "en";
  document.documentElement.lang = lang === "pt" ? "pt-BR" : "en";
}

export function getLang() {
  return lang;
}

export function t(key, ...args) {
  const value = key.split(".").reduce((obj, part) => (obj ? obj[part] : undefined), STRINGS[lang]);
  if (typeof value === "function") return value(...args);
  return value === undefined ? key.split(".").pop() : value;
}

// --- static demo (static-api.js): the notice of the page that runs with no server ----------------------
Object.assign(STRINGS.en, { staticDemo: "Live demo · changes stay in this tab", staticDemoShort: "Live demo" });
Object.assign(STRINGS.pt, { staticDemo: "Demo ao vivo · as mudanças ficam nesta aba", staticDemoShort: "Demo ao vivo" });
