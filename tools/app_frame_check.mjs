// The frame of the app, the Reader and the note drawer, in a real headless Chrome (DevTools protocol):
//
//   node tools/app_frame_check.mjs <chrome> <app url without hash> <width> <height> [all] [shots folder]
//
// Always: opening and closing the drawer, and the trail coming and going, move nothing that is on the
// screen (the card clicked keeps its top and left; the Map's bar and the Reader's top keep their top).
// With "all": the drawer closes with a played exit, Escape closes it from anywhere and gives the focus
// back, one "Decide · N" control counting the open items only, the Reader's panel without the note's
// sentences, the Reader's search saying when it finds nothing, "/" to the search, the line being read
// marked in the editor, the bars' tooltips, named fields, the theme's pressed state, file names with
// ".md" in the tree and the strings of the frame in the app's language.
// Prints one JSON line. The Chrome gets a throwaway profile and is closed here.

import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [chrome, base, w, hgt, mode, shots] = process.argv.slice(2);
const width = parseInt(w || "1440", 10), height = parseInt(hgt || "900", 10);
const all = mode === "all";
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
  const key = async (k, code, text) => {
    await send("Input.dispatchKeyEvent", { type: "keyDown", key: k, code, text, windowsVirtualKeyCode: k === "Escape" ? 27 : k.charCodeAt(0) });
    await send("Input.dispatchKeyEvent", { type: "keyUp", key: k, code, windowsVirtualKeyCode: k === "Escape" ? 27 : k.charCodeAt(0) });
  };
  const call = (path, body) => ev(`fetch('/api/${path}', { method: ${body ? "'POST'" : "'GET'"}, headers: { 'X-Lastro-Token': sessionStorage.getItem('lastro-token'), 'Content-Type': 'application/json' }${body ? `, body: ${JSON.stringify(JSON.stringify(body))}` : ""} }).then((r) => r.json())`);
  const rect = (sel) => `(() => { const e = ${sel}; if (!e) return null; const r = e.getBoundingClientRect(); return { top: Math.round(r.top * 10) / 10, left: Math.round(r.left * 10) / 10 }; })()`;
  const drawerShown = (scr) => `(() => { const d = document.querySelector('${scr} .note-drawer'); return !!d && !d.hidden && !d.classList.contains('nd-out'); })()`;
  const drawerGone = (scr) => `document.querySelector('${scr} .note-drawer').hidden`;
  const out = { errors };
  const shot = async (name) => {
    if (!shots) return;
    const s = await send("Page.captureScreenshot", { format: "png" });
    writeFileSync(join(shots, `${width}-${name}.png`), Buffer.from(s.result.data, "base64"));
  };

  await send("Page.enable"); await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: width < 768 ? 2 : 1, mobile: width < 768 });
  await send("Page.navigate", { url: base + "#/decisoes" });
  out.loaded = await until(`document.querySelectorAll('.card').length > 3`);
  await sleep(900);

  // --- 005: the card clicked does not move when the drawer opens and closes ----------------------
  // a card below the first, whole in view (one cut by the edge is scrolled into view on purpose):
  // the cards above it are the ones a narrower list would make taller
  // (on a short window there is no room for a second whole card: the first one, then)
  if (height >= 860) {
    await ev(`(() => { const l = document.querySelector('.dec-list'); const c = l.querySelectorAll('.card')[1]; if (c) l.scrollTop += c.getBoundingClientRect().top - l.getBoundingClientRect().top - 90; })()`);
    await sleep(300);
  }
  const pick = `(() => { const l = document.querySelector('.dec-list').getBoundingClientRect();
    const cards = [...document.querySelectorAll('.card')].filter((c) => c.querySelector('.loc'));
    return cards.find((c) => { const r = c.getBoundingClientRect(); return r.top > l.top + 10 && r.bottom + r.height * 0.45 < l.bottom; }) || cards[0]; })()`;
  await ev(`window.__card = ${pick}; window.__card.setAttribute('data-probe', '')`);
  const card = `document.querySelector('.card[data-probe]')`;
  const cardBefore = await ev(rect(card));
  // read right after the click (the drawer's layout is done, nothing else has run yet) and once it settled:
  // in between, Decisions may scroll a card that grew past the bottom edge into view, on purpose
  const cardSync = await ev(`(() => { const a = ${card}.querySelector('.loc'); a.focus(); a.click(); return ${rect(card)}; })()`);
  await until(drawerShown(".dec"));
  await sleep(700);
  const cardOpen = await ev(rect(card));
  out.cardWhole = await ev(`(() => { const c = ${card}.getBoundingClientRect(), l = document.querySelector('.dec-list').getBoundingClientRect(); return c.top >= l.top - 1 && c.bottom <= l.bottom + 1; })()`);
  out.scrolledSideways = await ev(`(() => { const s = []; for (let e = ${card}; e; e = e.parentElement) if (e.scrollLeft) s.push((e.className || e.tagName) + ':' + e.scrollLeft); return s; })()`);
  out.trailShown = await ev(`!document.getElementById('trail').hidden`);
  await shot("decisoes-gaveta");
  // 012: the exit is played, still on screen and moving in the first 150 ms
  await ev(`document.querySelector('.dec .note-drawer .nd-tools .ib:last-child').click()`);
  const exit = [];
  const t0 = Date.now();
  for (let k = 0; k < 6; k++) {
    exit.push(await ev(`(() => { const d = document.querySelector('.dec .note-drawer'); if (d.hidden) return null; const s = getComputedStyle(d); return { o: +s.opacity, tf: s.transform, x: Math.round(d.getBoundingClientRect().left), y: Math.round(d.getBoundingClientRect().top) }; })()`));
    exit.push(Date.now() - t0);
    await sleep(25);
  }
  out.exit = exit;
  await until(drawerGone(".dec"), 3000);
  await sleep(400);
  const cardClosed = await ev(rect(card));
  out.decisionsCard = { before: cardBefore, sync: cardSync, open: cardOpen, closed: cardClosed };
  out.focusBack = await ev(`document.activeElement === ${card}.querySelector('.loc')`);

  // --- 005 on the Reader: the top stays when a file opens (the trail comes) ------------------------
  await ev(`location.hash = '#/leitor'`);
  await until(`!!document.querySelector('.rd .state-box')`);
  await sleep(500);
  const readerTop = `document.querySelector('.rd-bar')`;
  const rdBefore = await ev(rect(readerTop));
  await ev(`location.hash = '#/leitor?f=studio/constitution.md&l=7'`);
  await until(`!!document.querySelector('.rd-page .is-target')`);
  await sleep(500);
  out.readerTop = { before: rdBefore, after: await ev(rect(readerTop)) };

  // --- 005 on the Map: the bar stays when a node is chosen ----------------------------------------
  const mapNode = await ev(`(() => { const n = new Map(); for (const a of document.querySelectorAll('.dec-list a[href*="mapa"]')) { const id = new URLSearchParams(a.getAttribute('href').split('?')[1]).get('n'); n.set(id, (n.get(id) || 0) + 1); } return [...n].sort((a, b) => b[1] - a[1])[0][0]; })()`);
  await ev(`location.hash = '#/mapa?nb=studio'`);
  await until(`!!(document.querySelector('.mp') && document.querySelector('.mp').closest('.screen').lastroGraph && document.querySelector('.mp').closest('.screen').lastroGraph())`, 30000);
  await sleep(1200);
  const mapBar = `document.querySelector('.mp-bar')`;
  const mpBefore = await ev(rect(mapBar));
  await ev(`document.querySelector('.mp').closest('.screen').lastroGraph().focus(${JSON.stringify(mapNode)})`);
  await until(drawerShown(".mp"));
  await sleep(900);
  out.mapBar = { before: mpBefore, after: await ev(rect(mapBar)), node: mapNode };
  await shot("mapa-gaveta");

  if (all) {
    // --- 010: one "Decide · N", counting the open items about this note -----------------------------
    // the cards waiting about this node: the server's facts of the note the drawer opened, each item
    // named by its card (twins are one card), kept only when the card is in the queue
    const decideCount = async () => {
      const path = await ev(`(() => { const e = performance.getEntriesByType('resource').filter((r) => r.name.includes('/api/file?path=')).pop();
        return e ? decodeURIComponent(e.name.split('path=')[1]) : null; })()`);
      const note = await call("file?path=" + encodeURIComponent(path));
      const queue = new Set((await call("queue")).items.map((c) => c.id));
      const cardsAbout = new Set();
      for (const f of note.facts.lines) if (f.claim === mapNode) for (const i of f.items) cardsAbout.add(i.card);
      return [...cardsAbout].filter((id) => queue.has(id));
    };
    await until(`!!document.querySelector('.mp .note-drawer .nd-read')`);
    await sleep(300);
    const drawerDecide = `(() => { const d = document.querySelector('.mp .note-drawer');
      const acts = [...d.querySelectorAll('a[href^="#/decisoes"]')].filter((a) => a.getClientRects().length);
      const names = [...d.querySelectorAll('a, button')].filter((a) => a.getClientRects().length).map((a) => (a.getAttribute('aria-label') || a.textContent).trim());
      return { n: acts.length, text: acts.map((a) => a.textContent.trim()), href: acts.map((a) => a.getAttribute('href')),
        dupNames: names.filter((x, k) => x && names.indexOf(x) !== k) }; })()`;
    const open1 = await decideCount();
    out.decide1 = { ...(await ev(drawerDecide)), open: open1 };
    await shot("mapa-decidir");
    // decide one of them through the API, open the node again: the count follows
    const first = (await call("queue")).items.find((c) => c.id === open1[0]);
    out.decided = await call("decide", { item: first.id, effect: first.options[0].effect });
    await ev(`document.querySelector('.mp .note-drawer .nd-tools .ib:last-child').click()`);
    await until(drawerGone(".mp"), 3000);
    await ev(`document.querySelector('.mp').closest('.screen').lastroGraph().focus(${JSON.stringify(mapNode)})`);
    await until(drawerShown(".mp"));
    await until(`!!document.querySelector('.mp .note-drawer .nd-read')`);
    await sleep(400);
    out.decide2 = { ...(await ev(drawerDecide)), open: await decideCount() };

    // --- 014: Escape from anywhere closes the drawer, and the focus goes back -----------------------
    await ev(`location.hash = '#/decisoes'`);
    await until(`document.getElementById('shell').getAttribute('data-route') === 'decisoes'`);
    await sleep(500);
    await ev(`(() => { const a = document.querySelector('.card .loc'); a.focus(); a.click(); window.__opener = a; })()`);
    await until(drawerShown(".dec"));
    await sleep(500);
    await ev(`document.activeElement.blur()`);
    out.escFrom = await ev(`document.activeElement.tagName`);
    await key("Escape", "Escape");
    out.escClosed = await until(`!(${drawerShown(".dec")})`, 1500);
    await sleep(400);
    out.escFocus = await ev(`document.activeElement === window.__opener`);

    // --- the Reader ------------------------------------------------------------------------------
    await ev(`location.hash = '#/leitor?f=studio/constitution.md&l=7'`);
    await until(`!!document.querySelector('.rd-page .is-target')`);
    await sleep(600);
    // 011b: the panel does not repeat the note's sentences, and no two of its cards are the same
    out.facts = await ev(`(async () => {
      const note = await fetch('/api/file?path=studio%2Fconstitution.md', { headers: { 'X-Lastro-Token': sessionStorage.getItem('lastro-token') } }).then((r) => r.json());
      const words = (s) => s.toLowerCase().replace(/[^a-z0-9à-ú]+/g, ' ').trim().split(' ').filter(Boolean);
      const panel = ' ' + words(document.querySelector('.rd-facts').textContent).join(' ') + ' ';
      let repeated = 0;
      for (const line of note.text.split('\\n')) { const w = words(line); for (let k = 0; k + 9 <= w.length; k++) if (panel.includes(' ' + w.slice(k, k + 9).join(' ') + ' ')) { repeated++; break; } }
      const cards = [...document.querySelectorAll('.rd-facts .fact')].map((f) => f.textContent.trim());
      return { cards: cards.length, repeated, identical: cards.filter((x, k) => cards.indexOf(x) !== k).length };
    })()`);
    await shot("leitor-painel");
    // 031: each bar in the margin says what its colour means
    out.bars = await ev(`(() => { const b = [...document.querySelectorAll('.rd-page .has-fact')]; return { n: b.length, tips: b.filter((x) => { const s = x.querySelector(':scope > .fact-bar[data-tip]'); return s && s.getAttribute('data-tip').trim(); }).length,
      sample: [...new Set(b.map((x) => (x.querySelector(':scope > .fact-bar') || {}).getAttribute?.('data-tip')))].slice(0, 6) }; })()`);
    // 043: the tree names files as the cards and the drawer do, with ".md"
    out.treeNames = await ev(`[...document.querySelectorAll('.rd .tree-file span')].slice(0, 40).map((s) => s.textContent).filter((n) => !/\\.md$/i.test(n))`);
    // 021: "/" goes to the search
    await ev(`document.activeElement.blur()`);
    await key("/", "Slash", "/");
    await sleep(150);
    out.slash = await ev(`document.activeElement === document.querySelector('.rd .tree-q')`);
    // 016: a search that finds nothing says so and offers to clear it
    await ev(`(() => { const q = document.querySelector('.rd .tree-q'); q.value = 'zzqx-nothing'; q.dispatchEvent(new Event('input')); })()`);
    await sleep(400);
    out.searchNone = await ev(`(() => { const n = document.querySelector('.rd .tree-none'); return n && n.getClientRects().length ? { text: n.textContent.trim(), clear: !!n.querySelector('button') } : null; })()`);
    await shot("leitor-busca-vazia");
    if (out.searchNone && out.searchNone.clear) {
      await ev(`document.querySelector('.rd .tree-none button').click()`);
      await sleep(300);
      out.searchCleared = await ev(`document.querySelector('.rd .tree-q').value === '' && document.querySelectorAll('.rd .tree-file').length > 0`);
    }
    // 022: editing marks the line being read, and the mark follows the scroll
    await ev(`[...document.querySelectorAll('.rd-bar .seg button')][1].click()`);
    await until(`!!document.querySelector('.rd-page textarea.rd-edit')`);
    await sleep(500);
    out.editMark = await ev(`(() => { const a = document.querySelector('.rd-page textarea.rd-edit'); const m = document.querySelector('.rd-page .ed-mark');
      if (!m) return null; const s = getComputedStyle(m), mr = m.getBoundingClientRect(), ar = a.getBoundingClientRect();
      const lh = parseFloat(getComputedStyle(a).lineHeight);
      const caretRow = a.value.slice(0, a.selectionStart).split('\\n').length;
      return { opacity: +s.opacity, h: Math.round(mr.height), lh, inside: mr.top >= ar.top - 1 && mr.bottom <= ar.bottom + 1, top: mr.top, caretRow, bg: s.backgroundColor }; })()`);
    await shot("leitor-editor-linha");
    out.editMarkScroll = await ev(`(() => { const a = document.querySelector('.rd-page textarea.rd-edit'); const m = document.querySelector('.rd-page .ed-mark');
      if (!m) return null; const before = m.getBoundingClientRect().top; a.scrollTop += 40; a.dispatchEvent(new Event('scroll'));
      return new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(() => r({ moved: Math.round(before - m.getBoundingClientRect().top), scrolled: a.scrollTop })))); })()`);
    await sleep(4500);
    out.editMarkLater = await ev(`(() => { const m = document.querySelector('.rd-page .ed-mark'); return m ? +getComputedStyle(m).opacity : 0; })()`);
    // 040: every field has an id or a name
    out.unnamed = await ev(`[...document.querySelectorAll('.app-top input, .rd input, .rd textarea, .rd select, .note-drawer input, .note-drawer textarea')].filter((f) => !f.id && !f.name).map((f) => f.className || f.tagName)`);
    await ev(`[...document.querySelectorAll('.rd-bar .seg button')][0].click()`);
    await sleep(300);
    // 041: the theme button says which theme is on
    out.theme = await ev(`(() => { const b = document.getElementById('theme'); const one = [document.documentElement.getAttribute('data-theme'), b.getAttribute('aria-pressed')]; b.click();
      const two = [document.documentElement.getAttribute('data-theme'), b.getAttribute('aria-pressed')]; b.click(); return [one, two]; })()`);
    // 015: the frame's strings in the app's language
    out.lang = await ev(`document.documentElement.lang`);
    out.trailLabel = await ev(`document.getElementById('trail').getAttribute('aria-label')`);
    await ev(`location.hash = '#/leitor?f=studio/nao-existe.md'`);
    await until(`!!document.querySelector('.rd-page .state-box.bad')`);
    out.missing = await ev(`document.querySelector('.rd-page .state-box.bad p').textContent`);
  }
  console.log(JSON.stringify(out));
  ws.close();
}

main().catch((err) => { console.log(JSON.stringify({ error: String(err) })); process.exitCode = 1; })
  .finally(async () => { proc.kill(); await sleep(400); try { rmSync(profile, { recursive: true, force: true }); } catch (e) { /* a file held a moment longer */ } });
