// The app's experience end to end in a real headless Chrome (DevTools protocol, no dependency):
//
//   node tools/app_ux_check.mjs <chrome> <app url without hash> <width> <height> [shots folder]
//
// On the invented notebook: a file under a sentence opens the note drawer and stays in Decisions with
// the card in view; going to the Reader and back keeps the filter, the scroll, the drawer and the card;
// the trail follows the note focused on the Map; deciding plays the exit and undo brings the card back;
// "Other: write it" records the written text; a card icon shows the app's own tooltip.
// With a shots folder, it also saves a picture at each step and the frames of the exit animation.
// Prints one JSON line. The Chrome gets a throwaway profile and is closed here.

import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [chrome, base, w, hgt, shots] = process.argv.slice(2);
const width = parseInt(w || "1440", 10), height = parseInt(hgt || "900", 10);
const DEPLOY = "studio/guide/working-with-agents.md";
const NODE = "Decision/harvest-board-deploy-1a35bb";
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
    else if (m.method === "Runtime.exceptionThrown") errors.push((m.params.exceptionDetails.exception || {}).description || m.params.exceptionDetails.text);
    else if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") errors.push(m.params.args.map((a) => a.value || a.description).join(" ").slice(0, 300));
    else if (m.method === "Log.entryAdded" && m.params.entry.level === "error") errors.push(m.params.entry.text.slice(0, 300));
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
  const shot = async (name) => {
    if (!shots) return;
    const s = await send("Page.captureScreenshot", { format: "png" });
    writeFileSync(join(shots, name + ".png"), Buffer.from(s.result.data, "base64"));
  };
  const deployCard = `[...document.querySelectorAll('.card')].find((c) => [...c.querySelectorAll('.loc-path')].some((p) => p.dataset.path === '${DEPLOY}:10'))`;
  const listEl = `document.querySelector('.dec-list')`;
  const out = { errors };

  await send("Page.enable"); await send("Runtime.enable"); await send("Log.enable");
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: width < 768 ? 2 : 1, mobile: width < 768 });
  await send("Page.navigate", { url: base + "#/decisoes" });
  out.loaded = await until(`document.querySelectorAll('.card').length > 5`);
  await sleep(700);
  out.trailHiddenAtTop = await ev(`document.getElementById('trail').hidden`);
  await shot("01-decisoes");

  // 1. the note beside the decision
  await ev(`document.querySelector('.chip-replaced').click()`);
  await sleep(500);
  await ev(`${deployCard}.querySelectorAll('.loc')[1].click()`);
  out.drawerOpen = await until(`(() => { const d = document.querySelector('.dec .note-drawer'); return d && !d.hidden && !!d.querySelector('.is-target'); })()`);
  await sleep(600);
  out.stayedInDecisions = await ev(`location.hash === '#/decisoes'`);
  out.cardVisible = await ev(`(() => { const c = ${deployCard}.getBoundingClientRect(), l = ${listEl}.getBoundingClientRect(); return c.bottom > l.top + 20 && c.top < l.bottom - 20 && c.right <= l.right + 1; })()`);
  out.drawerLine = await ev(`(document.querySelector('.dec .note-drawer .is-target') || {}).textContent || null`);
  out.trailInDecisions = await ev(`[...document.querySelectorAll('#trail .crumb')].map((c) => c.textContent)`);
  await shot("02-gaveta-na-decisao");
  // editing in the drawer: the area fills the drawer and opens at the line being read
  await ev(`document.querySelector('.dec .note-drawer .nd-head button[aria-pressed]').click()`);
  await until(`!!document.querySelector('.dec .note-drawer .rd-edit')`);
  await sleep(300);
  out.drawerEdit = await ev(`(() => { const a = document.querySelector('.dec .note-drawer .rd-edit'), b = a.closest('.nd-body');
    const n = a.value.slice(0, a.selectionStart).split('\\n').length;
    return { areaH: a.clientHeight, bodyH: b.clientHeight, line: a.value.split('\\n')[n - 1], scrolled: a.scrollHeight <= a.clientHeight || a.scrollTop > 0 }; })()`);
  await ev(`document.querySelector('.dec .note-drawer .nd-head button[aria-pressed]').click()`);
  await sleep(300);

  // 2. away and back: same filter, scroll, drawer and card
  await ev(`${listEl}.scrollTop = 220`);
  await sleep(200);
  const before = await ev(`${listEl}.scrollTop`);
  await ev(`document.querySelector('.tab[data-route=leitor]').click()`);
  await until(`document.getElementById('shell').getAttribute('data-route') === 'leitor'`);
  await sleep(900);
  await ev(`document.querySelector('.tab[data-route=decisoes]').click()`);
  await until(`document.getElementById('shell').getAttribute('data-route') === 'decisoes'`);
  await sleep(500);
  out.backScroll = { before, after: await ev(`${listEl}.scrollTop`) };
  out.backFilter = await ev(`document.querySelector('.dec-chip[aria-pressed=true]').className`);
  out.backDrawer = await ev(`!document.querySelector('.dec .note-drawer').hidden && !!document.querySelector('.card.reading')`);
  await shot("03-voltou-igual");

  // 5. the tooltip of a card icon
  await ev(`(() => { const b = document.querySelector('.card .card-tools .ib'); b.dispatchEvent(new PointerEvent('pointerover', { bubbles: true, pointerType: 'mouse' })); })()`);
  await sleep(450);
  out.tooltip = await ev(`(() => { const t = document.querySelector('.lt-tip'); const b = document.querySelector('.card .card-tools .ib'); return t && !t.hidden ? { text: t.textContent, described: b.getAttribute('aria-describedby') === t.id, native: b.hasAttribute('title') } : null; })()`);
  await shot("04-dica");
  await ev(`document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))`);

  // 3. the trail follows the note focused on the Map
  await ev(`location.hash = '#/mapa?nb=studio'`);
  await until(`!!(document.querySelector('.mp') && document.querySelector('.mp').closest('.screen').lastroGraph && document.querySelector('.mp').closest('.screen').lastroGraph())`, 30000);
  await sleep(1200);
  const trailBefore = await ev(`document.getElementById('trail').hidden ? [] : [...document.querySelectorAll('#trail .crumb')].map((c) => c.textContent)`);
  await ev(`document.querySelector('.mp').closest('.screen').lastroGraph().focus(${JSON.stringify(NODE)})`);
  await until(`!document.querySelector('.mp .note-drawer').hidden && !document.getElementById('trail').hidden`);
  await sleep(900);
  out.mapTrail = { before: trailBefore, after: await ev(`[...document.querySelectorAll('#trail .crumb')].map((c) => c.textContent)`) };
  out.mapDrawerCanEdit = await ev(`!!document.querySelector('.mp .note-drawer .nd-tools [aria-pressed]')`);
  await shot("05-mapa-trilha");

  // 4. deciding: the exit, then undo
  await ev(`location.hash = '#/decisoes'`);
  await until(`document.getElementById('shell').getAttribute('data-route') === 'decisoes'`);
  await ev(`(() => { const d = document.querySelector('.dec .note-drawer'); if (!d.hidden) d.querySelector('.nd-tools .ib:last-child').click(); document.querySelector('.dec-chip').click(); })()`);
  await sleep(600);
  const first = await ev(`document.querySelector('.card').dataset.item`);
  const countBefore = await ev(`document.querySelector('.dec-sum .num').textContent`);
  await ev(`document.querySelector('.card .dec-opt').click()`);
  const frames = [];
  for (let k = 0; k < 14; k++) {
    frames.push(await ev(`(() => { const c = document.querySelector('[data-item="${first}"]'); if (!c) return 'gone'; const s = getComputedStyle(c); return s.opacity.slice(0, 4) + '|' + (c.querySelector('.dec-opt.chosen') ? 'chosen' : '') ; })()`));
    if (shots && width >= 768) await shot("06-saida-quadro-" + String(k).padStart(2, "0"));
    await sleep(shots ? 10 : 60);
  }
  await until(`!document.querySelector('[data-item="${first}"]')`, 4000);
  out.exit = { frames, countBefore, countAfter: await ev(`document.querySelector('.dec-sum .num').textContent`),
    toast: await ev(`!document.getElementById('toast').hidden && document.querySelector('.toast-text').textContent`) };
  await shot("07-desfazer-aviso");
  await ev(`document.querySelector('.toast-act').click()`);
  out.undoBack = await until(`!!document.querySelector('[data-item="${first}"]') && getComputedStyle(document.querySelector('[data-item="${first}"]')).opacity === '1'`, 4000);
  out.undoCount = await ev(`document.querySelector('.dec-sum .num').textContent`);
  await sleep(1600);
  out.undoSettled = await ev(`(() => { const c = document.querySelector('[data-item="${first}"]'); const s = getComputedStyle(c); return { opacity: s.opacity, transform: s.transform, height: Math.round(c.getBoundingClientRect().height) }; })()`);
  await shot("08-desfeito");

  // 8. "Other: write it" becomes the decision
  const otherCard = await ev(`(() => { const c = [...document.querySelectorAll('.card')].find((x) => x.querySelector('.dec-opt.other')); return c ? c.dataset.item : null; })()`);
  await ev(`document.querySelector('[data-item="${otherCard}"] .dec-opt.other').click()`);
  await until(`!!document.querySelector('[data-item="${otherCard}"] .other-text')`);
  await ev(`(() => { const f = document.querySelector('[data-item="${otherCard}"] .other-text'); f.value = 'Deploys go only through CI, from the main branch.'; f.dispatchEvent(new Event('input')); })()`);
  await sleep(200);
  await shot("09-outra-escrever");
  // count the decisions the server has answered, so the log is read only after this one is written
  await ev(`(() => { window.__decided = 0; const f = window.fetch; window.fetch = (...a) => f(...a).then((r) => { if (String(a[0]).endsWith("/decide")) window.__decided++; return r; }); })()`);
  await ev(`document.querySelector('[data-item="${otherCard}"] .other-acts .opt.primary').click()`);
  out.other = { item: otherCard };
  await sleep(6000); // the undo window, then it is sent
  out.other.sent = await until(`window.__decided > 0`);
  out.other.gone = await ev(`!document.querySelector('[data-item="${otherCard}"]')`);
  out.pageScroll = await ev(`(() => { const p = document.scrollingElement; return p.scrollHeight > innerHeight + 1 || p.scrollWidth > innerWidth + 1 ? 1 : 0; })()`);
  console.log(JSON.stringify(out));
  ws.close();
}

main().catch((err) => { console.log(JSON.stringify({ error: String(err) })); process.exitCode = 1; })
  .finally(async () => { proc.kill(); await sleep(400); try { rmSync(profile, { recursive: true, force: true }); } catch (e) { /* a file held a moment longer */ } });
