"""Measure the graph page in a headless Chrome: time to the first full drawing,
size of the first load and memory of the tab. Also takes screenshots.

    python tools/measure_graph.py time   <folder>/index.html [--runs 3]
    python tools/measure_graph.py memory <folder>/index.html [--wait 6]
    python tools/measure_graph.py live   <folder>/index.html [--wait 4]   real time: first frame, end of the opening, slowest frame, tab memory
    python tools/measure_graph.py overflow <folder>/index.html [--sizes 1280x720,390x844]   does the page scroll? (exit 1 if it does)
    python tools/measure_graph.py shot   <folder>/index.html --out map.png [--hash node=r-001] [--size 1440,900] [--scheme light]

The page writes, on its <html> element, `data-first-draw-ms` (performance.now()
when the first complete drawing is on the canvas, counted from the start of the
navigation, so it includes reading the data files), `data-draw-ms` (that one
drawing) and `data-js-heap-mb`. `time` reads them with --dump-dom. `memory`
keeps the page open, then reads the private bytes and working set of the
renderer processes from Windows (Win32_Process). Every Chrome started here has
its own temporary profile and is closed by this script, alone.

Chrome is found in LASTRO_CHROME, then in the usual install folders.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

FLAGS = ["--headless=new", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
         "--disable-background-networking", "--enable-precise-memory-info", "--hide-scrollbars"]


def find_chrome() -> str:
    candidates = [os.environ.get("LASTRO_CHROME", "")]
    for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if os.environ.get(base):
            candidates.append(str(Path(os.environ[base]) / "Google" / "Chrome" / "Application" / "chrome.exe"))
    candidates += [shutil.which(name) or "" for name in ("chrome", "google-chrome", "chromium", "chromium-browser")]
    for path in candidates:
        if path and Path(path).is_file():
            return path
    sys.exit("measure_graph: Chrome not found (set LASTRO_CHROME)")


def first_load_bytes(index: Path) -> dict[str, int]:
    folder = index.parent
    files = [index, folder / "assets" / "graph.js", folder / "assets" / "graph.css", folder / "data" / "skeleton.js"]
    return {f.relative_to(folder).as_posix(): f.stat().st_size for f in files}


def measure_time(chrome: str, index: Path, runs: int, size: str) -> dict:
    results = []
    for _ in range(runs):
        with tempfile.TemporaryDirectory(prefix="lastro-chrome-") as profile:
            done = subprocess.run([chrome, *FLAGS, f"--user-data-dir={profile}", f"--window-size={size}", "--dump-dom", index.as_uri()],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        tag = re.search(r"<html[^>]*>", done.stdout)
        attrs = dict(re.findall(r'data-([a-z-]+)="([^"]*)"', tag.group(0))) if tag else {}
        if "first-draw-ms" not in attrs:
            sys.exit(f"measure_graph: the page did not report a drawing\n{done.stderr[-2000:]}")
        results.append({k: float(v) for k, v in attrs.items() if k in ("first-draw-ms", "draw-ms", "js-heap-mb", "nodes", "edges")})
    firsts = [r["first-draw-ms"] for r in results]
    return {"runs": results, "first_draw_ms_median": statistics.median(firsts), "first_draw_ms_max": max(firsts),
            "first_load_bytes": first_load_bytes(index), "first_load_mb": round(sum(first_load_bytes(index).values()) / 1e6, 3)}


def _processes_with(marker: str) -> list[dict]:
    script = ("Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
              "Select-Object ProcessId,ParentProcessId,CommandLine,WorkingSetSize,PrivatePageCount | ConvertTo-Json -Compress")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, timeout=60).stdout.strip()
    rows = json.loads(out) if out else []
    rows = rows if isinstance(rows, list) else [rows]
    return [r for r in rows if marker in (r.get("CommandLine") or "")]


def measure_memory(chrome: str, index: Path, wait: float, size: str) -> dict:
    profile = tempfile.mkdtemp(prefix="lastro-chrome-")
    browser = subprocess.Popen([chrome, *FLAGS, f"--user-data-dir={profile}", f"--window-size={size}", index.as_uri()],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(wait)
        rows = _processes_with(profile)
        renderers = [r for r in rows if "--type=renderer" in (r.get("CommandLine") or "")]
        tab = max(renderers, key=lambda r: int(r["PrivatePageCount"] or 0)) if renderers else None
        return {
            "renderer_private_mb": round(int(tab["PrivatePageCount"]) / 1048576, 1) if tab else None,
            "renderer_working_set_mb": round(int(tab["WorkingSetSize"]) / 1048576, 1) if tab else None,
            "all_chrome_private_mb": round(sum(int(r["PrivatePageCount"] or 0) for r in rows) / 1048576, 1),
            "processes": len(rows),
        }
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(browser.pid)], capture_output=True)
        browser.wait(timeout=30)
        for row in _processes_with(profile):  # anything that outlived its parent
            subprocess.run(["taskkill", "/F", "/PID", str(row["ProcessId"])], capture_output=True)
        shutil.rmtree(profile, ignore_errors=True)


def _ws_call(url: str, message: dict) -> dict:
    """One DevTools call over a bare WebSocket (stdlib only, 127.0.0.1)."""
    import base64
    import socket
    import struct
    from urllib.parse import urlparse

    parts = urlparse(url)
    sock = socket.create_connection((parts.hostname, parts.port), timeout=30)
    key = base64.b64encode(os.urandom(16)).decode()
    sock.sendall((f"GET {parts.path} HTTP/1.1\r\nHost: {parts.hostname}:{parts.port}\r\nUpgrade: websocket\r\n"
                  f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
    head = b""
    while b"\r\n\r\n" not in head:
        head += sock.recv(1)
    payload = json.dumps(message).encode()
    mask = os.urandom(4)
    size = len(payload)
    frame = bytes([0x81]) + (bytes([0x80 | size]) if size < 126 else bytes([0x80 | 126]) + struct.pack(">H", size))
    sock.sendall(frame + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def read(n: int) -> bytes:
        data = b""
        while len(data) < n:
            data += sock.recv(n - len(data))
        return data

    while True:
        first, second = read(2)
        length = second & 0x7F
        if length == 126:
            length = struct.unpack(">H", read(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", read(8))[0]
        body = read(length)
        if first & 0x0F == 1:
            reply = json.loads(body)
            if reply.get("id") == message["id"]:
                sock.close()
                return reply


def measure_live(chrome: str, index: Path, wait: float, size: str) -> dict:
    """Open the page for real (no virtual time), wait, then read what it reported and what the tab weighs."""
    from urllib.request import urlopen

    profile = tempfile.mkdtemp(prefix="lastro-chrome-")
    browser = subprocess.Popen([chrome, *FLAGS, f"--user-data-dir={profile}", f"--window-size={size}", "--remote-debugging-port=0",
                                "--remote-allow-origins=http://127.0.0.1", index.as_uri()],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        port_file = Path(profile) / "DevToolsActivePort"
        for _ in range(100):
            if port_file.is_file() and port_file.read_text().strip():
                break
            time.sleep(0.1)
        port = port_file.read_text().split()[0]
        time.sleep(wait)
        pages = json.loads(urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10).read())
        page = next(p for p in pages if p.get("type") == "page")
        expression = ("JSON.stringify(Object.fromEntries([...document.documentElement.attributes]"
                      ".filter(a => a.name.startsWith('data-')).map(a => [a.name.slice(5), a.value])))")
        reply = _ws_call(page["webSocketDebuggerUrl"], {"id": 1, "method": "Runtime.evaluate", "params": {"expression": expression, "returnByValue": True}})
        attrs = json.loads(reply["result"]["result"]["value"])
        rows = _processes_with(profile)
        renderers = [r for r in rows if "--type=renderer" in (r.get("CommandLine") or "")]
        tab = max(renderers, key=lambda r: int(r["PrivatePageCount"] or 0)) if renderers else None
        attrs["renderer_private_mb"] = round(int(tab["PrivatePageCount"]) / 1048576, 1) if tab else None
        attrs["renderer_working_set_mb"] = round(int(tab["WorkingSetSize"]) / 1048576, 1) if tab else None
        return attrs
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(browser.pid)], capture_output=True)
        browser.wait(timeout=30)
        for row in _processes_with(profile):
            subprocess.run(["taskkill", "/F", "/PID", str(row["ProcessId"])], capture_output=True)
        shutil.rmtree(profile, ignore_errors=True)


class _Session:
    """A DevTools session kept open (emulation lasts only as long as its session)."""

    def __init__(self, ws_url: str):
        import base64
        import socket
        from urllib.parse import urlparse

        parts = urlparse(ws_url)
        self.sock = socket.create_connection((parts.hostname, parts.port), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {parts.path} HTTP/1.1\r\nHost: {parts.hostname}:{parts.port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += self.sock.recv(1)
        self.counter = 0

    def _read(self, n: int) -> bytes:
        data = b""
        while len(data) < n:
            data += self.sock.recv(n - len(data))
        return data

    def call(self, method: str, params: dict | None = None) -> dict:
        import struct

        self.counter += 1
        payload = json.dumps({"id": self.counter, "method": method, "params": params or {}}).encode()
        mask, size = os.urandom(4), len(payload)
        head = bytes([0x81, 0x80 | size]) if size < 126 else bytes([0x81, 0x80 | 126]) + struct.pack(">H", size)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))
        while True:
            first, second = self._read(2)
            length = second & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._read(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._read(8))[0]
            body = self._read(length)
            if first & 0x0F == 1:
                reply = json.loads(body)
                if reply.get("id") == self.counter:
                    return reply


def measure_overflow(chrome: str, index: Path, sizes: list[str], wait: float) -> list[dict]:
    """Does the page scroll? For each screen size (emulated, phones included), both themes."""
    from urllib.request import urlopen

    profile = tempfile.mkdtemp(prefix="lastro-chrome-")
    browser = subprocess.Popen([chrome, *FLAGS, f"--user-data-dir={profile}", "--remote-debugging-port=0",
                                "--remote-allow-origins=http://127.0.0.1", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    results = []
    try:
        port_file = Path(profile) / "DevToolsActivePort"
        for _ in range(100):
            if port_file.is_file() and port_file.read_text().strip():
                break
            time.sleep(0.1)
        port = port_file.read_text().split()[0]
        page = next(p for p in json.loads(urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10).read()) if p.get("type") == "page")
        session = _Session(page["webSocketDebuggerUrl"])
        expression = ("JSON.stringify([document.documentElement.scrollWidth, document.documentElement.clientWidth,"
                      " document.documentElement.scrollHeight, document.documentElement.clientHeight])")
        for size in sizes:
            width, height = (int(v) for v in size.lower().split("x"))
            for scheme in ("dark", "light"):
                session.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": height,
                                                                     "deviceScaleFactor": 2 if width < 760 else 1, "mobile": width < 760})
                session.call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
                session.call("Page.navigate", {"url": index.as_uri()})
                time.sleep(wait)
                reply = session.call("Runtime.evaluate", {"expression": expression, "returnByValue": True})
                sw, cw, sh, ch = json.loads(reply["result"]["result"]["value"])
                results.append({"size": size, "scheme": scheme, "scroll_width": sw, "client_width": cw,
                                "scroll_height": sh, "client_height": ch, "scrolls": sw > cw or sh > ch})
        return results
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(browser.pid)], capture_output=True)
        browser.wait(timeout=30)
        shutil.rmtree(profile, ignore_errors=True)


def screenshot(chrome: str, index: Path, out: Path, hash_part: str, size: str, budget: int, scheme: str) -> None:
    url = index.as_uri() + (f"#{hash_part}" if hash_part else "")
    out.parent.mkdir(parents=True, exist_ok=True)
    colours = [f"--blink-settings=preferredColorScheme={0 if scheme == 'dark' else 1}"] if scheme else []
    with tempfile.TemporaryDirectory(prefix="lastro-chrome-") as profile:
        subprocess.run([chrome, *FLAGS, *colours, f"--user-data-dir={profile}", f"--window-size={size}", f"--virtual-time-budget={budget}",
                        f"--screenshot={out}", url], capture_output=True, timeout=120)
    if not out.is_file():
        sys.exit("measure_graph: no screenshot was written")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("what", choices=("time", "memory", "live", "shot", "overflow"))
    parser.add_argument("--sizes", default="1280x720,1920x1080,2560x1440,390x844", help="overflow: screen sizes to check")
    parser.add_argument("index", type=Path)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--wait", type=float, default=6.0)
    parser.add_argument("--size", default="1440,900")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--hash", default="")
    parser.add_argument("--budget", type=int, default=3000, help="virtual milliseconds before a screenshot")
    parser.add_argument("--scheme", choices=("light", "dark"), help="colour scheme the page sees (default: the system's)")
    args = parser.parse_args()
    index = args.index.resolve()
    chrome = find_chrome()
    if args.what == "time":
        print(json.dumps(measure_time(chrome, index, args.runs, args.size), indent=2))
    elif args.what == "memory":
        print(json.dumps(measure_memory(chrome, index, args.wait, args.size), indent=2))
    elif args.what == "overflow":
        rows = measure_overflow(chrome, index, args.sizes.split(","), min(args.wait, 3.0))
        for row in rows:
            print(f"{row['size']:>10} {row['scheme']:5}  width {row['scroll_width']}/{row['client_width']}  height {row['scroll_height']}/{row['client_height']}  {'SCROLLS' if row['scrolls'] else 'no scroll'}")
        return 1 if any(r["scrolls"] for r in rows) else 0
    elif args.what == "live":
        print(json.dumps(measure_live(chrome, index, args.wait, args.size), indent=2))
    else:
        if not args.out:
            parser.error("shot needs --out")
        screenshot(chrome, index, args.out.resolve(), args.hash, args.size, args.budget, args.scheme)
        print(f"screenshot: {args.out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
