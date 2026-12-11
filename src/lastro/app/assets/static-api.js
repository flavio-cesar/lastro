// The app with no server: the static demo (src/lastro/app/static_export.py) puts
// <meta name="lastro-static" content="static-data/"> in index.html and saves every answer of the
// invented notebook there as JSON. api.js then asks here instead of /api/.
//
// What changes something (a decision, a saved note, a new rule) changes only this tab's copy:
// the card leaves, the note keeps its new text, until the page is loaded again. Nothing is sent.

const META = typeof document !== "undefined" ? document.querySelector('meta[name="lastro-static"]') : null;
export const STATIC = !!META;
const BASE = META ? new URL(META.getAttribute("content") || "static-data/", document.baseURI) : null;

const loaded = new Map();
function load(name) {
  if (!loaded.has(name)) {
    loaded.set(name, fetch(new URL(name, BASE), { cache: "no-cache" }).then(async (res) => {
      if (!res.ok) throw fail(res.status, "not found", name);
      return res.json();
    }).catch((err) => { loaded.delete(name); throw err.status ? err : fail(0, "offline", String(err && err.message || err)); }));
  }
  return loaded.get(name);
}

function fail(status, title, detail) { return { status, title, detail }; }
const copy = (value) => (value === undefined || value === null ? value : JSON.parse(JSON.stringify(value)));

// this tab's own state: the queue, the decided count, the notes as edited here
const live = { queue: null, decided: null, notes: new Map() };

async function queue() {
  if (!live.queue) {
    const [q, s] = await Promise.all([load("queue.json"), load("state.json")]);
    if (!live.queue) { live.queue = copy(q); live.decided = s.counts.decided; }
  }
  return live.queue;
}

function counts(items) {
  const waiting = items.length;
  return { waiting, blocking: items.filter((c) => c.priority === "blocking").length,
    important: items.filter((c) => c.priority === "important").length, decided: live.decided };
}

async function mapOf(nb) {
  const index = await load("index.json");
  const name = index.maps[nb];
  if (!name) throw fail(404, "unknown notebook", "give a notebook with a map");
  return load(name);
}

async function note(path) {
  if (live.notes.has(path)) return live.notes.get(path);
  const files = await load("files.json");
  if (!files[path]) throw fail(404, "not found", "no such note: " + path);
  return files[path];
}

async function sha256(text) {
  try {
    const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
    return [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, "0")).join("");
  } catch (e) {
    return "tab-" + Date.now().toString(16);
  }
}

const EFFECTS = { approve: "approved", invert: "inverted", keep_both: "kept_both", defer: "deferred", edit: "edited", refuse: "refused" };

async function decide(body) {
  const q = await queue();
  const at = q.items.findIndex((c) => c.id === body.item);
  if (at < 0 || !EFFECTS[body.effect]) throw fail(409, "not recorded", `${body.item} waits for no answer`);
  const card = q.items[at];
  const previous = card.status || "open";
  if (body.effect === "defer") {
    // "Later": the card still waits, at the end of its group (decisoes.js later())
    q.items.splice(at, 1);
    card.status = "deferred";
    let end = -1;
    q.items.forEach((c, k) => { if (c.priority === card.priority) end = k; });
    q.items.splice(end + 1, 0, card);
  } else {
    q.items.splice(at, 1);
    live.decided += 1;
  }
  q.counts = counts(q.items);
  return { item: card.id, items: [card.id, ...(card.twins || [])], skipped: [], status: EFFECTS[body.effect], previous,
    decided_by: "you", decided_on: new Date().toISOString().slice(0, 10), counts: copy(q.counts) };
}

async function save(body) {
  const before = await note(body.path);
  if (body.sha256 !== before.sha256) throw fail(409, "changed on disk", "the note changed since it was read");
  if (body.text === before.text) return { path: body.path, sha256: before.sha256, changed: false, backup: null };
  const after = { ...copy(before), text: body.text, sha256: await sha256(body.text), bytes: new TextEncoder().encode(body.text).length };
  live.notes.set(body.path, after);
  return { path: body.path, sha256: after.sha256, changed: true, backup: null };
}

async function capture(body) {
  const state = await load("state.json");
  if (!(state.notebooks || []).includes(body.notebook)) throw fail(404, "unknown notebook", "give one of the app's notebooks");
  const text = typeof body.text === "string" ? body.text.trim() : "";
  if (!text) throw fail(400, "no text", "write the rule");
  return { created: true, notebook: body.notebook, status: "draft", text };
}

// One call of api.js, answered from the files: (method, "queue" | "file?path=..." | ..., body) -> JSON
export async function answer(method, path, body) {
  const [name, query] = path.split("?");
  const arg = (key) => new URLSearchParams(query || "").get(key);
  if (method === "POST") {
    if (name === "decide") return decide(body || {});
    if (name === "file") return save(body || {});
    if (name === "capture") return capture(body || {});
    throw fail(404, "not found", "/api/" + name);
  }
  if (name === "state") {
    const s = copy(await load("state.json"));
    if (live.queue) s.counts = copy(live.queue.counts);
    return s;
  }
  if (name === "queue") return copy(await queue());
  if (name === "tree" || name === "graph") return copy(await load(name + ".json"));
  if (name === "file") return copy(await note(arg("path")));
  if (name === "graph/data") return copy((await mapOf(arg("nb"))).data);
  if (name === "graph/detail") {
    const found = (await mapOf(arg("nb"))).details[arg("group")];
    if (!found) throw fail(404, "unknown group", `${arg("group")} is not a group of this map`);
    return copy(found);
  }
  if (name === "node") {
    const found = (await mapOf(arg("nb"))).nodes[arg("id")];
    if (!found) throw fail(404, "unknown node", `${arg("id")} is not on this map`);
    return copy(found);
  }
  throw fail(404, "not found", "/api/" + name);
}
