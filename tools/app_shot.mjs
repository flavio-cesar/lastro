// One screenshot of a page in a headless Chrome with a real viewport (DevTools protocol, no dependency).
//
//   node tools/app_shot.mjs <chrome> <url> <width> <height> <out.png> [waitMs]
//
// Chrome's own --window-size cannot go below about 500 px on some systems, so a phone width is set
// with Emulation.setDeviceMetricsOverride instead. Prints one JSON line: {"pageScroll": 0|1, ...}.
// The Chrome gets a throwaway profile and is closed here.

import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [chrome, url, w, h, out, waitArg] = process.argv.slice(2);
const width = parseInt(w, 10), height = parseInt(h, 10), wait = parseInt(waitArg || "2600", 10);
const mobile = width < 768;
const profile = mkdtempSync(join(tmpdir(), "lastro-cdp-"));
const proc = spawn(chrome, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run",
  "--no-default-browser-check", "--disable-extensions", "--disable-background-networking", "--hide-scrollbars", "about:blank"]);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function browserPort() {
  return new Promise((resolve, reject) => {
    let text = "";
    const timer = setTimeout(() => reject(new Error("Chrome did not start")), 30000);
    proc.stderr.on("data", (chunk) => {
      text += chunk;
      const m = /DevTools listening on ws:\/\/127\.0\.0\.1:(\d+)\//.exec(text);
      if (m) { clearTimeout(timer); resolve(m[1]); }
    });
  });
}

async function main() {
  const port = await browserPort();
  let page = null;
  for (let k = 0; k < 50 && !page; k++) {
    const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
    page = list.find((t) => t.type === "page");
    if (!page) await sleep(100);
  }
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener("open", r, { once: true }));
  let id = 0;
  const waiting = new Map();
  const events = [];
  ws.addEventListener("message", (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.id && waiting.has(msg.id)) { waiting.get(msg.id)(msg); waiting.delete(msg.id); }
    else if (msg.method) events.push(msg.method);
  });
  const send = (method, params = {}) => new Promise((resolve) => {
    const n = ++id;
    waiting.set(n, resolve);
    ws.send(JSON.stringify({ id: n, method, params }));
  });
  await send("Page.enable");
  await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: mobile ? 2 : 1, mobile });
  if (mobile) await send("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  await send("Page.navigate", { url });
  for (let k = 0; k < 200 && !events.includes("Page.loadEventFired"); k++) await sleep(50);
  await sleep(wait);
  const probe = await send("Runtime.evaluate", {
    returnByValue: true,
    expression: `(() => { const p = document.scrollingElement || document.documentElement;
      return { pageScroll: (p.scrollHeight > innerHeight + 1 || p.scrollWidth > innerWidth + 1) ? 1 : 0,
               reported: document.documentElement.getAttribute("data-page-scroll"), width: innerWidth, height: innerHeight }; })()`,
  });
  const shot = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(out, Buffer.from(shot.result.data, "base64"));
  console.log(JSON.stringify(probe.result.result.value));
  ws.close();
}

main().catch((err) => { console.log(JSON.stringify({ error: String(err) })); process.exitCode = 1; })
  .finally(async () => {
    proc.kill();
    await sleep(400);
    try { rmSync(profile, { recursive: true, force: true }); } catch (e) { /* Chrome may hold a file a moment longer */ }
  });
