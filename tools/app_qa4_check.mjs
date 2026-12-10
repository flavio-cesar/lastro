// The fourth QA round of the app's Decisions, Reader, drawer and frame (QA-2026-12-09-302, 204, 206, 301, 308,
// 309), in a real headless Chrome (DevTools protocol):
//
//   node tools/app_qa4_check.mjs <chrome> <app url without hash> [shots folder]
//
// 302: the note filter lives only in the address: the Decisions tab opens all the cards, a reload too, and
//      the browser's back arrow brings the filtered list back.
// 206: the note chip names the place the cards show (file:line of the side on the note), the sentence in its
//      tooltip; each side on the note carries a visible "On this note" label that is not a button.
// 301: deciding sends `lastro:pending` with the card and its twins, undoing sends it again with undone; the
//      Map's drawer counts a decision still in its undo window as taken.
// 204: at 1100 on the Map with a note open, every step of the trail reads whole, or cut with an ellipsis and
//      at least 36 px wide.
// 308: at 390 the Reader's closed side panels are out of the focus order (inert), open ones are not.
// 309: the theme changes colour over a short transition, with nothing moving.
// Prints one JSON line. The Chrome gets a throwaway profile and is closed here.

import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [chrome, base, shots] = process.argv.slice(2);
const profile = mkdtempSync(join(tmpdir(), "lastro-cdp-"));
const proc = spawn(chrome, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run",
  "--no-default-browser-check", "--disable-extensions", "--hide-scrollbars", "about:blank"]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const AGENDA_NOTE = "claude-memory/feedback-read-whole-agenda.md";
