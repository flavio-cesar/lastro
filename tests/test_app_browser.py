"""The Map screen end to end in a real headless Chrome, on the invented notebook (`lastro app --demo`).

focus() on the mounted graph -> onSelect -> the app's drawer for that node -> "open in the reader"
-> the Reader at the node's line. Needs Node and Chrome; skipped when either is missing.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from lastro.app import start
from lastro.app.api import Api
from lastro.app.server import AppServer

TOOLS = Path(__file__).resolve().parents[1] / "tools"
NODE_ID = "Decision/harvest-board-deploy-1a35bb"  # constitution.md line 17 of the invented notebook


def chrome() -> str | None:
    sys.path.insert(0, str(TOOLS))
    try:
        from measure_graph import find_chrome
    finally:
        sys.path.pop(0)
    try:
        return find_chrome()
    except SystemExit:
        return None


@pytest.mark.slow
def test_map_focus_select_and_open_the_file():
    node, browser = shutil.which("node"), chrome()
    if not node or not browser:
        pytest.skip("needs Node and Chrome")
    ctx = start.demo_context("en")
    server = AppServer(Api(ctx))
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        done = subprocess.run([node, str(TOOLS / "app_map_check.mjs"), browser, server.url(""), "studio", NODE_ID],
                              capture_output=True, text=True, encoding="utf-8", timeout=180)
        report = json.loads(done.stdout.strip().splitlines()[-1])
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(ctx.workdir, ignore_errors=True)
    assert "error" not in report, report
    assert report["mounted"] and report["embedded"] and report["oneName"], report
    assert report["drawer"], "onSelect reached the app and opened its drawer"
    assert "CI pipeline" in report["title"]
    assert not report["graphPanelOpen"], "only one panel: the app's drawer, never the graph's own"
    assert report["reader"] and report["hash"].startswith("#/leitor?f=studio/constitution.md&l=17")
    assert report["targetLine"][0] <= 17 <= report["targetLine"][1] and "CI pipeline" in report["targetText"]
    assert report["graphCssGone"], "the graph's stylesheet leaves with the Map screen"
    assert not report["errors"], report["errors"]
