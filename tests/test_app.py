"""`lastro app`: the API over HTTP on the invented notebook, its guard, the file boundary and the round trip to apply."""

from __future__ import annotations

import http.client
import json
import os
import shutil
import threading
from pathlib import Path

import pytest

from lastro.app import cards, start
from lastro.app.api import Api
from lastro.app.server import AppServer
from lastro.decide import read_log
from lastro.schema.contracts import validate

DEPLOY_FILE, DEPLOY_LINE = "studio/guide/working-with-agents.md", 10


class Running:
    """One app server on a free port, in this process."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.server = AppServer(Api(ctx))
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.server.port}"

    def call(self, method, path, body=None, token=True, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=60)
        sent = {"Host": f"127.0.0.1:{self.server.port}"}
        if token:
            sent["X-Lastro-Token"] = self.server.token if token is True else token
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            sent.update({"Content-Type": "application/json", "Origin": self.origin})
        sent.update(headers or {})
        sent = {k: v for k, v in sent.items() if v is not None}
        conn.request(method, path, body=data, headers=sent)
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        kind = res.getheader("Content-Type") or ""
        return res.status, (json.loads(raw) if "json" in kind and raw else raw), res

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.ctx.workdir, ignore_errors=True)


@pytest.fixture(scope="module")
def app():
    running = Running(start.demo_context("en"))
    yield running
    running.stop()


def notebook_root(app) -> Path:
    return app.ctx.where.profiles["studio"].root


# --- queue ----------------------------------------------------------------------------------


def test_state_and_queue_cards(app):
    status, state, _ = app.call("GET", "/api/state")
    assert status == 200 and state["demo"] is True and state["lang"] == "en"
    assert state["counts"]["blocking"] == 2 and state["counts"]["waiting"] >= 12  # cards, twins counted once
    status, queue, _ = app.call("GET", "/api/queue")
    assert status == 200
    items = queue["items"]
    assert [c["priority"] for c in items[:2]] == ["blocking"] * 2
    deploy = next(c for c in items if any(s["path"] == DEPLOY_FILE and s["line"] == DEPLOY_LINE for s in c["sides"])
                  and c["priority"] == "blocking")
    assert deploy["title"] == "A replaced rule is still written" and deploy["why"] == "Your words of 2026-11-20 replace note B."
    assert len(deploy["title"].split()) <= 8 and len(deploy["why"].split()) <= 12
    assert [s["role"] for s in deploy["sides"]] == ["kept", "changed"]
    assert deploy["sides"][0]["path"] == "studio/constitution.md" and deploy["sides"][0]["line"] == 17
    assert [o["effect"] for o in deploy["options"]][:2] == ["approve", "invert"]
    for card in items:
        assert card["summary"] and card["options"] and card["sides"]
        if card["kind"] == "duplicate":
            assert {o["effect"] for o in card["options"]} <= {"approve", "keep_both", "refuse"}
    assert "lastro decide" not in json.dumps(queue), "the commands to copy are gone from the screens"


def test_options_contract_and_agent_options():
    base = {"kind": "resolution", "id": "r-abc", "pair": "p-abc", "a": "x", "b": "y", "notebook": "studio",
            "resolution_kind": "conflict", "priority": "important", "proposal": "p", "winner": "a",
            "rule_applied": "owner_over_agent", "status": "open"}
    assert validate(base, "resolution") == []
    given = [{"id": "scope", "label": "Different projects", "effect": "keep_both"},
             {"id": "new", "label": "The new one wins", "effect": "approve"},
             {"id": "flip", "label": "Swap", "effect": "invert"}]
    assert validate({**base, "options": given}, "resolution") == []
    assert validate({**base, "options": [{"id": "x", "label": "y", "effect": "explode"}]}, "resolution")
    assert validate({**base, "options": [{"id": "x", "label": "y"}]}, "resolution")
    item = {"name": "r-abc", "kind": "conflict", "title": "a or b", "status": "open"}  # no winner: the person picks a side
    chosen = cards.options(item, {**base, "options": given}, "en")
    assert chosen == given and not any(o.get("suggested") for o in chosen)
    assert not cards.allowed(item, "edit") and cards.allowed(item, "approve") and cards.allowed(item, "invert")
    assert [o["effect"] for o in cards.options({**item, "title": "a over b"}, None, "pt")][:2] == ["approve", "invert"]


# --- the guard ------------------------------------------------------------------------------


def test_token_is_required(app):
    assert app.call("GET", "/api/state", token=False)[0] == 403
    assert app.call("GET", "/api/state", token="not-the-token")[0] == 403
    assert app.call("GET", "/api/state")[0] == 200


def test_foreign_origin_and_cross_site_are_refused(app):
    assert app.call("GET", "/api/queue", headers={"Origin": "http://evil.example"})[0] == 403
    assert app.call("GET", "/api/queue", headers={"Sec-Fetch-Site": "cross-site"})[0] == 403
    status, problem, _ = app.call("POST", "/api/decide", {"item": "r-x", "effect": "defer"}, headers={"Origin": "http://evil.example"})
    assert status == 403 and problem["title"] == "refused"
    assert app.call("POST", "/api/decide", {"item": "r-x", "effect": "defer"}, headers={"Origin": None})[0] == 403


def test_wrong_host_is_refused(app):
    status, _, _ = app.call("GET", "/api/state", headers={"Host": f"evil.example:{app.server.port}"})
    assert status == 421
    assert app.call("GET", "/", headers={"Host": "attacker.test"})[0] == 421


def test_static_files_and_headers(app):
    status, body, res = app.call("GET", "/", token=False)
    assert status == 200 and b"/assets/main.js" in body
    assert "frame-ancestors 'none'" in res.getheader("Content-Security-Policy")
    assert res.getheader("Referrer-Policy") == "no-referrer"
    assert app.call("GET", "/assets/screens/decisoes.js", token=False)[0] == 200
    assert b"/brand/tokens.css" in body and b"/brand/fonts/fonts.css" in body
    status, tokens, res = app.call("GET", "/brand/tokens.css", token=False)
    assert status == 200 and b"--lt-accent" in tokens and res.getheader("Content-Type").startswith("text/css")
    assert app.call("GET", "/brand/fonts/literata.woff2", token=False)[0] == 200
    assert app.call("GET", "/brand/icons.svg", token=False)[0] == 200
    assert app.call("GET", "/brand/../app/server.py", token=False)[0] == 404
    assert app.call("GET", "/assets/../server.py", token=False)[0] == 404
    assert app.call("GET", "/assets/%2e%2e/server.py", token=False)[0] == 404


# --- files ----------------------------------------------------------------------------------


def test_read_a_note_with_what_lastro_knows(app):
    status, note, _ = app.call("GET", f"/api/file?path={DEPLOY_FILE}")
    assert status == 200 and note["writable"] is True and len(note["sha256"]) == 64
    assert "./deploy.sh" in note["text"].splitlines()[DEPLOY_LINE - 1]
    line = next(f for f in note["facts"]["lines"] if f["line"] == DEPLOY_LINE)
    assert line["status"] == "superseded" and any(i["priority"] == "blocking" for i in line["items"])
    assert {r["agent"] for r in note["facts"]["readers"]} == {"claude-code", "codex", "antigravity"}
    status, tree, _ = app.call("GET", "/api/tree")
    roots = {r["root"]: r for r in tree["roots"]}
    assert "guide/working-with-agents.md" in roots["studio"]["files"]
    assert roots["claude-memory"]["kind"] == "memory"
    assert not any("secrets" in f for f in roots["studio"]["files"])


@pytest.mark.parametrize("path, expected", [
    ("studio/../workspace.yaml", 400),
    ("../workspace.yaml", 400),
    ("studio/./constitution.md", 400),
    ("studio//constitution.md", 400),
    ("/etc/passwd", 400),
    ("C:/Windows/win.ini", 400),
    ("studio\\..\\..\\workspace.yaml", 400),
    ("studio/secrets/hosting-keys.md", 403),
    ("nowhere/file.md", 404),
    ("studio", 400),
])
def test_paths_outside_a_notebook_are_refused(app, path, expected):
    from urllib.parse import quote

    status, problem, _ = app.call("GET", "/api/file?path=" + quote(path, safe=""))
    assert status == expected, problem
    status, _, _ = app.call("POST", "/api/file", {"path": path, "text": "x", "sha256": "0" * 64})
    assert status == expected


def test_a_link_out_of_the_notebook_is_refused(app, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text("secret", encoding="utf-8")
    link = notebook_root(app) / "ideas" / "leak.md"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("this system does not let the test make a symbolic link")
    try:
        status, problem, _ = app.call("GET", "/api/file?path=studio/ideas/leak.md")
        assert status == 403 and "outside" in problem["title"]
    finally:
        link.unlink()


def test_save_only_from_the_hash_it_was_read_at(app):
    path = "studio/focus-and-pending.md"
    real = notebook_root(app) / "focus-and-pending.md"
    _, note, _ = app.call("GET", f"/api/file?path={path}")
    text = note["text"] + "\nOne more line from the reader.\n"
    status, saved, _ = app.call("POST", "/api/file", {"path": path, "text": text, "sha256": note["sha256"]})
    assert status == 200 and saved["changed"] is True
    assert real.read_text(encoding="utf-8").replace("\r\n", "\n") == text
    backup = Path(saved["backup"])
    assert backup.is_file() and backup.read_text(encoding="utf-8").replace("\r\n", "\n") == note["text"]
    assert not str(backup.resolve()).startswith(str(notebook_root(app).resolve()))
    status, problem, _ = app.call("POST", "/api/file", {"path": path, "text": "lost", "sha256": note["sha256"]})
    assert status == 409 and "changed" in problem["title"]
    assert "lost" not in real.read_text(encoding="utf-8")


def test_an_agent_memory_is_read_but_never_written(app):
    path = "claude-memory/feedback-commit-author.md"
    status, note, _ = app.call("GET", f"/api/file?path={path}")
    assert status == 200 and note["writable"] is False
    status, problem, _ = app.call("POST", "/api/file", {"path": path, "text": "x", "sha256": note["sha256"]})
    assert status == 403 and problem["title"] == "not a notebook file"


# --- the map --------------------------------------------------------------------------------


def test_the_map_is_the_graph_module_fed_by_the_api(app):
    status, body, res = app.call("GET", "/graph/main.js", token=False)
    assert status == 200 and b"export function mountGraph" in body
    assert res.getheader("Content-Type").startswith("text/javascript")
    assert app.call("GET", "/graph/render/nodes.js", token=False)[0] == 200
    assert app.call("GET", "/graph/graph.css", token=False)[0] == 200
    assert app.call("GET", "/graph/../export.py", token=False)[0] == 404
    assert app.call("GET", "/api/graph/data?nb=studio", token=False)[0] == 403, "the data needs the token"
    status, got, _ = app.call("GET", "/api/graph/data?nb=studio")
    assert status == 200 and got["notebook"] == "studio" and got["data"]["nodes"] and got["sectors"]
    groups = {n["group"] for n in got["data"]["nodes"]}
    assert "queue" in groups
    status, detail, _ = app.call("GET", "/api/graph/detail?nb=studio&group=queue")
    assert status == 200 and detail["group"] == "queue" and detail["queue"]
    assert app.call("GET", "/api/graph/detail?nb=studio&group=nope")[0] == 404
    assert app.call("GET", "/api/graph/data?nb=nobody")[0] == 404
    status, node, _ = app.call("GET", "/api/node?nb=studio&id=Decision/harvest-board-deploy-1a35bb")
    assert status == 200 and node["source"] == "studio/constitution.md" and node["line"] == 17
    assert any(i["priority"] == "blocking" for i in node["items"])


# --- deciding -------------------------------------------------------------------------------


def test_decide_goes_through_the_decisions_log(app):
    _, queue, _ = app.call("GET", "/api/queue")
    duplicate = next(c for c in queue["items"] if c["kind"] == "duplicate")
    status, problem, _ = app.call("POST", "/api/decide", {"item": duplicate["id"], "effect": "invert"})
    assert status == 400, "an identical copy cannot be inverted"
    assert app.call("POST", "/api/decide", {"item": duplicate["id"], "effect": "explode"})[0] == 400
    status, done, _ = app.call("POST", "/api/decide", {"item": duplicate["id"], "effect": "approve", "reason": "one is enough"})
    assert status == 200 and done["status"] == "approved"
    assert done["counts"]["waiting"] == queue["counts"]["waiting"] - 1
    vaults = app.ctx.where.vaults
    events = [e for v in vaults for e in read_log(v.log) if e.get("item") == duplicate["id"]]
    assert events and all(e["kind"] == "decision" and e["status"] == "approved" and e["reason"] == "one is enough" for e in events)
    _, after, _ = app.call("GET", "/api/queue")
    assert duplicate["id"] not in {c["id"] for c in after["items"]}


def test_read_only_writes_nothing(tmp_path):
    running = Running(start.demo_context("pt", read_only=True))
    try:
        _, state, _ = running.call("GET", "/api/state")
        assert state["read_only"] is True and state["lang"] == "pt"
        _, queue, _ = running.call("GET", "/api/queue")
        item = queue["items"][0]
        status, problem, _ = running.call("POST", "/api/decide", {"item": item["id"], "effect": "approve"})
        assert status == 403 and problem["title"] == "read only"
        _, note, _ = running.call("GET", f"/api/file?path={DEPLOY_FILE}")
        assert note["writable"] is False
        status, _, _ = running.call("POST", "/api/file", {"path": DEPLOY_FILE, "text": "x", "sha256": note["sha256"]})
        assert status == 403
        assert not any(v.log.exists() for v in running.ctx.where.vaults)
    finally:
        running.stop()


def test_end_to_end_a_decision_from_the_app_reaches_apply(capsys):
    """Open the invented notebook as `lastro app --demo` does, decide one item over HTTP, then ask `lastro apply`."""
    from lastro.cli import main

    running = Running(start.demo_context("en"))
    try:
        _, queue, _ = running.call("GET", "/api/queue")
        deploy = next(c for c in queue["items"] if c["priority"] == "blocking"
                      and any(s["path"] == DEPLOY_FILE and s["line"] == DEPLOY_LINE for s in c["sides"]))
        guide = running.ctx.where.profiles["studio"].root / "guide" / "working-with-agents.md"
        before = guide.read_bytes()
        status, done, _ = running.call("POST", "/api/decide", {"item": deploy["id"], "effect": "approve", "reason": "CI only"})
        assert status == 200 and done["status"] == "approved"
        run = running.ctx.workdir / "round" / "run"
        workspace = running.ctx.where.workspace.source
        code = main(["apply", "--workspace", str(workspace), "--resolutions", str(run / "queue" / "resolutions.jsonl"),
                     "--claims", str(run / "pairs" / "claims.jsonl"), "--inventory", str(run / "inventory" / "inventory.jsonl"),
                     "--item", deploy["id"], "--dry-run", "--json"])
        report = json.loads(capsys.readouterr().out)
        assert code == 0 and report["mode"] == "dry-run"
        [item] = report["items"]
        assert item["item"] == deploy["id"] and item["status"] == "approved" and item["reason"] == "CI only"
        assert "./deploy.sh" in item["diff"] and "#superseded" in item["diff"]
        assert guide.read_bytes() == before, "a dry run writes nothing"
    finally:
        running.stop()


def test_the_command_refuses_demo_with_a_workspace(capsys):
    from lastro.cli import build_parser

    args = build_parser().parse_args(["app", "--demo", "--workspace", "x.yaml", "--no-browser"])
    assert args.func(args) == 1
    assert "--demo opens the invented notebook" in capsys.readouterr().err


@pytest.mark.slow
def test_the_address_and_token_reach_a_file_at_once(tmp_path):
    """`lastro app --no-browser > file`: the URL with its token is in the file while the server runs."""
    import subprocess
    import sys
    import time

    out = tmp_path / "app.log"
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
    with out.open("w", encoding="utf-8") as sink:
        proc = subprocess.Popen([sys.executable, "-m", "lastro", "app", "--demo", "--no-browser"], stdout=sink,
                                stderr=subprocess.STDOUT, env=env)
        try:
            deadline = time.monotonic() + 60
            while "?t=" not in out.read_text(encoding="utf-8") and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(0.2)
            text = out.read_text(encoding="utf-8")
            assert proc.poll() is None, text  # still serving
            assert "http://127.0.0.1:" in text and "?t=" in text, text
        finally:
            proc.terminate()
            proc.wait(timeout=30)
