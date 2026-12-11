// The sides, the theme and the new rule (QA-2026-12-10 F-14, F-15, F-16), in a real headless Chrome:
//
//   node tools/app_f3_check.mjs <chrome> <app url without hash> <mode> [width] [height]
//
// mode "theme": the theme button on Decisions, the Reader and the Map. Every element on screen is read on every
//   frame after the click: when the last one reaches its colour of the new theme, how many showed the old theme
//   after the first frame, how many colour transitions ran per element, and the Map's canvas.
// mode "sides": the Reader's tree and facts and the note drawer (Decisions and Map): dragging the grip and the
//   arrow keys change the width within limits, the fold button folds and opens, and both survive a reload; the
//   Map hears a drawer resized by a drag (its cover is measured again).
// mode "rule": openNewRule from the Map's screen: the editor, an empty and a long text refused, a draft saved.
// Prints one JSON line. The Chrome gets a throwaway profile and is closed here.

import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [chrome, base, mode, w, hgt] = process.argv.slice(2);
const width = parseInt(w || "1440", 10), height = parseInt(hgt || "900", 10);
const profile = mkdtempSync(join(tmpdir(), "lastro-cdp-"));
const proc = spawn(chrome, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run",
  "--no-default-browser-check", "--disable-extensions", "--hide-scrollbars", "about:blank"]);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  const port = await new Promise((resolve, reject) => {
    let text = "";
    const timer = setTimeout(() => reject(new Error("Chrome did not start")), 60000);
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
    if (r.result.exceptionDetails) throw new Error(expression.slice(0, 80) + " -> " + JSON.stringify(r.result.exceptionDetails).slice(0, 400));
    return r.result.result.value;
  };
  const until = async (expression, ms = 20000) => {
    for (let t = 0; t < ms; t += 80) { if (await ev(expression)) return true; await sleep(80); }
    return false;
  };
  const mouse = (type, x, y) => send("Input.dispatchMouseEvent", { type, x: Math.round(x), y: Math.round(y), button: "left", buttons: type === "mouseReleased" ? 0 : 1, clickCount: 1 });
  const key = async (k, code, vk) => {
    await send("Input.dispatchKeyEvent", { type: "keyDown", key: k, code, windowsVirtualKeyCode: vk });
    await send("Input.dispatchKeyEvent", { type: "keyUp", key: k, code, windowsVirtualKeyCode: vk });
  };
  const out = { errors };
  // F3_SHOTS=<folder>: screenshots at the moments that matter, to look at
  const shot = async (name) => { if (!process.env.F3_SHOTS) return; const s = await send("Page.captureScreenshot", { format: "png" }); writeFileSync(join(process.env.F3_SHOTS, `${width}-${name}.png`), Buffer.from(s.result.data, "base64")); };

  await send("Page.enable"); await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
  const go = async (hash, ready) => {
    await send("Page.navigate", { url: base + hash });
    const ok = await until(ready);
    await sleep(900);
    return ok;
  };

  // Every element on screen, its painted colours read on each frame after the theme button's click, until a
  // second has passed; then, per element, the last frame it still differed from where it settled.
  const THEME = `new Promise((done) => {
    const root = document.documentElement;
    const seen = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth && !e.closest('[data-hidden], [hidden]'); };
    const els = [...document.querySelectorAll('body, body *')].filter((e) => !(e instanceof SVGElement && e.tagName !== 'svg') && seen(e)).slice(0, 2500);
    const read = (e) => { const s = getComputedStyle(e); return s.backgroundColor + '|' + s.color + '|' + s.borderTopColor; };
    const canvas = document.querySelector('.screen:not([data-hidden]) canvas.map');
    const g = canvas ? canvas.getContext('2d', { willReadFrequently: true }) : null;
    const px = () => { if (!g) return null; const d = g.getImageData(Math.round(canvas.width * 0.5), 6, 1, 1).data; return [d[0], d[1], d[2]]; };
    const before = els.map(read);
    const pxBefore = px();
    const frames = [];
    const t0 = performance.now();
    document.getElementById('theme').click();
    const tClick = performance.now() - t0;
    let colourRuns = 0, views = false, runOn = [];
    const runs = () => { const list = document.getAnimations().filter((a) => a instanceof CSSTransition && /color|background|fill|stroke|shadow/.test(a.transitionProperty));
      if (list.length > colourRuns) { colourRuns = list.length; runOn = [...new Set(list.map((a) => { const e = a.effect.target; return (e.className && e.className.baseVal === undefined ? e.className : e.tagName) + ':' + a.transitionProperty; }))].slice(0, 8); }
      views = views || document.getAnimations().some((a) => a.effect && a.effect.pseudoElement && a.effect.pseudoElement.startsWith('::view-transition')); };
    const rec = (ts) => {
      frames.push({ t: Math.round(performance.now() - t0), v: els.map(read), px: px() });
      runs();
      if (performance.now() - t0 < 1200) requestAnimationFrame(rec); else finish();
    };
    requestAnimationFrame(rec);
    function finish() {
      const end = frames[frames.length - 1];
      let last = 0, oldAfterFirst = 0, sample = [];
      els.forEach((e, k) => {
        if (before[k] === end.v[k]) return;
        let lastDiff = -1;
        frames.forEach((f, i) => { if (f.v[k] !== end.v[k]) lastDiff = i; });
        if (lastDiff >= 0) { last = Math.max(last, frames[lastDiff + 1] ? frames[lastDiff + 1].t : end.t); }
        if (lastDiff >= 1) { oldAfterFirst++; if (sample.length < 6) sample.push((e.className && e.className.baseVal === undefined ? e.className : e.tagName) + ' ' + frames[1].v[k] + ' -> ' + end.v[k]); }
      });
      const changed = els.filter((e, k) => before[k] !== end.v[k]).length;
      // the frame each changed element reached its settled colours: one frame for all of them is "together"
      const settle = new Set();
      els.forEach((e, k) => { if (before[k] === end.v[k]) return; let i = frames.length - 1; while (i > 0 && frames[i - 1].v[k] === end.v[k]) i--; settle.add(i); });
      const firstAll = frames[0] ? els.every((e, k) => frames[0].v[k] === end.v[k]) : false;
      // the canvas: the frame its pixel reached the one it settled on
      let pxAt = null, pxIndex = null;
      if (pxBefore) { const fin = end.px.join(); const i = frames.findIndex((f, j) => frames.slice(j).every((x) => x.px.join() === fin)); pxAt = i >= 0 ? frames[i].t : null; pxIndex = i; }
      done({ elements: els.length, changed, firstFrame: frames[0] ? frames[0].t : null, firstAll, last, oldAfterFirst, sample,
        settleFrames: [...settle].sort((a, b) => a - b), settleAt: [...settle].map((i) => frames[i].t).sort((a, b) => a - b),
        colourRuns, runOn, tClick, views, theme: root.getAttribute('data-theme'),
        canvas: pxBefore ? { before: pxBefore, after: end.px, settledAt: pxAt, settleFrame: pxIndex, firstFrame: frames[0].px } : null,
        frames: frames.length });
    }
  })`;

  if (mode === "theme") {
    out.loaded = await go("#/decisoes", `document.querySelectorAll('.card').length > 3`);
    out.decisoes = await ev(THEME);
    await sleep(400);
    out.decisoesBack = await ev(THEME);
    await sleep(400);
    out.loadedReader = await go("#/leitor?f=studio/constitution.md&l=17", `!!document.querySelector('.rd-read .md') && document.querySelectorAll('.rd-facts .fact').length > 0`);
    await sleep(2000); // the line opened at has played its highlight (screens.css .is-target, 1900 ms): only the theme changes colours now
    out.leitor = await ev(THEME);
    await sleep(400);
    out.loadedMap = await go("#/mapa", `(() => { const g = document.querySelector('.screen:not([data-hidden]) .mp'); const s = g && g.parentElement; return !!(s && s.lastroGraph && s.lastroGraph()) && !!document.querySelector('canvas.map'); })()`);
    await sleep(1500);
    out.mapa = await ev(THEME);
  }

  if (mode === "sides") {
    const rd = `document.querySelector('.rd')`;
    const colW = (sel) => `Math.round(document.querySelector('${sel}').getBoundingClientRect().width)`;
    out.loaded = await go("#/leitor?f=studio/constitution.md&l=17", `!!document.querySelector('.rd-read .md')`);
    out.grips = await ev(`[...document.querySelectorAll('.rd .side-grip')].map((g) => ({ side: g.getAttribute('data-side'), role: g.getAttribute('role'), label: g.getAttribute('aria-label'), now: g.getAttribute('aria-valuenow') }))`);
    out.treeBefore = await ev(colW(".rd-tree"));
    // drag the tree's grip 120 px to the right
    const grip = await ev(`(() => { const g = document.querySelector('.rd .side-grip[data-side="tree"]'); if (!g) return null; const r = g.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()`);
    if (grip) {
      await mouse("mouseMoved", grip.x, grip.y);
      await mouse("mousePressed", grip.x, grip.y);
      for (let k = 1; k <= 6; k++) { await mouse("mouseMoved", grip.x + k * 20, grip.y); await sleep(30); }
      await mouse("mouseReleased", grip.x + 120, grip.y);
      await sleep(400);
    }
    out.treeDragged = await ev(colW(".rd-tree"));
    await shot("tree-dragged");
    // far past the limit: held at the maximum
    if (grip) {
      await mouse("mousePressed", grip.x + 120, grip.y);
      await mouse("mouseMoved", grip.x + 900, grip.y);
      await mouse("mouseReleased", grip.x + 900, grip.y);
      await sleep(400);
    }
    out.treeMax = await ev(colW(".rd-tree"));
    // the keys on the facts grip: two Left = wider by two steps
    out.factsBefore = await ev(colW(".rd-facts"));
    await ev(`document.querySelector('.rd .side-grip[data-side="facts"]').focus()`);
    await key("ArrowLeft", "ArrowLeft", 37); await key("ArrowLeft", "ArrowLeft", 37);
    await sleep(400);
    out.factsKeys = await ev(colW(".rd-facts"));
    // fold the facts with the bar's button
    await ev(`document.querySelector('.rd-bar .rd-fold-facts').click()`);
    await sleep(500);
    out.factsFolded = await ev(`({ w: ${colW(".rd-facts")}, inert: document.querySelector('.rd-facts').inert, expanded: document.querySelector('.rd-bar .rd-fold-facts').getAttribute('aria-expanded'), doc: ${colW(".rd-doc")} })`);
    await shot("facts-folded");
    out.stored = await ev(`Object.fromEntries(Object.keys(localStorage).filter((k) => k.startsWith('lastro-side')).map((k) => [k, localStorage.getItem(k)]))`);
    // reload: the same widths and the facts still folded
    await go("#/leitor?f=studio/constitution.md&l=17", `!!document.querySelector('.rd-read .md')`);
    out.reloaded = await ev(`({ tree: ${colW(".rd-tree")}, facts: ${colW(".rd-facts")}, inert: document.querySelector('.rd-facts').inert })`);
    // open again with the button: the width it had
    await ev(`document.querySelector('.rd-bar .rd-fold-facts').click()`);
    await sleep(500);
    out.factsOpenAgain = await ev(colW(".rd-facts"));

    // --- the note drawer in Decisions: drag, then reload and open again --------------------------------
    await go("#/decisoes", `document.querySelectorAll('.card .loc').length > 0`);
    await ev(`document.querySelector('.card .loc').click()`);
    await until(`(() => { const d = document.querySelector('.dec .note-drawer'); return !!d && !d.hidden; })()`);
    await sleep(700);
    out.drawerBefore = await ev(colW(".dec .note-drawer"));
    const dg = await ev(`(() => { const g = document.querySelector('.dec .note-drawer .side-grip'); if (!g) return null; const r = g.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()`);
    if (dg) {
      await mouse("mouseMoved", dg.x, dg.y);
      await mouse("mousePressed", dg.x, dg.y);
      for (let k = 1; k <= 5; k++) { await mouse("mouseMoved", dg.x - k * 20, dg.y); await sleep(30); }
      await mouse("mouseReleased", dg.x - 100, dg.y);
      await sleep(500);
    }
    out.drawerDragged = await ev(`({ w: ${colW(".dec .note-drawer")}, listRight: Math.round(document.querySelector('.dec .dec-list > *').getBoundingClientRect().right), drawerLeft: Math.round(document.querySelector('.dec .note-drawer').getBoundingClientRect().left) })`);
    await shot("drawer-dragged");
    await ev(`document.querySelector('.dec .note-drawer .nd-fold').click()`);
    await sleep(500);
    out.drawerFolded = await ev(`({ w: ${colW(".dec .note-drawer")}, open: !document.querySelector('.dec .note-drawer').hidden })`);
    await shot("drawer-folded");
    await ev(`document.querySelector('.dec .note-drawer .nd-unfold').click()`);
    await sleep(500);
    out.drawerUnfolded = await ev(colW(".dec .note-drawer"));
    await go("#/decisoes", `document.querySelectorAll('.card .loc').length > 0`);
    await ev(`document.querySelector('.card .loc').click()`);
    await until(`(() => { const d = document.querySelector('.dec .note-drawer'); return !!d && !d.hidden; })()`);
    await sleep(700);
    out.drawerReloaded = await ev(colW(".dec .note-drawer"));

    // --- the Map: a drag reports the new width (onState), and the map's cover follows ----------------
    await go("#/mapa?n=" + encodeURIComponent("Decision/harvest-board-deploy-1a35bb"), `(() => { const d = document.querySelector('.mp .note-drawer'); return !!d && !d.hidden; })()`);
    await sleep(1200);
    // the cover the map was given, caught where the app gives it
    await ev(`(() => { const s = document.querySelector('.mp').parentElement; const g = s.lastroGraph(); window.__covers = []; const was = g.setCover; g.setCover = (c) => { window.__covers.push(c); return was.call(g, c); }; })()`);
    out.mapDrawerBefore = await ev(colW(".mp .note-drawer"));
    const mg = await ev(`(() => { const g = document.querySelector('.mp .note-drawer .side-grip'); if (!g) return null; const r = g.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()`);
    if (mg) {
      await mouse("mouseMoved", mg.x, mg.y);
      await mouse("mousePressed", mg.x, mg.y);
      for (let k = 1; k <= 4; k++) { await mouse("mouseMoved", mg.x - k * 20, mg.y); await sleep(40); }
      await mouse("mouseReleased", mg.x - 80, mg.y);
      await sleep(500);
    }
    out.mapDrawerDragged = await ev(colW(".mp .note-drawer"));
    out.mapCovers = await ev(`window.__covers.length`);
  }

  // a phone: no grip and no fold anywhere, the panels and the sheet as they were
  if (mode === "phone") {
    await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 2, mobile: true });
    const visible = (sel) => `[...document.querySelectorAll('${sel}')].filter((e) => e.getClientRects().length && getComputedStyle(e).display !== 'none' && !e.closest('[data-hidden]')).length`;
    out.loaded = await go("#/leitor?f=studio/constitution.md&l=17", `!!document.querySelector('.rd-read .md')`);
    let grips = await ev(visible(".side-grip"));
    out.treeButton = await ev(`(() => { const b = document.querySelector('.rd-bar .rd-fold-tree'); return !!b && b.getClientRects().length > 0; })()`);
    await go("#/decisoes", `document.querySelectorAll('.card .loc').length > 0`);
    await ev(`document.querySelector('.card .loc').click()`);
    await until(`(() => { const d = document.querySelector('.dec .note-drawer'); return !!d && !d.hidden; })()`);
    await sleep(700);
    grips += await ev(visible(".side-grip"));
    out.grips = grips;
    out.folds = await ev(visible(".nd-fold"));
    out.sheet = await ev(`(() => { const r = document.querySelector('.dec .note-drawer').getBoundingClientRect(); return { w: Math.round(r.width), left: Math.round(r.left) }; })()`);
  }

  if (mode === "rule") {
    out.loaded = await go("#/mapa", `(() => { const s = document.querySelector('.mp'); return !!(s && s.parentElement.lastroGraph && s.parentElement.lastroGraph()); })()`);
    out.versionBefore = await ev(`window.lastroCtx ? window.lastroCtx.version || 0 : null`);
    await ev(`import('/assets/screens/rule-new.js').then((m) => { window.__rule = m; window.__res = m.openNewRule(window.lastroCtx, { notebook: 'studio', near: 'Decision/harvest-board-deploy-1a35bb' }); return true; })`);
    await until(`!!document.querySelector('dialog.rn[open]')`);
    await sleep(600);
    out.editor = await ev(`(() => { const d = document.querySelector('dialog.rn'); return { nb: d.querySelector('.rn-nb').value, near: (d.querySelector('.rn-near') || {}).textContent || '', save: d.querySelector('.rn-save').disabled }; })()`);
    // long text: refused at the edge (the button stays off and the counter says it)
    await ev(`(() => { const a = document.querySelector('dialog.rn textarea'); a.value = 'x'.repeat(420); a.dispatchEvent(new Event('input')); })()`);
    out.long = await ev(`({ save: document.querySelector('dialog.rn .rn-save').disabled, over: document.querySelector('dialog.rn .rn-count').classList.contains('over') })`);
    await shot("rule-long");
    await ev(`(() => { const a = document.querySelector('dialog.rn textarea'); a.value = 'Run the smoke tests before every deploy of the harvest board.'; a.dispatchEvent(new Event('input')); })()`);
    await ev(`document.querySelector('dialog.rn .rn-save').click()`);
    out.result = await ev(`window.__res`);
    await sleep(300);
    out.closed = await ev(`!document.querySelector('dialog.rn[open]')`);
    out.toast = await ev(`document.getElementById('toast').hidden ? null : document.getElementById('toast').textContent`);
    out.versionAfter = await ev(`window.lastroCtx.version || 0`);
  }

  console.log(JSON.stringify(out));
  ws.close();
}

main().catch((err) => { console.log(JSON.stringify({ error: String(err && err.stack || err) })); process.exitCode = 1; })
  .finally(() => { proc.kill(); setTimeout(() => { try { rmSync(profile, { recursive: true, force: true }); } catch (e) { /* busy */ } }, 400); });