const AGENDA_NODE = "Rule/agenda-at-session-start-12bdcc"; // a rule written in four files, three cards about it
const MAP_NODE = "Rule/commit-author-82df14"; // the note the retest opened at 1100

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
  let width = 1440, height = 900;
  const size = async (w, hgt) => {
    width = w; height = hgt;
    await send("Emulation.setDeviceMetricsOverride", { width: w, height: hgt, deviceScaleFactor: w < 768 ? 2 : 1, mobile: w < 768 });
    if (w < 768) await send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
    await sleep(300);
  };
  const shot = async (name) => {
    if (!shots) return;
    const s = await send("Page.captureScreenshot", { format: "png" });
    writeFileSync(join(shots, `${width}-${name}.png`), Buffer.from(s.result.data, "base64"));
  };
  const go = async (hash, ready, ms) => { await ev(`location.hash = ${JSON.stringify(hash)}`); return until(ready, ms); };
  const out = { errors };
  const decState = `document.querySelector('.dec').closest('.screen').lastroDecisions.state`;
  const listState = `(() => { const chip = document.querySelector('.dec .chip-note'); const all = document.querySelector('.dec .chip-all');
    return { hash: location.hash, chip: chip ? chip.querySelector('.lbl').textContent : null, allPressed: all ? all.getAttribute('aria-pressed') : null,
      cards: [...document.querySelectorAll('.dec .grp-title .n')].reduce((s, n) => s + +n.textContent, 0), title: +(document.querySelector('.dec-sum .num') || {}).textContent || 0,
      badge: +document.getElementById('badge').textContent || 0, empty: !!document.querySelector('.dec .state-box') }; })()`;

  await send("Page.enable"); await send("Runtime.enable");
  await size(1440, 900);
  await send("Page.navigate", { url: base + "#/decisoes" });
  out.loaded = await until(`document.querySelectorAll('.card').length > 3`);
  await sleep(1200);

  // --- 309: the theme changes colour over a short transition, nothing moves (first, before the Map draws) ------
  out.t309 = await ev(`new Promise((done) => {
    const bar = document.querySelector('.app-top'), card = document.querySelector('.dec .card');
    const color = () => getComputedStyle(bar).backgroundColor;
    const box = () => { const r = card.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)].join(','); };
    // the colour transitions running on the bar: their property and how long they last
    const running = () => document.getAnimations().filter((a) => a instanceof CSSTransition && a.effect && a.effect.target === bar)
      .map((a) => ({ prop: a.transitionProperty, ms: a.effect.getTiming().duration }));
    const moving = () => document.getAnimations().filter((a) => a instanceof CSSTransition && /^(transform|translate|width|height|top|left|margin|padding)/.test(a.transitionProperty)).length;
    const from = color(), boxFrom = box();
    const samples = [];
    const t0 = performance.now();
    document.getElementById('theme').click();
    color(); // the style of the new theme, read now: the transitions start here
    const transitions = running();
    let moves = moving();
    const rec = () => { samples.push([Math.round(performance.now() - t0), color(), box()]);
      moves = Math.max(moves, moving());
      if (performance.now() - t0 < 600) requestAnimationFrame(rec); else done({ from, to: color(), boxFrom, samples, transitions, moves }); };
    requestAnimationFrame(rec);
  })`);
  await sleep(300);
  await ev(`document.getElementById('theme').click()`); // back to the theme it had
  await sleep(500);

  // every lastro:pending the page sends, in order
  await ev(`(() => { window.__pending = []; window.addEventListener('lastro:pending', (e) => window.__pending.push(JSON.parse(JSON.stringify(e.detail)))); })()`);

  // --- 206: the chip names the place the cards show; each side on the note is labelled ----------------------
  const filtered = `#/decisoes?nota=${encodeURIComponent(AGENDA_NOTE)}&no=${encodeURIComponent(AGENDA_NODE)}`;
  await go(filtered, `!!document.querySelector('.dec .chip-note') && document.querySelectorAll('.dec .card').length > 0 && !document.querySelector('.dec .sk-card')`);
  await sleep(700);
  out.t206 = await ev(`(async () => {
    const note = await fetch('/api/file?path=${encodeURIComponent(AGENDA_NOTE)}', { headers: { 'X-Lastro-Token': sessionStorage.getItem('lastro-token') } }).then((r) => r.json());
    const fact = note.facts.lines.find((f) => f.claim === ${JSON.stringify(AGENDA_NODE)});
    const chip = document.querySelector('.dec .chip-note');
    const sides = [...document.querySelectorAll('.dec .card .dec-side.on-note')].map((s) => { const lab = s.querySelector('.side-on'); const cs = lab ? getComputedStyle(lab) : null;
      return { place: ((s.querySelector('.loc-path') || {}).dataset || {}).path || '', label: lab ? lab.textContent.trim() : null, seen: !!lab && lab.getClientRects().length > 0 && lab.getBoundingClientRect().width > 8,
        tag: lab ? lab.tagName : null, focusable: !!lab && (lab.tabIndex >= 0 || !!lab.closest('button, a')),
        bg: cs ? cs.backgroundColor : null, border: cs ? cs.borderTopWidth : null, cursor: cs ? cs.cursor : null }; });
    const cards = [...document.querySelectorAll('.dec .card')].map((c) => c.querySelectorAll('.dec-side.on-note, .dec-side.on-rule').length);
    return { chip: chip.querySelector('.lbl').textContent, tip: chip.getAttribute('data-tip'), label: chip.getAttribute('aria-label'),
      claimText: fact ? fact.text : null, sides, cards };
  })()`);
  await shot("206-chip-e-etiqueta");

  // --- 302: the tab opens all the cards; a reload too; back brings the filter again -------------------------
  await go("#/leitor", `document.getElementById('shell').getAttribute('data-route') === 'leitor'`);
  await sleep(500);
  await ev(`document.querySelector('.tab[data-route=decisoes]').click()`);
  await until(`document.getElementById('shell').getAttribute('data-route') === 'decisoes'`);
  await sleep(700);
  out.t302 = { tab: await ev(listState) };
  await shot("302-menu-abre-todas");
  await send("Page.reload");
  await until(`document.querySelectorAll('.dec .card').length > 3`);
  await sleep(700);
  out.t302.reload = await ev(listState);
  await ev(`history.back()`); // the Reader
  await until(`document.getElementById('shell').getAttribute('data-route') === 'leitor'`);
  await sleep(500);
  await ev(`history.back()`); // the filtered list
  await until(`document.getElementById('shell').getAttribute('data-route') === 'decisoes' && !!document.querySelector('.dec .chip-note') && !document.querySelector('.dec .sk-card')`);
  await sleep(700);
  out.t302.back = await ev(listState);
  await ev(`(() => { window.__pending = []; window.addEventListener('lastro:pending', (e) => window.__pending.push(JSON.parse(JSON.stringify(e.detail)))); })()`);
  await go("#/decisoes", `!document.querySelector('.dec .chip-note') && document.querySelectorAll('.dec .card').length > 3`);
  await sleep(600);

  // --- 301: lastro:pending on a decision and on its undo, with the card and its twins ------------------------
  const target = await ev(`(() => { const s = ${decState}; const c = s.items.find((x) => x.twins.length && document.querySelector('[data-item="' + x.id + '"] .dec-opt:not(.other)'));
    return c ? { id: c.id, twins: c.twins } : null; })()`);
  out.t301 = { target };
  if (target) {
    await ev(`(() => { const b = document.querySelector('[data-item="${target.id}"] .dec-opt:not(.other)'); b.scrollIntoView({ block: 'center' }); b.click(); })()`);
    await until(`window.__pending.length >= 1`, 3000);
    out.t301.decided = await ev(`window.__pending.slice()`);
    await until(`!document.getElementById('toast').hidden && !!document.querySelector('#toast .toast-act')`, 3000);
    await sleep(500);
    await ev(`document.querySelector('#toast .toast-act').click()`);
    await until(`window.__pending.length >= 2`, 3000);
    out.t301.undone = await ev(`window.__pending.slice()`);
    await until(`!!document.querySelector('[data-item="${target.id}"]:not(.leaving)')`, 4000);
    await sleep(600);
    out.t301.sent = await ev(`performance.getEntriesByType('resource').filter((r) => r.name.includes('/api/decide')).length`);
  }

  // the Map's drawer: a decision still in its undo window counts as taken; undone, it counts again
  const mapHash = `#/mapa?nb=studio&n=${encodeURIComponent(AGENDA_NODE)}`;
  const decideText = `(() => { const a = [...document.querySelectorAll('.mp .note-drawer a[href^="#/decisoes"]')].find((x) => x.getClientRects().length); return a ? a.textContent.trim() : null; })()`;
  const drawerDecide = `(() => { const d = document.querySelector('.mp .note-drawer'); return !!d && !d.hidden && !!d.querySelector('.nd-read') && !!d.querySelector('a[href^="#/decisoes"]'); })()`;
  await ev(`location.hash = ${JSON.stringify(mapHash)}`);
  await until(`(() => { const m = document.querySelector('.mp'); const g = m && m.closest('.screen').lastroGraph; return !!(g && g()); })()`, 30000);
  await sleep(1200);
  if (!(await ev(drawerDecide))) await ev(`document.querySelector('.mp').closest('.screen').lastroGraph().focus(${JSON.stringify(AGENDA_NODE)})`);
  out.t301.mapReady = await until(drawerDecide, 15000);
  await sleep(500);
  if (out.t301.mapReady) {
    const cardIds = await ev(`(async () => {
      const note = await fetch('/api/file?path=${encodeURIComponent(AGENDA_NOTE)}', { headers: { 'X-Lastro-Token': sessionStorage.getItem('lastro-token') } }).then((r) => r.json());
      const f = note.facts.lines.find((x) => x.claim === ${JSON.stringify(AGENDA_NODE)});
      const first = f.items[0]; return f.items.filter((i) => (i.card || i.id) === (first.card || first.id)).map((i) => i.id).concat(first.card ? [first.card] : []); })()`);
    out.t301.drawer = { before: await ev(decideText) };
    await ev(`window.dispatchEvent(new CustomEvent('lastro:pending', { detail: { items: ${JSON.stringify(cardIds)}, undone: false } }))`);
    await sleep(300);
    out.t301.drawer.pending = await ev(decideText);
    await ev(`window.dispatchEvent(new CustomEvent('lastro:pending', { detail: { items: ${JSON.stringify(cardIds)}, undone: true } }))`);
    await sleep(300);
    out.t301.drawer.undone = await ev(decideText);
  }

  // --- 204: at 1100, the Map's trail with a note open ----------------------------------------------------------
  await size(1100, 700);
  await ev(`location.hash = ${JSON.stringify(`#/mapa?nb=studio&n=${encodeURIComponent(MAP_NODE)}`)}`);
  await until(`!document.querySelector('.mp .note-drawer').hidden && !document.getElementById('trail').hidden && document.querySelectorAll('#trail .crumbs > li').length >= 3`, 15000);
  await sleep(1200);
  const trailFit = `(() => { const nav = document.getElementById('trail'); if (nav.hidden) return { hidden: true };
    const lis = [...nav.querySelectorAll('.crumbs > li')].filter((li) => li.getClientRects().length && getComputedStyle(li).display !== 'none');
    const steps = lis.map((li) => { const s = li.querySelector('.crumb > span'); const r = li.querySelector('.crumb').getBoundingClientRect();
      return { text: s ? s.textContent : '', sw: s ? s.scrollWidth : 0, cw: s ? s.clientWidth : 0, ellipsis: s ? getComputedStyle(s).textOverflow === 'ellipsis' : false, l: r.left, r: r.right }; });
    const gaps = steps.slice(1).map((s, k) => Math.round(s.l - steps[k].r));
    const nr = nav.getBoundingClientRect();
    return { steps, gaps, overflow: steps.some((s) => s.r > nr.right + 0.5), all: nav.querySelectorAll('.crumbs > li').length }; })()`;
  out.t204 = { map1100: await ev(trailFit) };
  await shot("204-trilha-mapa");
  for (const w of [1280, 1180]) { // the same rule wherever room is short
    await size(w, 760);
    await sleep(500);
    out.t204["map" + w] = await ev(trailFit);
  }

  // --- 308: at 390, the Reader's closed panels take no focus ------------------------------------------------------
  await size(390, 844);
  await go(`#/leitor?f=${encodeURIComponent("studio/guide/working-with-agents.md")}&l=7`, `!!document.querySelector('.rd-page .rd-read .md') && document.querySelectorAll('.rd-facts .fact-go').length > 0`);
  await sleep(700);
  const panels = `(() => { const focusable = 'a[href], button:not([disabled]), input, textarea, select, [tabindex]:not([tabindex="-1"])';
    const read = (sel) => { const p = document.querySelector(sel); const inert = !!p.closest('[inert]');
      const reach = inert ? 0 : [...p.querySelectorAll(focusable)].length;
      return { inert, reach, x: Math.round(p.getBoundingClientRect().left), vw: innerWidth }; };
    return { facts: read('.rd-facts'), tree: read('.rd-tree'), panel: document.querySelector('.rd').getAttribute('data-panel') }; })()`;
  out.t308 = { closed: await ev(panels) };
  // the Tab key, from the page, never lands inside a closed panel
  await ev(`document.querySelector('.rd-page').focus()`);
  const landed = [];
  for (let k = 0; k < 40; k++) {
    await send("Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
    await send("Input.dispatchKeyEvent", { type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
    landed.push(await ev(`(() => { const a = document.activeElement; return a ? (a.closest('.rd-facts') ? 'facts' : a.closest('.rd-tree') ? 'tree' : a.tagName) : null; })()`));
  }
  out.t308.tab = landed;
  await ev(`document.querySelector('.rd-bar .rd-only-mid').click()`);
  await sleep(500);
  out.t308.factsOpen = await ev(panels);
  await shot("308-painel-aberto");
  await ev(`document.querySelector('.rd-shade').click()`);
  await sleep(500);
  out.t308.factsClosed = await ev(panels);
  await ev(`document.querySelector('.rd-bar .rd-only-small').click()`);
  await sleep(500);
  out.t308.treeOpen = await ev(panels);
  await ev(`document.querySelector('.rd-shade').click()`);
  await sleep(400);
  await size(1440, 900);
  await sleep(400);
  out.t308.wide = await ev(panels);

  console.log(JSON.stringify(out));
  ws.close();
}

main().catch((err) => { console.log(JSON.stringify({ error: String(err && err.stack || err) })); process.exitCode = 1; })
  .finally(async () => { proc.kill(); await sleep(400); try { rmSync(profile, { recursive: true, force: true }); } catch (e) { /* a file held a moment longer */ } });
