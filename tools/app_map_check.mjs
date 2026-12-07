// The Map screen in a real headless Chrome (DevTools protocol, no dependency), end to end:
//
//   node tools/app_map_check.mjs <chrome> <app url without hash> <notebook> <node id>
//
// Opens #/mapa?nb=<notebook>, waits for mountGraph, calls graph.focus(<node id>) on the mounted
// graph, checks that onSelect opened the app's drawer for that node (and that the graph's own
// note panel stayed closed), clicks "open in the reader" and reports where the Reader landed.
// Prints one JSON line. The Chrome gets a throwaway profile and is closed here.

import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [chrome, base, notebook, nodeId] = process.argv.slice(2);
const profile = mkdtempSync(join(tmpdir(), "lastro-cdp-"));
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
  const errors = [];
  ws.addEventListener("message", (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && waiting.has(m.id)) { waiting.get(m.id)(m); waiting.delete(m.id); }
    else if (m.method === "Runtime.exceptionThrown") errors.push(m.params.exceptionDetails.text + " " + JSON.stringify(m.params.exceptionDetails.exception?.description || "").slice(0, 300));
    else if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") errors.push(m.params.args.map((a) => a.value || a.description).join(" ").slice(0, 300));
  });
  const send = (method, params = {}) => new Promise((res) => { const n = ++id; waiting.set(n, res); ws.send(JSON.stringify({ id: n, method, params })); });
  const ev = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails).slice(0, 400));
    return r.result.result.value;
  };
  const until = async (expression, ms = 15000) => {
    for (let t = 0; t < ms; t += 100) { if (await ev(expression)) return true; await sleep(100); }
    return false;
  };
  await send("Page.enable");
  await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await send("Page.navigate", { url: `${base}#/mapa?nb=${encodeURIComponent(notebook)}` });
  const out = { errors };
  out.mounted = await until(`!!(document.querySelector('.screen') && document.querySelector('.screen').lastroGraph && document.querySelector('.screen').lastroGraph() && document.querySelector('.lt-graph canvas'))`);
  out.embedded = await ev(`!!document.querySelector('.lt-graph[data-embedded]')`);
  out.oneName = await ev(`[...document.querySelectorAll('.lt-graph .brand')].every((b) => b.hidden)`);
  await sleep(900);
  await ev(`document.querySelector('.screen').lastroGraph().focus(${JSON.stringify(nodeId)})`);
  out.drawer = await until(`(() => { const d = document.querySelector('.mp-drawer'); return d && !d.hidden && !!d.querySelector('[data-open-file]'); })()`);
  out.title = await ev(`(document.querySelector('.dr-title') || {}).textContent || null`);
  out.graphPanelOpen = await ev(`[...document.querySelectorAll('.lt-graph .panel')].some((p) => p.hasAttribute('data-open'))`);
  out.openHref = await ev(`(document.querySelector('[data-open-file]') || {}).getAttribute ? document.querySelector('[data-open-file]').getAttribute('href') : null`);
  await ev(`document.querySelector('[data-open-file]').click()`);
  out.reader = await until(`location.hash.startsWith('#/leitor') && !!document.querySelector('.rd-page .is-target')`);
  out.hash = await ev(`decodeURIComponent(location.hash)`);
  out.targetLine = await ev(`(() => { const t = document.querySelector('.rd-page .is-target'); return t ? [+t.getAttribute('data-line'), +t.getAttribute('data-end')] : null; })()`);
  out.targetText = await ev(`(document.querySelector('.rd-page .is-target') || {}).textContent || null`);
  out.graphCssGone = await ev(`!document.querySelector('link[data-graph-css]')`);
  console.log(JSON.stringify(out));
  ws.close();
}

main().catch((err) => { console.log(JSON.stringify({ error: String(err) })); process.exitCode = 1; })
  .finally(async () => { proc.kill(); await sleep(400); try { rmSync(profile, { recursive: true, force: true }); } catch (e) { /* a file held a moment longer */ } });
