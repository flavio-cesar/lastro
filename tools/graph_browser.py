"""Drive the graph page in a headless Chrome over DevTools: open it (from file://,
as a person would), point, click, read what it reports, take screenshots.

Standard library only. Every Chrome started here has its own temporary profile
and is closed by `close()` (use it as a context manager).

    with Browser(size=(1440, 900)) as b:
        b.open(index.as_uri() + "#node=r-001")
        b.wait_for("document.documentElement.dataset.firstDrawMs")
        b.move(660, 478)
        b.shot(Path("map.png"))

Chrome is found like tools/measure_graph.py finds it (LASTRO_CHROME first).
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen

FLAGS = ["--headless=new", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
         "--disable-background-networking", "--hide-scrollbars", "--remote-allow-origins=http://127.0.0.1"]


def find_chrome() -> str | None:
    candidates = [os.environ.get("LASTRO_CHROME", "")]
    for base in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if os.environ.get(base):
            candidates.append(str(Path(os.environ[base]) / "Google" / "Chrome" / "Application" / "chrome.exe"))
    candidates += [shutil.which(name) or "" for name in ("chrome", "google-chrome", "chromium", "chromium-browser")]
    for path in candidates:
        if path and Path(path).is_file():
            return path
    return None


class Browser:
    def __init__(self, size: tuple[int, int] = (1440, 900), scheme: str | None = None, chrome: str | None = None):
        self.chrome = chrome or find_chrome()
        if not self.chrome:
            raise RuntimeError("Chrome not found (set LASTRO_CHROME)")
        self.size, self.scheme = size, scheme
        self.profile = tempfile.mkdtemp(prefix="lastro-chrome-")
        self.proc = subprocess.Popen([self.chrome, *FLAGS, f"--user-data-dir={self.profile}", f"--window-size={size[0]},{size[1]}",
                                      "--remote-debugging-port=0", "about:blank"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        port_file = Path(self.profile) / "DevToolsActivePort"
        port = ""
        # a slow runner may take more than 15 s to start Chrome, and on Windows the file can be
        # locked while Chrome is still writing it: wait up to 60 s and read again on a lock
        for _ in range(600):
            try:
                text = port_file.read_text() if port_file.is_file() else ""
            except PermissionError:
                text = ""
            if text.strip():
                port = text.split()[0]
                break
            time.sleep(0.1)
        if not port:
            raise RuntimeError("Chrome did not write its DevTools port in 60 s")
        page = next(p for p in json.loads(urlopen(f"http://127.0.0.1:{port}/json/list", timeout=10).read()) if p.get("type") == "page")
        self._connect(page["webSocketDebuggerUrl"])
        self.call("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 760})
        if scheme:
            self.call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})

    # --- the socket -------------------------------------------------------------
    def _connect(self, ws_url: str) -> None:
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
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                raise ConnectionError("DevTools closed the socket")
            data += chunk
        return data

    def call(self, method: str, params: dict | None = None) -> dict:
        self.counter += 1
        payload = json.dumps({"id": self.counter, "method": method, "params": params or {}}).encode()
        mask, size = os.urandom(4), len(payload)
        if size < 126:
            head = bytes([0x81, 0x80 | size])
        elif size < 65536:
            head = bytes([0x81, 0x80 | 126]) + struct.pack(">H", size)
        else:
            head = bytes([0x81, 0x80 | 127]) + struct.pack(">Q", size)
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
                    if "error" in reply:
                        raise RuntimeError(f"{method}: {reply['error']}")
                    return reply.get("result", {})

    # --- what a test needs ----------------------------------------------------------
    def open(self, url: str, wait: float = 0.3) -> None:
        self.call("Page.navigate", {"url": url})
        time.sleep(wait)

    def eval(self, expression: str):
        reply = self.call("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True})
        if reply.get("exceptionDetails"):
            raise RuntimeError(f"page error: {reply['exceptionDetails']}")
        return reply.get("result", {}).get("value")

    def wait_for(self, expression: str, timeout: float = 15.0):
        end = time.time() + timeout
        while time.time() < end:
            value = self.eval(expression)
            if value:
                return value
            time.sleep(0.1)
        raise TimeoutError(f"the page never made this true: {expression}")

    def move(self, x: float, y: float) -> None:
        self.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y, "pointerType": "mouse"})

    def click(self, x: float, y: float) -> None:
        self.move(x, y)
        for kind in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1, "pointerType": "mouse"})

    def shot(self, out: Path) -> Path:
        data = self.call("Page.captureScreenshot", {"format": "png"})["data"]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(base64.b64decode(data))
        return out

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)], capture_output=True) if os.name == "nt" else self.proc.kill()
        try:
            self.proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            pass
        shutil.rmtree(self.profile, ignore_errors=True)

    def __enter__(self) -> "Browser":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
