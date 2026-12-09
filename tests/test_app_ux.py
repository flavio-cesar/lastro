"""The app's experience end to end in a real headless Chrome, on the invented notebook (tools/app_ux_check.mjs).

The note opens beside the decision and the screen stays on Decisions; going to the Reader and back keeps
the filter, the scroll, the drawer and the card; the trail follows the note focused on the Map; deciding
plays the exit and undo brings the card back as it was; "Other: write it" is recorded as `decide --edit`;
the card icons have the app's own tooltip; the console stays clean. Needs Node and Chrome.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import threading

import pytest

from lastro.app import cards, start
from lastro.app.api import Api
from lastro.app.server import AppServer
from lastro.decide import read_log
from test_app_browser import TOOLS, chrome


@pytest.mark.slow
@pytest.mark.parametrize("size", ["1440x900", "390x844"])
def test_the_note_beside_the_decision_and_the_way_back(size):
    node, browser = shutil.which("node"), chrome()
    if not node or not browser:
        pytest.skip("needs Node and Chrome")
    ctx = start.demo_context("en")
    server = AppServer(Api(ctx))
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    width, height = size.split("x")
    try:
        done = subprocess.run([node, str(TOOLS / "app_ux_check.mjs"), browser, server.url(""), width, height],
                              capture_output=True, text=True, encoding="utf-8", timeout=300)
        r = json.loads(done.stdout.strip().splitlines()[-1])
        events = [e for v in ctx.where.vaults for e in read_log(v.log)]
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(ctx.workdir, ignore_errors=True)
    assert "error" not in r, r
    assert not r["errors"], r["errors"]
    # 1. the note beside the decision, without leaving it
    assert r["drawerOpen"] and r["stayedInDecisions"] and r["cardVisible"], r
    assert "./deploy.sh" in r["drawerLine"]
    edit = r["drawerEdit"]  # the editor fills the drawer and opens at the line being read
    assert edit["areaH"] > 0.6 * edit["bodyH"] and edit["areaH"] > 150, edit
    assert "./deploy.sh" in edit["line"], edit
    # 3. the trail only when there is depth, and it follows the real context
    assert r["trailHiddenAtTop"]
    # the trail ends where the note lives; its file is named in the drawer (QA-2026-12-09-107)
    assert r["trailInDecisions"][1:] == ["Blocking", "studio/guide"]
    assert r["mapTrail"]["before"] == [] and r["mapTrail"]["after"][:2] == ["Map", "studio"] and len(r["mapTrail"]["after"]) == 4
    assert r["mapDrawerCanEdit"], "the Map uses the same note drawer, with editing"
    # 2. back to the same place
    assert r["backScroll"]["after"] == r["backScroll"]["before"] > 0
    assert "chip-replaced" in r["backFilter"] and r["backDrawer"]
    # 5. the brand's tooltip, described for screen readers, no native title
    assert r["tooltip"] and r["tooltip"]["described"] and not r["tooltip"]["native"]
    # 4. the exit is played (the choice confirmed, then the card fades), and undo brings it back
    assert any(f.endswith("chosen") for f in r["exit"]["frames"])
    assert any(f.split("|")[0] not in ("1", "gone") for f in r["exit"]["frames"]), r["exit"]["frames"]
    assert r["exit"]["frames"][-1] == "gone" or r["exit"]["countAfter"] != r["exit"]["countBefore"]
    assert int(r["exit"]["countAfter"]) == int(r["exit"]["countBefore"]) - 1 and r["exit"]["toast"]
    assert r["undoBack"] and r["undoCount"] == r["exit"]["countBefore"]
    assert r["undoSettled"]["opacity"] == "1" and r["undoSettled"]["height"] > 100
    # 8. "Other: write it" is the decision, with the text
    assert r["other"]["gone"] and r["other"]["sent"], r["other"]
    edited = [e for e in events if e.get("item") == r["other"]["item"] and e.get("status") == "edited"]
    assert edited and edited[0]["text"] == "Deploys go only through CI, from the main branch."
    assert r["pageScroll"] == 0


def test_answers_mark_the_suggestion_and_end_with_other():
    item = {"name": "r-x", "kind": "superseded_cited", "title": "a over b", "status": "open", "proposal": "p"}
    found = cards.options(item, None, "en")
    assert found[0]["effect"] == "approve" and found[0].get("suggested") is True
    assert found[-1]["effect"] == "edit" and found[-1]["label"] == "Other: write it"
    assert sum(1 for o in found if o.get("suggested")) == 1
    no_winner = cards.options({**item, "kind": "conflict", "title": "a or b"}, None, "pt")
    assert not any(o.get("suggested") for o in no_winner) and all(o["effect"] != "edit" for o in no_winner)
