"""Tools for the coexistence tests: an MCP client, a file editor and three ways to break a vault.

Everything here works on a temporary copy of the starter vault. The faults are
provoked with `relate` used directly, which is the point: they stand for
another program touching the vault behind Lastro's back. Nothing in this folder
opens a vault of the repository.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

from lastro.demo import copy_vault
from lastro.store import RELATE_ENV

REPO = Path(__file__).resolve().parents[2]
STARTER = REPO / "examples" / "starter-vault"


def make_workspace(parent: Path | None = None) -> Path:
    """A folder with a copy of the starter vault and of the example project."""
    root = Path(tempfile.mkdtemp(prefix="lastro-coexistence-", dir=parent))
    copy_vault(STARTER, root / "vault")
    shutil.copytree(REPO / "sandbox", root / "sandbox")
    return root


# --- an agent's MCP client --------------------------------------------------


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class McpClient:
    """Just enough JSON-RPC over streamable HTTP to call tools, as an agent's client does."""

    def __init__(self, url: str, name: str = "client") -> None:
        self.url = url
        self.name = name
        self.next_id = 0

    def post(self, method: str, params: dict | None = None, notification: bool = False) -> Any:
        body: dict[str, Any] = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notification:
            self.next_id += 1
            body["id"] = self.next_id
        request = urllib.request.Request(
            self.url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read().decode("utf-8")
        return json.loads(raw) if raw.strip() else None

    def hello(self) -> None:
        self.post(
            "initialize",
            {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": self.name, "version": "0"}},
        )
        self.post("notifications/initialized", notification=True)

    def call(self, tool: str, /, **arguments: Any) -> dict[str, Any]:
        result = self.post("tools/call", {"name": tool, "arguments": arguments})["result"]
        if result.get("isError"):
            raise RuntimeError(f"{tool} failed: {result['content'][0]['text']}")
        if "structuredContent" in result:
            return result["structuredContent"]
        return json.loads(result["content"][0]["text"])


class Server:
    """`lastro serve` in a process of its own, the way a person runs it."""

    def __init__(self, vault: Path) -> None:
        self.vault = vault
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}/mcp"
        self.process: subprocess.Popen[str] | None = None
        descriptor, name = tempfile.mkstemp(prefix="lastro-serve-", suffix=".log")
        os.close(descriptor)
        self.log = Path(name)

    def __enter__(self) -> "Server":
        handle = self.log.open("w", encoding="utf-8")
        self.process = subprocess.Popen(
            [sys.executable, "-m", "lastro", "--vault", str(self.vault), "serve", "--port", str(self.port)],
            stdout=handle, stderr=subprocess.STDOUT, text=True,
        )
        handle.close()
        deadline = time.monotonic() + 60
        while True:
            if self.process.poll() is not None:
                raise RuntimeError("the server exited early: " + self.output()[-2000:])
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.5):
                    return self
            except OSError:
                if time.monotonic() > deadline:
                    raise RuntimeError("the server did not start listening") from None
                time.sleep(0.2)

    def client(self, name: str) -> McpClient:
        client = McpClient(self.url, name)
        client.hello()
        return client

    def output(self) -> str:
        try:
            return self.log.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def __exit__(self, *exc_info: object) -> None:
        if self.process is not None:
            self.process.terminate()
            try:
                self.process.wait(10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(10)
        # On Windows the interpreter of a virtual environment is a launcher: the real
        # process may hold the log for a moment after the launcher is gone.
        for _ in range(30):
            try:
                self.log.unlink(missing_ok=True)
                break
            except OSError:
                time.sleep(0.1)


# --- a person editing a note ------------------------------------------------


def edit_note(note: Path, change: Callable[[str], str], crlf: bool = False) -> None:
    """Rewrite a note in place, the way an editor saves a file.

    This imitates what is known about Obsidian (it writes the whole file back
    to the same path). It is not Obsidian: see docs/coexistence-test.md for
    what was done with the real application.
    """
    text = change(note.read_bytes().decode("utf-8").replace("\r\n", "\n"))
    if crlf:
        text = text.replace("\n", "\r\n")
    note.write_bytes(text.encode("utf-8"))


# --- three ways to break a vault --------------------------------------------

_UNSAVED_WRITE = """
import os, sys
os.environ.update({env!r})
import relate
connection = relate.connect(sys.argv[1])
connection.execute(sys.argv[2])
os._exit(0)  # stop without saving: the write stays in the log
"""

_WAITING_READER = """
import os, sys, time
os.environ.update({env!r})
import relate
journal = os.path.join(sys.argv[1], ".relate", "checkpoint-journal")
print("READY", flush=True)
deadline = time.time() + float(sys.argv[2])
while not os.path.isdir(journal) and time.time() < deadline:
    pass
if not os.path.isdir(journal):
    print("NO-CHECKPOINT-SEEN")
    sys.exit(0)
try:
    connection = relate.connect(sys.argv[1], read_only=True)
    connection.execute("RETURN 1").fetchall()
    connection.close()
    print("OPENED-DURING-CHECKPOINT")
except relate.Error as error:
    print("READER-FAILED", str(error)[:80])
"""


def leave_unsaved_write(vault: Path, statement: str) -> None:
    """Run one statement and stop the process before it saves, as a crash would."""
    done = subprocess.run(
        [sys.executable, "-c", _UNSAVED_WRITE.format(env=RELATE_ENV), str(vault), statement],
        capture_output=True, text=True,
    )
    if done.returncode != 0:
        raise RuntimeError("could not leave an unsaved write: " + done.stderr[-500:])


def start_waiting_reader(vault: Path, seconds: float = 60.0) -> "subprocess.Popen[str]":
    """Start a second opener that opens the vault the moment a checkpoint starts.

    It has `relate` loaded and is already watching when this returns. Read its
    verdict with `finish_reader`.
    """
    process = subprocess.Popen(
        [sys.executable, "-c", _WAITING_READER.format(env=RELATE_ENV), str(vault), str(seconds)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    assert process.stdout is not None
    if process.stdout.readline().strip() != "READY":
        process.kill()
        raise RuntimeError("the second opener did not start")
    return process


def finish_reader(process: "subprocess.Popen[str]") -> str:
    out, _ = process.communicate(timeout=120)
    return out.strip().splitlines()[-1] if out.strip() else "NO-OUTPUT"
