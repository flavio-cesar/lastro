// The Decisions screen against the QA of 09/12/2026, in a real headless Chrome (DevTools protocol, no dependency):
//
//   node tools/app_decisions_check.mjs <chrome> <app url without hash> <width> <height> [shots folder]
//
// On the invented notebook in Portuguese (`lastro app --demo --lang pt`):
//   002  no two cards with the same places (file:line) and the same title
//   011  the blocking count at most twice in the first fold
//   013  "Later" keeps the card in view, last in its group, with the "Later" mark; menu and head agree
//   017  the filters' accessible names follow the numbers shown; undo gives the focus back to the card
//   030  keys on the card in focus (A decides, never while typing), shown in the buttons' tooltips
//   015  no unfinished sentence and no English in the screen's own words
//   003  "Other: write it" says what it does: the new text is kept, the file changes when applied
//   004  a conflict with no proposal offers "A holds" and "B holds", each with the file of its side
//   019  opening it brings the whole composer into view, and its button is never alone on a row
// Prints one JSON line. The Chrome gets a throwaway profile and is closed here.

import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [chrome, base, w, hgt, shots] = process.argv.slice(2);
const width = parseInt(w || "1440", 10), height = parseInt(hgt || "900", 10);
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
    writeFileSync(join(shots, `${name}_${width}x${height}.png`), Buffer.from(s.result.data, "base64"));
  };
  const press = async (key) => {
    const code = "Key" + key.toUpperCase();
    await send("Input.dispatchKeyEvent", { type: "keyDown", key, code, text: key, windowsVirtualKeyCode: key.toUpperCase().charCodeAt(0) });
    await send("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode: key.toUpperCase().charCodeAt(0) });
  };
  const out = { errors };
  const counts = `({ menu: document.getElementById('badge').textContent, head: document.querySelector('.dec-sum .num').textContent,
    blk: document.querySelector('.dec-sum .blk').hidden ? '' : document.querySelector('.dec-sum .blk').textContent.replace(/^·/, '').trim(),
    chips: [...document.querySelectorAll('.dec-chip')].map((c) => ({ shown: c.querySelector('.n').textContent, name: c.getAttribute('aria-label') })) })`;

  await send("Page.enable"); await send("Runtime.enable"); await send("Log.enable");
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
  await send("Page.navigate", { url: base + "#/decisoes" });
  out.loaded = await until(`document.querySelectorAll('.card').length > 3`);
  await sleep(900);
  await shot("dec-01-primeira-dobra");

  // 011: the blocking count in the first fold
  out.blockingInFold = await ev(`(() => {
    const seen = (el) => { if (!el || el.hidden || el.closest('[hidden]')) return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.top < innerHeight && r.bottom > 0; };
    const places = [document.querySelector('.dec-sum .blk'), ...document.querySelectorAll('.dec-chip'), ...document.querySelectorAll('.grp-title'), ...document.querySelectorAll('.card .lb-prio')]
      .filter((el) => el && seen(el) && /bloqueante/i.test(el.textContent + ' ' + (el.getAttribute('aria-label') || '')));
    return places.map((el) => el.className);
  })()`);

  // 002: open the folded group, then group the cards by their places and title
  await ev(`(() => { const f = document.querySelector('.fold'); if (f) f.click(); })()`);
  await sleep(500);
  out.twins = await ev(`(() => {
    const seen = new Map();
    for (const c of document.querySelectorAll('.card')) {
      const key = [...c.querySelectorAll('a.loc')].map((a) => a.getAttribute('href')).sort().join('|') + '#' + c.querySelector('h3').textContent;
      seen.set(key, (seen.get(key) || 0) + 1);
    }
    return { cards: document.querySelectorAll('.card').length, repeated: [...seen.values()].filter((n) => n > 1).length };
  })()`);

  // 015: the screen's own words, in Portuguese and whole
  out.words = await ev(`(() => {
    const own = [...document.querySelectorAll('.card-label, .card-title, .card-why, .opt-label, .opt-sug, .grp-title, .dec-sum, .fold')].map((e) => e.textContent.trim());
    const attrs = [...document.querySelectorAll('.dec [aria-label], .dec [data-tip]')].flatMap((e) => [e.getAttribute('aria-label'), e.getAttribute('data-tip')]).filter(Boolean);
    const all = [...own, ...attrs];
    const english = all.filter((s) => /\\b(the|and|of|is|it|Other|Later|Blocking|Important|Decided|Record|Undo|Key|replaced|wins|holds|note|write)\\b/.test(s));
    const unfinished = [...document.querySelectorAll('.card-why')].map((e) => e.textContent).filter((s) => /(substituiu|revogou|substitui)\\.$/.test(s) || /não escolhe|Basta uma/.test(s));
    return { english, unfinished, why: [...new Set([...document.querySelectorAll('.card-why')].map((e) => e.textContent))] };
  })()`);

  // 004: with no proposal, "A holds" and "B holds" with the file of their side, on the keys A and B
  out.noWinner = await ev(`(() => { const c = [...document.querySelectorAll('.card')].find((x) => /Conflito/.test(x.querySelector('.lb-kind').textContent));
    if (!c) return null; c.scrollIntoView({ block: 'center' });
    return { options: [...c.querySelectorAll('.dec-opt')].map((b) => [b.dataset.effect, b.querySelector('.opt-label').textContent, b.dataset.key || null,
      (b.querySelector('.opt-file') || {}).textContent || null]),
      rows: new Set([...c.querySelectorAll('.dec-opt')].map((b) => Math.round(b.getBoundingClientRect().top))).size, diffs: [...c.querySelectorAll('.loc-diff')].map((m) => m.textContent), whole: [...c.querySelectorAll('.loc-path')].map((p) => p.textContent), sides: [...c.querySelectorAll('.loc-path')].map((p) => p.dataset.path.split('/').pop().split(':')[0]) }; })()`);
  await sleep(300);
  await shot("dec-00-conflito");

  // 030: the keys are in the tooltips of the buttons
  out.keyTips = await ev(`(() => { const c = document.querySelector('.card'); return { options: [...c.querySelectorAll('.dec-opt')].map((b) => [b.getAttribute('data-tip'), b.getAttribute('aria-keyshortcuts')]),
    later: c.querySelector('.card-tools .later').getAttribute('data-tip'),
    // the letters shown on the buttons themselves: A and B in the emblems, D and E in small rings
    shown: (() => { const o = [...document.querySelectorAll('.card')].find((x) => x.querySelector('.dec-opt.other'));
      const seen = (e) => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
      const later = c.querySelector('.card-tools .later .key-hint'), other = o && o.querySelector('.dec-opt.other .key-hint');
      const box = (e) => { const r = e.getBoundingClientRect(), p = e.parentElement.getBoundingClientRect(); return r.left >= p.left - 0.5 && r.right <= p.right + 0.5 && r.top >= p.top - 0.5 && r.bottom <= p.bottom + 0.5; };
      return { D: seen(later) ? later.textContent : null, E: seen(other) ? other.textContent : null, inside: !!later && !!other && box(later) && box(other),
        emblems: [...c.querySelectorAll('.dec-opt .emb')].map((e) => e.textContent).filter(Boolean) }; })() }; })()`);

  // 013: "Later" on the first card
  await ev(`(() => { document.querySelector('.dec-list').scrollTop = 0; })()`);
  await sleep(300);
  const laterId = await ev(`document.querySelector('.card').dataset.item`);
  await ev(`document.querySelector('.card .card-tools .later').click()`);
  await sleep(900);
  out.later = await ev(`(() => { const c = document.querySelector('[data-item="${laterId}"]'); if (!c) return { present: false };
    const box = c.closest('.grp'); const cards = [...box.querySelectorAll('.card')]; const r = c.getBoundingClientRect();
    return { present: true, mark: !!c.querySelector('.lb-later'), last: cards[cards.length - 1] === c, height: Math.round(r.height), ...${counts} }; })()`);
  await shot("dec-02-depois");
  await sleep(6500); // sent after the undo window: the server's counts must still agree
  out.laterSent = await ev(`(() => { const c = document.querySelector('[data-item="${laterId}"]'); return { present: !!c, mark: !!(c && c.querySelector('.lb-later')), ...${counts} }; })()`);

  // 030 and 017: the key A decides the card in focus; the names of the filters follow; undo gives the focus back
  const keyCard = await ev(`(() => { const c = [...document.querySelectorAll('.card')].find((x) => x.querySelector('.dec-opt[data-key="A"]') && !x.querySelector('.lb-later'));
    c.scrollIntoView({ block: 'center' }); return c.dataset.item; })()`);
  await sleep(300);
  out.keyIndex = await ev(`[...document.querySelectorAll('.card')].indexOf(document.querySelector('[data-item="${keyCard}"]'))`);
  const before = await ev(counts);
  await ev(`document.querySelector('[data-item="${keyCard}"]').focus()`);
  await press("a");
  await sleep(150);
  out.keyChosen = await ev(`!!document.querySelector('[data-item="${keyCard}"] .dec-opt.chosen')`);
  await until(`!document.querySelector('[data-item="${keyCard}"]')`, 4000);
  await until(`!!(document.activeElement && document.activeElement.classList.contains('card'))`, 2500);
  out.afterKey = { before, after: await ev(counts), toast: await ev(`document.querySelector('.toast-text') && document.querySelector('.toast-text').textContent`),
    focusOnCard: await ev(`!!(document.activeElement && document.activeElement.classList.contains('card'))`) };
  await shot("dec-03-tecla-a");
  await ev(`document.querySelector('.toast-act').click()`);
  await until(`!!document.querySelector('[data-item="${keyCard}"]')`, 4000);
  await sleep(900);
  out.undo = { index: await ev(`[...document.querySelectorAll('.card')].indexOf(document.querySelector('[data-item="${keyCard}"]'))`),
    focused: await ev(`document.activeElement === document.querySelector('[data-item="${keyCard}"]')`), ...(await ev(counts)) };

  // 019 and 003: "Other: write it" on the memory card, its answers at the bottom of the list
  out.otherRows = await ev(`[...document.querySelectorAll('.card')].filter((c) => c.querySelector('.dec-opt.other')).map((c) => {
    const opts = [...c.querySelectorAll('.dec-opt')]; const top = Math.round(c.querySelector('.dec-opt.other').getBoundingClientRect().top);
    return { rows: new Set(opts.map((b) => Math.round(b.getBoundingClientRect().top))).size,
      sharing: opts.filter((b) => Math.abs(Math.round(b.getBoundingClientRect().top) - top) < 4).length }; })`);
  const memo = await ev(`(() => { const c = [...document.querySelectorAll('.card')].find((x) => x.querySelector('.dec-opt.other') && /Memória/.test(x.querySelector('.lb-kind').textContent));
    const l = document.querySelector('.dec-list'); const lr = l.getBoundingClientRect(); const r = c.getBoundingClientRect();
    l.scrollTop += r.bottom - lr.bottom + 4; return c.dataset.item; })()`);
  await sleep(400);
  out.otherRow = await ev(`(() => { const c = document.querySelector('[data-item="${memo}"]'); const opts = [...c.querySelectorAll('.dec-opt')];
    const other = c.querySelector('.dec-opt.other'); const top = Math.round(other.getBoundingClientRect().top);
    return { buttons: opts.length, rows: new Set(opts.map((b) => Math.round(b.getBoundingClientRect().top))).size,
      sharing: opts.filter((b) => Math.abs(Math.round(b.getBoundingClientRect().top) - top) < 4).length }; })()`);
  await ev(`document.querySelector('[data-item="${memo}"] .dec-opt.other').click()`);
  await until(`!!document.querySelector('[data-item="${memo}"] .other-text')`);
  await sleep(900);
  out.composer = await ev(`(() => { const c = document.querySelector('[data-item="${memo}"]'); const b = c.querySelector('.other-acts .opt.primary').getBoundingClientRect();
    const l = document.querySelector('.dec-list').getBoundingClientRect();
    return { label: c.querySelector('.other-label').textContent, buttonBottom: Math.round(b.bottom), listBottom: Math.round(l.bottom), viewport: innerHeight,
      focusInField: document.activeElement === c.querySelector('.other-text') }; })()`);
  await shot("dec-04-outra-escrever");
  // typing "a" in the field writes, it does not decide
  await press("a");
  await sleep(200);
  out.typed = await ev(`(() => { const c = document.querySelector('[data-item="${memo}"]'); return { value: c.querySelector('.other-text').value, chosen: !!c.querySelector('.dec-opt.chosen'), leaving: c.classList.contains('leaving') }; })()`);
  await ev(`(() => { const f = document.querySelector('[data-item="${memo}"] .other-text'); f.value = 'Revisão semanal na sexta, às 16h.'; f.dispatchEvent(new Event('input')); })()`);
  await ev(`document.querySelector('[data-item="${memo}"] .other-acts .opt.primary').click()`);
  await sleep(400);
  out.otherToast = await ev(`document.querySelector('.toast-text') && document.querySelector('.toast-text').textContent`);
  await shot("dec-05-texto-guardado");
  console.log(JSON.stringify(out));
  ws.close();
}

main().catch((err) => { console.log(JSON.stringify({ error: String(err) })); process.exitCode = 1; })
  .finally(async () => { proc.kill(); await sleep(400); try { rmSync(profile, { recursive: true, force: true }); } catch (e) { /* a file held a moment longer */ } });
