// The third QA round of the app (QA-2026-12-09-201 to 208 and 103), in a real headless Chrome (DevTools protocol):
//
//   node tools/app_qa3_check.mjs <chrome> <app url without hash> <a note with a long file name> [shots folder]
//
// 103: with exactly one blocking card left, deciding by key leaves the title right (the word follows its
//      number, the blocking part goes with the last one).
// 205: opening the drawer narrows the list over several frames; the card clicked stays, the one below follows.
// 208: no line of a card shows above the group title that sticks at the top of the list.
// 201: the toast after "Other: write it" shows the whole text, file and line included (1440, 1100, 390).
// 206: the note chip names the note the cards are about, and each card marks its side on that note.
// 202: after a decision, the Map's drawer counts "Decide · N" again, with no reload.
// 203: at 390 the Reader and the drawer fit the screen with a long file name: no line cut, every control of
//      the file's bar on screen and at least 44 px to touch.
// 204: at 390 every step of the trail on screen can be read (whole, or cut with an ellipsis), with no gap.
// Prints one JSON line. The Chrome gets a throwaway profile and is closed here.

import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { inflateSync } from "node:zlib";

const [chrome, base, longPath, shots] = process.argv.slice(2);
const profile = mkdtempSync(join(tmpdir(), "lastro-cdp-"));
const proc = spawn(chrome, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run",
  "--no-default-browser-check", "--disable-extensions", "--hide-scrollbars", "about:blank"]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const AGENDA_NOTE = "claude-memory/feedback-read-whole-agenda.md";
const AGENDA_NODE = "Rule/agenda-at-session-start-12bdcc"; // a rule written in four files, three cards about it

