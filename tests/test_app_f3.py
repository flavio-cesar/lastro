"""QA of 10/12/2026, front F3: the side panels, the theme and a new rule (tools/app_f3_check.mjs).

F-14  the Reader's tree and facts and the note drawer (Decisions, Map) are resized by a grip (pointer and arrow
      keys, within limits) and folded by a button; the widths and the folds survive a reload; the Map hears a
      drawer resized by a drag.
F-15  the theme changes in one frame: no element shows the old theme after the first frame, no colour
      transition runs on any element, the Map's canvas follows in the same frame.
F-16  a new rule from the app is a draft written by the protocol's own `capture` (POST /api/capture), refused
      in read-only, checked at the edge (empty, too long, unknown notebook); the editor opens on the Map's screen.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
import urllib.error
import urllib.request

import pytest

from lastro.app import start
from lastro.app.api import Api, ApiError
from lastro.app.server import AppServer
from test_app_browser import TOOLS, chrome

NEAR = "Decision/harvest-board-deploy-1a35bb"  # constitution.md line 17 of the invented notebook


def run_check(mode: str, size: str = "1440x900") -> dict:
    node, browser = shutil.which("node"), chrome()
    if not node or not browser:
        pytest.skip("needs Node and Chrome")
    ctx = start.demo_context("en")
    server = AppServer(Api(ctx))
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    width, height = size.split("x")
    try:
        done = subprocess.run([node, str(TOOLS / "app_f3_check.mjs"), browser, server.url(""), mode, width, height],
                              capture_output=True, text=True, encoding="utf-8", timeout=300)
        r = json.loads(done.stdout.strip().splitlines()[-1])
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(ctx.workdir, ignore_errors=True)
    assert "error" not in r, r
    assert not r["errors"], r["errors"]
    return r


# --- F-15 -------------------------------------------------------------------------------------------------


@pytest.mark.slow
def test_f15_the_theme_changes_in_one_frame():
    r = run_check("theme")
    for screen in ("decisoes", "decisoesBack", "leitor", "mapa"):
        c = r[screen]
        assert c["changed"] > 20, (screen, c)
        # every element reaches the new theme in the same frame, the first one painted after the click (or the
        # next, when the browser takes the picture of the old screen for the one cross-fade first), and no
        # colour transition runs on any element
        assert len(c["settleFrames"]) == 1 and c["settleFrames"][0] <= 1, (screen, c)
        assert c["oldAfterFirst"] == 0 or c["views"], (screen, c)
        assert c["colourRuns"] == 0, (screen, c)
        assert c["last"] <= 120, (screen, c)
    canvas = r["mapa"]["canvas"]
    assert canvas and canvas["before"] != canvas["after"], canvas
    # the map's canvas, redrawn in the same frame as the rest of the screen; under the cross-fade the graph draws
    # on its next frame (graphview theme.js setTheme kicks a frame), still under the old screen's picture
    late = 1 if r["mapa"]["views"] else 0
    assert canvas["settleFrame"] <= r["mapa"]["settleFrames"][0] + late, (canvas, r["mapa"]["settleFrames"])


# --- F-16 -------------------------------------------------------------------------------------------------


@pytest.fixture()
def demo():
    ctx = start.demo_context("en")
    try:
        yield ctx
    finally:
        shutil.rmtree(ctx.workdir, ignore_errors=True)


def test_f16_capture_writes_a_draft_linked_by_the_note(demo):
    api = Api(demo)
    result = api.capture("studio", "Run the smoke tests before every deploy of the harvest board.", NEAR)
    assert result["created"] and result["status"] == "draft" and not result["in_force"], result
    assert result["notebook"] == "studio" and result["label"] == "Rule", result
    snap = api.knowledge.get()  # read again: the draft is in the vault now
    props = snap.claims["Rule/" + result["name"]]
    assert props["status"] == "draft" and props["authority"] == "agent_note", props
    assert props["extracted_by"].startswith("capture:"), props
    near = snap.claims[NEAR]
    if near.get("subject"):
        assert props.get("subject") == near["subject"], (props, near)


@pytest.mark.parametrize("notebook, text, near, status", [
    ("studio", "", None, 400),
    ("studio", "   ", None, 400),
    ("studio", "x" * 401, None, 400),
    ("nowhere", "A rule.", None, 404),
    (None, "A rule.", None, 404),
    ("studio", 42, None, 400),
    ("studio", "A rule.", 7, 400),
])
def test_f16_capture_is_checked_at_the_edge(demo, notebook, text, near, status):
    with pytest.raises(ApiError) as caught:
        Api(demo).capture(notebook, text, near)
    assert caught.value.status == status, caught.value.detail


def test_f16_capture_is_refused_in_read_only():
    ctx = start.demo_context("en", read_only=True)
    try:
        with pytest.raises(ApiError) as caught:
            Api(ctx).capture("studio", "A rule that is never written.", None)
        assert caught.value.status == 403
    finally:
        shutil.rmtree(ctx.workdir, ignore_errors=True)


def _post(server: AppServer, path: str, body: dict) -> tuple[int, dict]:
    origin = f"http://127.0.0.1:{server.port}"
    req = urllib.request.Request(origin + path, data=json.dumps(body).encode(), method="POST", headers={
        "X-Lastro-Token": server.token, "Content-Type": "application/json", "Origin": origin})
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


@pytest.mark.parametrize("read_only", [False, True])
def test_f16_post_capture(read_only):
    ctx = start.demo_context("en", read_only=read_only)
    server = AppServer(Api(ctx))
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        status, body = _post(server, "/api/capture", {"notebook": "studio", "text": "Tag every release in the changelog.", "near": NEAR})
        if read_only:
            assert status == 403, body
        else:
            assert status == 200 and body["status"] == "draft" and body["created"], body
        status, body = _post(server, "/api/capture", {"notebook": "studio", "text": ""})
        assert status == (403 if read_only else 400), body
        # no token: refused like every call
        req = urllib.request.Request(f"http://127.0.0.1:{server.port}/api/capture", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{server.port}"})
        with pytest.raises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(req, timeout=30)
        assert caught.value.code == 403
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(ctx.workdir, ignore_errors=True)


@pytest.mark.slow
def test_f16_the_editor_saves_a_draft_from_the_map():
    r = run_check("rule")
    e = r["editor"]
    assert e["nb"] == "studio" and e["save"], e  # the notebook filled in, nothing to save yet
    assert "CI pipeline" in e["near"] or e["near"].strip(), e  # the note it is tied to is shown
    assert r["long"]["save"] and r["long"]["over"], r["long"]
    assert r["result"] and r["result"]["status"] == "draft", r["result"]
    assert r["closed"] and r["toast"] and "studio" in r["toast"], r
    assert r["versionAfter"] > (r["versionBefore"] or 0), r  # the Map reads its vault again


# --- F-14 -------------------------------------------------------------------------------------------------


@pytest.mark.slow
def test_f14_sides_resize_fold_and_remember():
    r = run_check("sides")
    assert {g["side"] for g in r["grips"]} == {"tree", "facts"}, r["grips"]
    assert all(g["role"] == "separator" and g["label"] and g["now"] for g in r["grips"]), r["grips"]
    assert r["treeDragged"] >= r["treeBefore"] + 100, (r["treeBefore"], r["treeDragged"])
    assert r["treeMax"] <= 480 and r["treeMax"] > r["treeDragged"], r["treeMax"]
    assert r["factsKeys"] > r["factsBefore"], (r["factsBefore"], r["factsKeys"])
    f = r["factsFolded"]
    assert f["w"] <= 1 and f["inert"] and f["expanded"] == "false", f
    assert r["reloaded"]["tree"] == r["treeMax"] and r["reloaded"]["facts"] <= 1 and r["reloaded"]["inert"], r["reloaded"]
    assert r["factsOpenAgain"] == r["factsKeys"], (r["factsKeys"], r["factsOpenAgain"])
    # the drawer in Decisions: wider by the drag, the list gives up that room, folded to a strip, kept on reload
    d = r["drawerDragged"]
    assert d["w"] >= r["drawerBefore"] + 80, (r["drawerBefore"], d)
    assert d["listRight"] <= d["drawerLeft"] + 1, d
    assert r["drawerFolded"]["open"] and r["drawerFolded"]["w"] < 60, r["drawerFolded"]
    assert r["drawerUnfolded"] == d["w"], r["drawerUnfolded"]
    assert r["drawerReloaded"] == d["w"], r["drawerReloaded"]
    # the Map: the drag gave it a new cover to measure
    assert r["mapDrawerDragged"] >= r["mapDrawerBefore"] + 60, (r["mapDrawerBefore"], r["mapDrawerDragged"])
    assert r["mapCovers"] > 0, r


@pytest.mark.slow
def test_f14_phones_keep_what_they_had():
    r = run_check("phone", "390x844")
    assert r["grips"] == 0 and r["folds"] == 0, r
