"""The frame of the app, the Reader and the note drawer in a real headless Chrome (tools/app_frame_check.mjs),
and the drawer's and the Reader's small rules in Node (tests/app_js/frame.test.mjs).

Opening a note never moves what is on the screen: the drawer comes over the free side, the trail lives
in the top bar. The drawer leaves with a played exit, closes on Escape from anywhere and gives the focus
back; it has one "Decide · N" counting only the open items. The Reader's panel does not repeat the note,
its search says when it finds nothing, "/" reaches it, and the editor marks the line being read.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from lastro.app import start
from lastro.app.api import Api
from lastro.app.server import AppServer
from test_app_browser import TOOLS, chrome

SUITE = Path(__file__).resolve().parent / "app_js" / "frame.test.mjs"


def run_check(size: str, lang: str, mode: str = "") -> dict:
    node, browser = shutil.which("node"), chrome()
    if not node or not browser:
        pytest.skip("needs Node and Chrome")
    ctx = start.demo_context(lang)
    server = AppServer(Api(ctx))
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    width, height = size.split("x")
    try:
        done = subprocess.run([node, str(TOOLS / "app_frame_check.mjs"), browser, server.url(""), width, height, mode],
                              capture_output=True, text=True, encoding="utf-8", timeout=300)
        r = json.loads(done.stdout.strip().splitlines()[-1])
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(ctx.workdir, ignore_errors=True)
    assert "error" not in r, r
    assert not r["errors"], r["errors"]
    return r


def still(before: dict, after: dict, top: float = 2.0) -> bool:
    return abs(before["top"] - after["top"]) <= top and abs(before["left"] - after["left"]) <= 0.5


@pytest.mark.slow
@pytest.mark.parametrize("size", ["1440x900", "1100x700", "390x844"])
def test_opening_a_note_moves_nothing_on_the_screen(size):
    r = run_check(size, "en")
    c = r["decisionsCard"]
    assert r["trailShown"], "the trail shows the depth while the drawer is open"
    # QA-2026-12-09-005: the drawer's coming moves the card neither down nor sideways
    assert still(c["before"], c["sync"]), c
    # settled: still there, at every size (the retest saw 1100x700 scroll it up 99 px), and closing moves
    # it by nothing either
    assert still(c["before"], c["open"]), c
    assert still(c["open"], c["closed"]), c
    # the retest's case: a card further down the list, opened from its last side, closed with the button
    # (it fell 76 px when the shorter list clamped the scroll)
    m = r["middleCard"]
    assert still(m["before"], m["sync"]) and still(m["before"], m["open"]) and still(m["before"], m["closed"]), m
    assert still(r["readerTop"]["before"], r["readerTop"]["after"], 0.5), r["readerTop"]
    assert still(r["mapBar"]["before"], r["mapBar"]["after"], 0.5), r["mapBar"]
    # QA-2026-12-09-012: still on screen and moving in the first 150 ms after "Close"
    frames = [f for f in r["exit"][0::2]]
    times = r["exit"][1::2]
    early = [f for f, t in zip(frames, times) if t <= 150]
    assert early and all(f is not None and f["o"] > 0.3 for f in early), r["exit"]
    assert len({(f["tf"], f["o"], f["x"], f["y"]) for f in early}) > 1, r["exit"]
    assert r["focusBack"], "the focus goes back to the link that opened the note"
    # QA-2026-12-09-107: with a note open, its file is named once on the screen (the trail ends where it lives)
    assert r["drawerNames"]["count"] == 1, r["drawerNames"]
    assert r["readerNames"]["count"] == 1 and r["readerLine"] == "7", (r["readerNames"], r["readerLine"])
    assert r["readerNames"]["trail"][-1:] == ["guide"], r["readerNames"]


@pytest.mark.slow
def test_drawer_reader_and_frame_details():
    r = run_check("1440x900", "pt", "all")
    # QA-2026-12-09-010: one control, counting only what is still open, leading to one of those
    for step in ("decide1", "decide2"):
        d = r[step]
        if not d["open"]:  # the last case about the note was decided: no way to Decisions is left
            assert d["n"] == 0, (step, d)
            continue
        assert d["n"] == 1 and not d["dupNames"], (step, d["open"], r.get("mapBar"), d)
        n = len(d["open"])
        assert d["text"][0] == ("Decidir" if n == 1 else f"Decidir · {n}"), d
        assert d["href"][0].startswith("#/decisoes?nota=") and "&no=" in d["href"][0], d
    assert len(r["decide2"]["open"]) == len(r["decide1"]["open"]) - 1
    # QA-2026-12-09-110: "Decidir · N" shows those N cards only, the first in focus, a pressed chip names the
    # note, and pressing it shows all again (address #/decisoes?nota=<path>&no=<node>)
    d3, f, off = r["decide3"], r["noteFilter"], r["noteFilterOff"]
    assert len(d3["open"]) > 1 and d3["text"] == [f"Decidir · {len(d3['open'])}"], d3
    assert sorted(f["ids"]) == sorted(d3["open"]) and f["focus"] == f["first"], (d3, f)
    assert f["seen"] and f["pressed"] == "true" and f["allPressed"] == "false" and f["hash"] == d3["href"][0], f
    assert str(len(f["ids"])) in f["chip"], f
    assert not off["chip"] and off["cards"] > len(f["ids"]) and off["hash"] == "#/decisoes" and off["allPressed"] == "true", off
    # QA-2026-12-09-014
    assert r["escFrom"] == "BODY" and r["escClosed"] and r["escFocus"], r
    # QA-2026-12-09-011b
    assert r["facts"]["cards"] > 0 and r["facts"]["repeated"] == 0 and r["facts"]["identical"] == 0, r["facts"]
    # QA-2026-12-09-031
    assert r["bars"]["n"] > 0 and r["bars"]["tips"] == r["bars"]["n"], r["bars"]
    assert any("em vigor" in (s or "") for s in r["bars"]["sample"]), r["bars"]
    # retest: a real pointer over a bar, in the Reader and in the drawer, shows its words; a screen reader
    # gets the same words (the bar is no longer hidden from it)
    for bar in (r["readerBar"], r["drawerBar"]):
        assert bar["tip"] and bar["shown"] == bar["tip"] and bar["label"] == bar["tip"] and bar["hidden"] is None, bar
    # QA-2026-12-09-021 and 016
    assert r["slash"]
    assert r["searchNone"] and r["searchNone"]["clear"] and "nome" in r["searchNone"]["text"], r["searchNone"]
    assert r["searchCleared"]
    # QA-2026-12-09-043
    assert r["treeNames"] == [], r["treeNames"]
    # QA-2026-12-09-022: a background on the line being read, inside the editor, following its scroll
    m = r["editMark"]
    assert m and m["opacity"] > 0.5 and m["h"] >= m["lh"] - 1 and m["inside"], m
    assert abs(r["editMarkScroll"]["moved"] - 40) <= 1, r["editMarkScroll"]
    assert r["editMarkLater"] < 0.05, "the mark goes after a few seconds"
    # QA-2026-12-09-040 and 041
    assert r["unnamed"] == [], r["unnamed"]
    (one, two) = r["theme"]
    assert one[1] == ("true" if one[0] == "dark" else "false") and two[1] == ("true" if two[0] == "dark" else "false") and one != two
    # QA-2026-12-09-015
    assert r["lang"] == "pt-BR" and r["trailLabel"] == "Trilha"
    assert r["missing"] == "Este arquivo não existe mais."


def test_drawer_and_reader_rules_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is not installed")
    done = subprocess.run([node, str(SUITE)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
