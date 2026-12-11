// The static demo (tools/build_static_demo.py) end to end in a real headless Chrome (DevTools protocol, no dependency):
//
//   node tools/static_demo_check.mjs <chrome> <url of the exported folder, ending in />
//
// Served by any static server, with no Lastro server behind it: Decisions shows the cards and the demo notice,
// deciding a card takes it away and undo brings it back, the Reader opens a note, the Map draws its nodes; a
// saved note and a new rule live in the tab; no request goes to /api/ and none leaves the page's own origin.
// Prints one JSON line. The Chrome gets a throwaway profile and is closed here.

import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [chrome, base] = process.argv.slice(2);
const NOTE = "studio/constitution.md";
const profile = mkdtempSync(join(tmpdir(), "lastro-static-"));
const proc = spawn(chrome, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run",
  "--no-default-browser-check", "--disable-extensions", "--hide-scrollbars", "about:blank"]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  const port = await new Promise((resolve, reject) => {
    let text = "";
    const timer = setTimeout(() => reject(new Error("Chrome did not start")), 30000);
    proc.stderr.on("data", (c) => { text += c; const m = /ws:\/\/127\.0\.0\.1:(\d+)\//.exec(text); if (m) { clearTimeout(timer); resolve(m[1]); } });
  });
  let page = null;
  for (let k = 0; k < 50 && !page; k++) {
    page = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === "page");
    if (!page) await sleep(100);
  }
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener("open", r, { once: true }));
  let id = 0;
  const waiting = new Map();
  const errors = [], requests = [], failed = [];
  ws.addEventListener("message", (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && waiting.has(m.id)) { waiting.get(m.id)(m); waiting.delete(m.id); }
    else if (m.method === "Runtime.exceptionThrown") errors.push((m.params.exceptionDetails.exception || {}).description || m.params.exceptionDetails.text);
    else if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") errors.push(m.params.args.map((a) => a.value || a.description).join(" ").slice(0, 300));
    else if (m.method === "Log.entryAdded" && m.params.entry.level === "error") errors.push(m.params.entry.text.slice(0, 300));
    else if (m.method === "Network.requestWillBeSent") requests.push(m.params.request.url);
    else if (m.method === "Network.responseReceived" && m.params.response.status >= 400) failed.push(m.params.response.status + " " + m.params.response.url);
  });
  const send = (method, params = {}) => new Promise((res) => { const n = ++id; waiting.set(n, res); ws.send(JSON.stringify({ id: n, method, params })); });
  const ev = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (r.result.exceptionDetails) throw new Error(expression.slice(0, 80) + " -> " + JSON.stringify(r.result.exceptionDetails).slice(0, 300));
    return r.result.result.value;
  };
  const until = async (expression, ms = 15000) => {
    for (let t = 0; t < ms; t += 80) { if (await ev(expression)) return true; await sleep(80); }
    return false;
  };
  const out = { errors, failed };

  await send("Page.enable"); await send("Runtime.enable"); await send("Log.enable"); await send("Network.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await send("Page.navigate", { url: base + "#/decisoes" });

  // 1. Decisions: the cards, the counts, the notice
  out.loaded = await until(`document.querySelectorAll('.card').length > 5`);
  await sleep(600);
  out.cards = await ev(`document.querySelectorAll('.card').length`);
  out.notice = await ev(`(() => { const n = document.getElementById('demo-note'); const r = n.getBoundingClientRect();
    return { shown: !n.hidden && r.width > 0, text: n.innerText.trim(), tag: n.tagName, role: n.getAttribute('role'),
      cursor: getComputedStyle(n).cursor, button: !!n.closest('button, a, [role=button]') }; })()`);
  out.urlHasToken = await ev(`/[?&]t=/.test(location.href)`);

  // 2. deciding takes the card away; undo brings it back
  const first = await ev(`document.querySelector('.card').dataset.item`);
  out.first = first;
  await ev(`document.querySelector('.card .dec-opt').click()`);
  out.gone = await until(`!document.querySelector('[data-item="${first}"]')`, 4000);
  out.badgeAfterDecide = await ev(`document.getElementById('badge').textContent.trim()`);
  await ev(`document.querySelector('.toast-act').click()`);
  out.back = await until(`!!document.querySelector('[data-item="${first}"]') && getComputedStyle(document.querySelector('[data-item="${first}"]')).opacity === '1'`, 4000);
  out.badgeAfterUndo = await ev(`document.getElementById('badge').textContent.trim()`);
  // a decision that runs out its undo window is kept in the tab: the queue no longer lists it
  await ev(`document.querySelector('[data-item="${first}"] .dec-opt').click()`);
  await sleep(6500);
  out.keptInTab = await ev(`import('./assets/api.js').then((m) => m.api.queue()).then((q) => !q.items.some((c) => c.id === ${JSON.stringify(first)}) && q.counts.waiting === q.items.length)`);

  // 3. the Reader opens a note
  await ev(`location.hash = '#/leitor?f=${NOTE}&l=17'`);
  out.reader = await until(`document.getElementById('shell').getAttribute('data-route') === 'leitor' && document.getElementById('view').innerText.includes('CI pipeline')`);

  // 4. a saved note and a new rule live in this tab only
  out.saved = await ev(`(async () => { const { api } = await import('./assets/api.js');
    const note = await api.file(${JSON.stringify(NOTE)}); const text = note.text + '\\nA line written in the demo.\\n';
    const saved = await api.save(note.path, text, note.sha256); const again = await api.file(note.path);
    let stale = false; try { await api.save(note.path, text + 'x', note.sha256); } catch (e) { stale = e.status === 409; }
    const rule = await api.capture({ notebook: 'studio', text: 'Every release gets a short note.', near: null });
    return { changed: saved.changed, kept: again.text === text, newSha: again.sha256 !== note.sha256, stale, rule: rule.created }; })()`);

  // 5. the Map draws its nodes
  await ev(`location.hash = '#/mapa?nb=studio'`);
  out.map = await until(`(() => { const s = document.querySelector('.mp') && document.querySelector('.mp').closest('.screen');
    const g = s && s.lastroGraph && s.lastroGraph(); return !!(g && g.inspect && g.inspect().dots.length > 5); })()`, 30000);
  out.dots = await ev(`document.querySelector('.mp').closest('.screen').lastroGraph().inspect().dots.length`);
  await sleep(500);

  // 6. a reload starts again from the exported answers
  await send("Page.reload", { ignoreCache: false });
  await until(`document.readyState === 'complete'`);
  await ev(`location.hash = '#/decisoes'`);
  out.reloaded = await until(`!!document.querySelector('[data-item="${first}"]')`, 15000);

  const origin = new URL(base).origin;
  out.requests = requests.length;
  out.apiCalls = requests.filter((u) => /\/api\//.test(new URL(u).pathname));
  out.foreign = requests.filter((u) => !u.startsWith("data:") && new URL(u).origin !== origin);
  console.log(JSON.stringify(out));
  ws.close();
}

main().catch((err) => { console.log(JSON.stringify({ error: String(err) })); process.exitCode = 1; })
  .finally(async () => { proc.kill(); await sleep(400); try { rmSync(profile, { recursive: true, force: true }); } catch (e) { /* a file held a moment longer */ } });