// The rows of a PNG screenshot as [r, g, b] pixels (8-bit RGB or RGBA, no interlace: what Chrome writes).
function pngRows(buf) {
  let at = 8, w = 0, h = 0, channels = 4;
  const idat = [];
  while (at < buf.length) {
    const len = buf.readUInt32BE(at), type = buf.toString("ascii", at + 4, at + 8), data = buf.subarray(at + 8, at + 8 + len);
    if (type === "IHDR") { w = data.readUInt32BE(0); h = data.readUInt32BE(4); channels = data[9] === 6 ? 4 : 3; }
    if (type === "IDAT") idat.push(data);
    at += 12 + len;
  }
  const raw = inflateSync(Buffer.concat(idat));
  const stride = w * channels, rows = [];
  let prev = Buffer.alloc(stride);
  for (let y = 0; y < h; y++) {
    const f = raw[y * (stride + 1)], line = Buffer.from(raw.subarray(y * (stride + 1) + 1, (y + 1) * (stride + 1)));
    for (let i = 0; i < stride; i++) {
      const a = i >= channels ? line[i - channels] : 0, b = prev[i], c = i >= channels ? prev[i - channels] : 0;
      const p = a + b - c, pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c);
      line[i] = (line[i] + [0, a, b, (a + b) >> 1, pa <= pb && pa <= pc ? a : pb <= pc ? b : c][f]) & 255;
    }
    const px = [];
    for (let x = 0; x < w; x++) px.push([line[x * channels], line[x * channels + 1], line[x * channels + 2]]);
    rows.push(px);
    prev = line;
  }
  return rows;
}
// how far the pixels of one row are from one flat colour: the largest channel distance from the row's median
function rowSpread(row) {
  const med = [0, 1, 2].map((c) => row.map((p) => p[c]).sort((x, y) => x - y)[row.length >> 1]);
  return Math.max(...row.map((p) => Math.max(...p.map((v, c) => Math.abs(v - med[c])))));
}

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
  const key = async (k) => {
    const code = "Key" + k.toUpperCase();
    await send("Input.dispatchKeyEvent", { type: "keyDown", key: k, code, text: k, windowsVirtualKeyCode: k.toUpperCase().charCodeAt(0) });
    await send("Input.dispatchKeyEvent", { type: "keyUp", key: k, code, windowsVirtualKeyCode: k.toUpperCase().charCodeAt(0) });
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

  await send("Page.enable"); await send("Runtime.enable");
  await size(1440, 900);
  await send("Page.navigate", { url: base + "#/decisoes" });
  out.loaded = await until(`document.querySelectorAll('.card').length > 3`);
  await sleep(900);

  // --- 103: two blocking cards; each decided by its key, the title follows -----------------------------
  const title = `(() => { const s = document.querySelector('.dec-sum'); const b = s.querySelector('.blk'); return { text: s.innerText.replace(/\\s+/g, ' ').trim(), blk: b && !b.hidden ? b.textContent.replace(/\\s+/g, ' ').trim() : null }; })()`;
  out.t103 = { start: await ev(title), steps: [] };
  for (let k = 0; k < 2; k++) {
    const target = await ev(`(() => { const c = document.querySelector('.grp[data-group="blocking"] .card:not(.leaving)'); if (!c) return null; c.focus(); return c.dataset.item; })()`);
    if (!target) break;
    await key("a");
    await until(`!document.querySelector('[data-item="${target}"]') || document.querySelector('[data-item="${target}"]').classList.contains('leaving')`, 3000);
    await sleep(400);
    out.t103.steps.push({ item: target, ...(await ev(title)) });
  }
  await sleep(900);

  // --- 205 and 208 at 1440: the drawer narrows the list over frames; the sticky group title covers the cards
  await ev(`(() => { const l = document.querySelector('.dec-list'); const cards = [...l.querySelectorAll('.card')].filter((c) => c.querySelector('.loc'));
    const c = cards[1] || cards[0]; l.scrollTop += c.getBoundingClientRect().top - l.getBoundingClientRect().top - 90; })()`);
  await sleep(400);
  out.t205 = await ev(`new Promise((done) => {
    const l = document.querySelector('.dec-list'), lr = l.getBoundingClientRect();
    const cards = [...l.querySelectorAll('.card')];
    const k = cards.findIndex((c) => c.querySelector('.loc') && c.getBoundingClientRect().top > lr.top + 10 && cards[cards.indexOf(c) + 1]);
    const card = cards[k], below = cards[k + 1];
    const read = () => { const a = card.getBoundingClientRect(), b = below.getBoundingClientRect(); return [Math.round(a.top * 10) / 10, Math.round(a.width), Math.round(b.top * 10) / 10]; };
    const frames = [[0, ...read()]];
    const t0 = performance.now();
    // read what is painted: after every rAF callback of the frame (setTimeout after the frame)
    const rec = () => setTimeout(() => { frames.push([Math.round(performance.now() - t0), ...read()]); if (performance.now() - t0 < 900) requestAnimationFrame(rec); else done(frames); }, 0);
    requestAnimationFrame(rec);
    card.querySelector('.loc').click();
  })`);
  await sleep(500);
  await shot("205-gaveta-aberta");
  await ev(`document.querySelector('.dec .note-drawer .nd-tools .ib:last-child').click()`);
  await until(`document.querySelector('.dec .note-drawer').hidden`, 3000);
  await sleep(500);
  // 208: scroll the list step by step so the cards' lines pass under the stuck group title, and read the
  // pixels of the rows at the list's top edge (the one above it and the first one of the list): each row is
  // one flat colour (the head, or the title), never a sliver of a card's text. The stuck title also reaches
  // above the list's edge (cover), so no rounding of the scroll can leave a row of a card between them.
  out.t208 = { probes: 0, leaks: [] };
  for (let by = 120.3; by < 480; by += 2.37) {
    const at = await ev(`(() => { const l = document.querySelector('.dec-list'); l.scrollTop = ${by};
      const lr = l.getBoundingClientRect(); const grp = [...l.querySelectorAll('.grp-title')].find((g) => g.getBoundingClientRect().top <= lr.top + 2 && g.getBoundingClientRect().bottom > lr.top + 4);
      const card = [...l.querySelectorAll('.card')].find((c) => { const r = c.getBoundingClientRect(); return r.top < lr.top - 4 && r.bottom > lr.top + 4; });
      if (!grp || !card) return null;
      const cr = card.getBoundingClientRect();
      return { x: Math.round(cr.left + 24), w: Math.round(cr.width - 48), y: Math.floor(lr.top) - 1, top: lr.top, scroll: l.scrollTop, cover: lr.top - grp.getBoundingClientRect().top }; })()`);
    if (!at) continue;
    await sleep(30);
    const png = await send("Page.captureScreenshot", { format: "png", clip: { x: at.x, y: at.y, width: at.w, height: 3, scale: 1 } });
    const rows = pngRows(Buffer.from(png.result.data, "base64"));
    out.t208.probes++;
    out.t208.cover = Math.min(out.t208.cover ?? 99, Math.round(at.cover * 100) / 100);
    rows.forEach((row, k) => { const spread = rowSpread(row); if (spread > 40) out.t208.leaks.push({ y: at.y + k, spread, scroll: at.scroll, top: at.top }); });
  }
  await ev(`document.querySelector('.dec-list').scrollTop = 0`);

  // --- 201: the toast of "Other: write it", whole, with its file and line ---------------------------------
  const toastCheck = async (label) => {
    const target = await ev(`(() => { const s = document.querySelector('.screen .dec').closest('.screen').lastroDecisions.state;
      const c = s.items.find((x) => (x.edit_at || []).filter((p) => p.path).length === 1 && x.options.some((o) => o.effect === 'edit') && document.querySelector('[data-item="' + x.id + '"] .dec-opt.other'));
      if (!c) return null; const p = c.edit_at.find((q) => q.path); return { id: c.id, place: p.path.split('/').pop() + (p.line ? ':' + p.line : '') }; })()`);
    if (!target) return { label, none: true };
    await ev(`(() => { const b = document.querySelector('[data-item="${target.id}"] .dec-opt.other'); b.scrollIntoView({ block: 'center' }); b.click(); })()`);
    await until(`!!document.querySelector('[data-item="${target.id}"] .other-text')`);
    await ev(`(() => { const f = document.querySelector('[data-item="${target.id}"] .other-text'); f.value = 'Deploys go only through CI.'; f.dispatchEvent(new Event('input')); })()`);
    await sleep(200);
    await ev(`document.querySelector('[data-item="${target.id}"] .other-acts .opt.primary').click()`);
    await until(`!document.getElementById('toast').hidden && !!document.querySelector('#toast .toast-text')`);
    await sleep(500);
    const r = await ev(`(() => { const box = document.getElementById('toast'), tx = box.querySelector('.toast-text'); const b = box.getBoundingClientRect();
      const range = document.createRange(); range.selectNodeContents(tx); const rects = [...range.getClientRects()];
      const inside = rects.every((q) => q.left >= b.left - 0.5 && q.right <= b.right + 0.5 && q.top >= b.top - 0.5 && q.bottom <= b.bottom + 0.5 && q.right <= innerWidth && q.left >= 0);
      const tr = tx.getBoundingClientRect();
      const clipped = rects.some((q) => q.right > tr.right + 0.5 || q.bottom > tr.bottom + 0.5);
      return { text: tx.textContent, sw: tx.scrollWidth, cw: tx.clientWidth, sh: tx.scrollHeight, ch: tx.clientHeight, inside, clipped,
        lines: new Set(rects.map((q) => Math.round(q.top))).size, box: [Math.round(b.left), Math.round(b.right)], vw: innerWidth }; })()`);
    await shot("201-aviso");
    await ev(`document.querySelector('#toast .toast-act').click()`); // undo: nothing is sent
    await until(`!!document.querySelector('[data-item="${target.id}"]:not(.leaving)')`, 4000);
    await sleep(600);
    return { label, place: target.place, ...r };
  };
  out.t201 = [await toastCheck("1440")];

  // --- 206: the chip names the note; each card marks its side on it ----------------------------------------
  await go(`#/decisoes?nota=${encodeURIComponent(AGENDA_NOTE)}&no=${encodeURIComponent(AGENDA_NODE)}`, `!!document.querySelector('.dec .chip-note') && document.querySelectorAll('.dec .card').length > 0 && !document.querySelector('.dec .sk-card')`);
  await sleep(700);
  out.t206 = await ev(`(async () => {
    const note = await fetch('/api/file?path=${encodeURIComponent(AGENDA_NOTE)}', { headers: { 'X-Lastro-Token': sessionStorage.getItem('lastro-token') } }).then((r) => r.json());
    const fact = note.facts.lines.find((f) => f.claim === ${JSON.stringify(AGENDA_NODE)});
    const chip = document.querySelector('.dec .chip-note');
    const cards = [...document.querySelectorAll('.dec .card')].map((c) => ({ id: c.dataset.item,
      marked: [...c.querySelectorAll('.dec-side.on-note')].map((s) => ((s.querySelector('.loc-path') || {}).dataset || {}).path || ''),
      rule: [...c.querySelectorAll('.dec-side.on-rule')].map((s) => ((s.querySelector('.loc-path') || {}).dataset || {}).path || ''),
      sides: [...c.querySelectorAll('.dec-side')].length }));
    return { chip: chip.querySelector('.lbl').textContent, label: chip.getAttribute('aria-label'), claimText: fact ? fact.text : null, file: ${JSON.stringify(AGENDA_NOTE.split("/").pop())}, cards };
  })()`);
  await shot("206-filtro");

  // --- 202: "Decide · N" in the Map's drawer, before and after a decision about the note ------------------
  const mapHash = `#/mapa?nb=studio&n=${encodeURIComponent(AGENDA_NODE)}`;
  const decideText = `(() => { const a = [...document.querySelectorAll('.mp .note-drawer a[href^="#/decisoes"]')].find((x) => x.getClientRects().length); return a ? a.textContent.trim() : null; })()`;
  const drawerDecide = `(() => { const d = document.querySelector('.mp .note-drawer'); return !!d && !d.hidden && !!d.querySelector('.nd-read') && !!d.querySelector('a[href^="#/decisoes"]'); })()`;
  await ev(`location.hash = ${JSON.stringify(mapHash)}`);
  await until(`(() => { const m = document.querySelector('.mp'); const g = m && m.closest('.screen').lastroGraph; return !!(g && g()); })()`, 30000);
  await sleep(1200);
  if (!(await ev(drawerDecide))) await ev(`document.querySelector('.mp').closest('.screen').lastroGraph().focus(${JSON.stringify(AGENDA_NODE)})`);
  const mapReady = await until(drawerDecide, 15000);
  await sleep(600);
  out.t202 = { mapReady, before: await ev(decideText) };
  if (!mapReady) out.t202.map = await ev(`(() => { const d = document.querySelector('.mp .note-drawer'); return { hash: location.hash, route: document.getElementById('shell').getAttribute('data-route'), drawer: !!d, hidden: d && d.hidden, html: d ? d.innerHTML.slice(0, 400) : null }; })()`);
  if (!mapReady) { console.log(JSON.stringify(out)); return; }
  await ev(`[...document.querySelectorAll('.mp .note-drawer a[href^="#/decisoes"]')].find((x) => x.getClientRects().length).click()`);
  await until(`document.getElementById('shell').getAttribute('data-route') === 'decisoes' && !!document.querySelector('.dec .chip-note') && !!document.querySelector('.dec .card .dec-opt')`);
  await sleep(700);
  out.t202.cardsBefore = await ev(`document.querySelectorAll('.dec .card').length`);
  // decided by a click, then straight to the Map: the drawer counts it at once, in its undo window (401)
  await ev(`document.querySelector('.dec .card .dec-opt:not(.other)').click()`);
  await sleep(700);
  await ev(`location.hash = ${JSON.stringify(mapHash)}`);
  await until(`document.getElementById('shell').getAttribute('data-route') === 'mapa'`);
  out.t202.after = (await until(`(${decideText}) !== ${JSON.stringify(out.t202.before)} && (${decideText}) !== null`, 6000)) ? await ev(decideText) : await ev(decideText);
  await shot("202-mapa-depois");
  await ev(`[...document.querySelectorAll('.mp .note-drawer a[href^="#/decisoes"]')].find((x) => x.getClientRects().length).click()`);
  await until(`document.getElementById('shell').getAttribute('data-route') === 'decisoes' && !!document.querySelector('.dec .chip-note') && !document.querySelector('.dec .sk-card')`);
  await sleep(800);
  out.t202.cardsAfter = await ev(`document.querySelectorAll('.dec .card').length`);
  await ev(`document.querySelector('.dec .chip-note').click()`); // all the cards again
  await until(`!document.querySelector('.dec .chip-note') && document.querySelectorAll('.dec .card').length > 3`);
  await sleep(600);

  // --- 201 at 1100 ---------------------------------------------------------------------------------------
  await size(1100, 700);
  await sleep(400);
  out.t201.push(await toastCheck("1100"));

  // --- 390: the toast, the trail, the Reader and the drawer -----------------------------------------------
  await size(390, 844);
  await sleep(500);
  out.t201.push(await toastCheck("390"));
  // what of a bar is on screen and how big its targets are
  const barFit = (sel) => `(() => { const bar = document.querySelector('${sel}'); if (!bar) return null;
    const vw = innerWidth; const ctl = [...bar.querySelectorAll('button, a')].filter((e) => e.getClientRects().length);
    const name = bar.querySelector('.rd-name > span:not(.rd-line):not(.rd-lock), .nd-name');
    return { vw, barRight: Math.round(bar.getBoundingClientRect().right), barSw: bar.scrollWidth, barCw: bar.clientWidth,
      controls: ctl.map((e) => { const r = e.getBoundingClientRect(); return { name: e.getAttribute('aria-label') || e.textContent.trim(), l: Math.round(r.left), r: Math.round(r.right), w: Math.round(r.width), h: Math.round(r.height) }; }),
      name: name ? { text: name.textContent, sw: name.scrollWidth, cw: name.clientWidth, ellipsis: getComputedStyle(name).textOverflow === 'ellipsis' } : null }; })()`;
  // every visible step of the trail: its text whole, or cut with an ellipsis and still a few letters wide
  const trailFit = `(() => { const nav = document.getElementById('trail'); if (nav.hidden) return { hidden: true };
    const lis = [...nav.querySelectorAll('.crumbs > li')].filter((li) => li.getClientRects().length && getComputedStyle(li).display !== 'none');
    const steps = lis.map((li) => { const s = li.querySelector('.crumb > span'); const r = li.querySelector('.crumb').getBoundingClientRect();
      return { text: s ? s.textContent : '', sw: s ? s.scrollWidth : 0, cw: s ? s.clientWidth : 0, ellipsis: s ? getComputedStyle(s).textOverflow === 'ellipsis' : false, l: r.left, r: r.right }; });
    const gaps = steps.slice(1).map((s, k) => Math.round(s.l - steps[k].r));
    const nr = nav.getBoundingClientRect();
    return { steps, gaps, overflow: steps.some((s) => s.r > nr.right + 0.5) }; })()`;
  const fitsRead = (sel) => `(() => { const vw = innerWidth; const els = [...document.querySelectorAll('${sel} *')].filter((e) => e.getClientRects().length && !e.closest('.md-code, .md-table'));
    const past = els.filter((e) => e.getBoundingClientRect().right > vw + 0.5).map((e) => e.tagName + '.' + e.className).slice(0, 5);
    const page = document.querySelector('${sel}').closest('.scroll');
    return { past, pageSw: page ? page.scrollWidth : 0, pageCw: page ? page.clientWidth : 0, docSw: document.documentElement.scrollWidth, vw }; })()`;

  out.t203 = {};
  for (const [label, path] of [["agents", "studio/guide/working-with-agents.md"], ["long", longPath]]) {
    await go(`#/leitor?f=${encodeURIComponent(path)}&l=3`, `!!document.querySelector('.rd-page .rd-read .md') && document.querySelector('.rd-name').textContent.includes(${JSON.stringify(path.split("/").pop())})`);
    await sleep(700);
    out.t203[label] = { bar: await ev(barFit(".rd-bar")), read: await ev(fitsRead(".rd-page")), trail: await ev(trailFit) };
    await shot(`203-leitor-${label}`);
  }
  // the drawer, from a card of Decisions, then on the long note
  await go("#/decisoes", `document.querySelectorAll('.dec .card .loc').length > 0`);
  await sleep(600);
  await ev(`(() => { const a = document.querySelector('.grp[data-group="important"] .card .loc') || document.querySelector('.dec .card .loc'); a.scrollIntoView({ block: 'center' }); a.click(); })()`);
  await until(`(() => { const d = document.querySelector('.dec .note-drawer'); return !d.hidden && !!d.querySelector('.nd-read .md'); })()`);
  await sleep(700);
  out.t204 = { decisions: await ev(trailFit) };
  out.t203.drawer = { bar: await ev(barFit(".dec .nd-head")), read: await ev(fitsRead(".dec .nd-body")) };
  await shot("204-gaveta");
  await ev(`document.querySelector('.dec').closest('.screen').lastroDecisions.drawer.open({ path: ${JSON.stringify(longPath)}, line: 3 })`);
  await until(`document.querySelector('.dec .nd-name').textContent === ${JSON.stringify(longPath.split("/").pop())} && !!document.querySelector('.dec .nd-read .md')`);
  await sleep(600);
  out.t203.drawerLong = { bar: await ev(barFit(".dec .nd-head")), read: await ev(fitsRead(".dec .nd-body")), trail: await ev(trailFit) };
  await shot("203-gaveta-longa");
  out.t204.reader = out.t203.agents.trail;
  out.t204.readerLong = out.t203.long.trail;
  console.log(JSON.stringify(out));
  ws.close();
}

main().catch((err) => { console.log(JSON.stringify({ error: String(err && err.stack || err) })); process.exitCode = 1; })
  .finally(async () => { proc.kill(); await sleep(400); try { rmSync(profile, { recursive: true, force: true }); } catch (e) { /* a file held a moment longer */ } });
