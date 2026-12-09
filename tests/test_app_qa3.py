"""The third QA round of the app in a real headless Chrome, on the invented notebook (tools/app_qa3_check.mjs).

On a phone the Reader and the note drawer fit the screen whatever the file's name, every control of the
file's bar on screen and big enough to touch; the trail's steps can be read; the toast after "Other: write it"
shows its file and line whole; the Map's drawer counts "Decide · N" again after a decision; the note chip
names the note and the cards mark their side on it; opening the drawer narrows the list over several frames
with the card clicked kept in place; nothing of a card shows above the stuck group title; and with one
blocking card left, deciding by key leaves the title right. Needs Node and Chrome.

Also, with no browser: a note counts a card only when the card shows it (QA-2026-12-09-206).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading

import pytest

from lastro.app import cards, start
from lastro.app.api import Api
from lastro.app.server import AppServer
from test_app_browser import TOOLS, chrome

# an invented note with a long name, beside the guide of the invented notebook
LONG_NAME = "how-agents-should-work-with-the-studio-every-single-day.md"


def run_check(lang: str = "pt") -> dict:
    node, browser = shutil.which("node"), chrome()
    if not node or not browser:
        pytest.skip("needs Node and Chrome")
    ctx = start.demo_context(lang)
    guide = ctx.where.profiles["studio"].root / "guide"
    (guide / LONG_NAME).write_text((guide / "working-with-agents.md").read_text(encoding="utf-8"), encoding="utf-8")
    server = AppServer(Api(ctx))
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        shots = [os.environ["LASTRO_QA3_SHOTS"]] if os.environ.get("LASTRO_QA3_SHOTS") else []  # a folder for the screenshots
        done = subprocess.run([node, str(TOOLS / "app_qa3_check.mjs"), browser, server.url(""), f"studio/guide/{LONG_NAME}", *shots],
                              capture_output=True, text=True, encoding="utf-8", timeout=420)
        r = json.loads(done.stdout.strip().splitlines()[-1])
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(ctx.workdir, ignore_errors=True)
    assert "error" not in r, r
    assert not r["errors"], r["errors"]
    return r


AGENDA_NODE = "Rule/agenda-at-session-start-12bdcc"  # one rule written in four files of the invented notebook
AGENDA_NOTE = "claude-memory/feedback-read-whole-agenda.md"


def test_a_note_counts_only_the_cards_that_show_it(monkeypatch):
    ctx = start.demo_context("en")
    try:
        api = Api(ctx)
        line = next(f for f in api.facts(AGENDA_NOTE)["lines"] if f["claim"] == AGENDA_NODE)
        counted = {i["card"] for i in line["items"]}
        assert len(counted) == 3, line
        # every place the rule is written comes with it: the cards show it at global/AGENTS.md:8, not here
        assert {"global/AGENTS.md:8", f"{AGENDA_NOTE}:6", "studio/constitution.md:18"} <= set(line["places"]), line["places"]
        queue = {c["id"]: c for c in api.queue()["items"]}
        for path in ("studio/constitution.md", AGENDA_NOTE, "studio/guide/working-with-agents.md"):
            for f in api.facts(path)["lines"]:
                for i in f["items"]:
                    sides = queue[i["card"]]["sides"]
                    assert any(s["claim"] == f["claim"] or f"{s['path']}:{s['line']}" in f["places"] for s in sides), (path, f["claim"], i)
        # a card that no longer shows the rule (its side swapped for another claim) is not counted on it
        hidden = sorted(counted)[0]
        real = cards.sides

        def without_the_rule(snap, item):
            if item["name"] != hidden:
                return real(snap, item)
            return real(snap, {**item, "about": ["Decision/harvest-board-deploy-1a35bb"], "title": ""})

        monkeypatch.setattr(cards, "sides", without_the_rule)
        api.knowledge.drop()
        line = next(f for f in api.facts(AGENDA_NOTE)["lines"] if f["claim"] == AGENDA_NODE)
        assert hidden not in {i["card"] for i in line["items"]}, line["items"]
    finally:
        shutil.rmtree(ctx.workdir, ignore_errors=True)


def touchable(bar: dict) -> None:
    """Every control of a file's bar whole on the screen, at least 44 px each way."""
    assert bar["barSw"] <= bar["barCw"] + 1 and bar["barRight"] <= bar["vw"], bar
    for c in bar["controls"]:
        assert c["l"] >= 0 and c["r"] <= bar["vw"], (c, bar["vw"])
        assert c["w"] >= 44 and c["h"] >= 44, c
    name = bar["name"]
    assert name["sw"] <= name["cw"] + 1 or (name["ellipsis"] and name["cw"] >= 40), name


def readable(trail: dict) -> None:
    """Every step of the trail on screen whole, or cut with an ellipsis and still a few letters wide."""
    assert not trail.get("hidden") and trail["steps"], trail
    assert not trail["overflow"], trail
    for s in trail["steps"]:
        assert s["sw"] <= s["cw"] + 1 or (s["ellipsis"] and s["cw"] >= 36), s
    assert all(g <= 24 for g in trail["gaps"]), trail


@pytest.mark.slow
def test_third_round_in_the_browser():
    r = run_check("pt")

    # QA-2026-12-09-103: one blocking card left, then none; decided by key, the title follows
    steps = r["t103"]["steps"]
    assert len(steps) == 2, r["t103"]
    assert steps[0]["blk"] and steps[0]["blk"].endswith("1 bloqueante"), steps[0]
    assert steps[1]["blk"] is None and "bloqueante" not in steps[1]["text"], steps[1]

    # QA-2026-12-09-205: the card clicked keeps its top in every frame; the list narrows over several frames,
    # and the card below follows instead of jumping
    frames = r["t205"]
    tops = [f[1] for f in frames]
    widths = [f[2] for f in frames]
    below = [f[3] for f in frames]
    assert max(abs(t - tops[0]) for t in tops) <= 2, frames
    assert widths[-1] < widths[0] - 100, frames
    assert len({w for w in widths}) >= 5, frames  # the width moves through several frames
    total = abs(below[-1] - below[0])
    steps_below = [abs(b - a) for a, b in zip(below, below[1:]) if b != a]
    if total > 20:  # the retest saw 100 px in one frame
        assert max(steps_below) <= 0.2 * total and len(steps_below) >= 8, (total, steps_below)

    # QA-2026-12-09-208: nothing of a card above the stuck group title
    assert r["t208"]["probes"] >= 20 and not r["t208"]["leaks"], r["t208"]
    assert r["t208"]["cover"] >= 0.5, r["t208"]  # the stuck title reaches above the list's top edge

    # QA-2026-12-09-201: the toast whole, with its file and line, at 1440, 1100 and 390
    assert [t["label"] for t in r["t201"]] == ["1440", "1100", "390"]
    for t in r["t201"]:
        assert not t.get("none"), t
        assert t["place"] in t["text"], t
        assert t["sw"] <= t["cw"] + 1 and t["sh"] <= t["ch"] + 1 and t["inside"] and not t["clipped"], t

    # QA-2026-12-09-206: the chip names the note (since the fifth round, the file you opened: test_app_qa5.py), and
    # each card says how it is about it: its side in the note, or the same rule in another file
    f = r["t206"]
    assert f["claimText"], f
    assert f["cards"] and all(c["marked"] or c["rule"] for c in f["cards"]), f
    assert f["chip"] == f["file"], f
    assert all(p.split("/")[-1].split(":")[0] == f["file"] for c in f["cards"] for p in c["marked"]), f

    # QA-2026-12-09-202: after a decision about the note, the Map's drawer counts again, with no reload, and
    # the number is the number of cards the link opens
    d = r["t202"]
    n_before = int(d["before"].split("·")[-1]) if "·" in d["before"] else 1
    assert n_before == d["cardsBefore"] >= 2, d
    n_after = int(d["after"].split("·")[-1]) if d["after"] and "·" in d["after"] else (1 if d["after"] else 0)
    assert n_after == n_before - 1 == d["cardsAfter"], d

    # QA-2026-12-09-203: at 390, the Reader and the drawer fit the screen with a long file name
    for label in ("agents", "long"):
        rd = r["t203"][label]
        touchable(rd["bar"])
        assert len(rd["bar"]["controls"]) >= 3, rd["bar"]  # notes, read, edit, what Lastro knows
        assert not rd["read"]["past"] and rd["read"]["pageSw"] <= rd["read"]["pageCw"] + 1, rd["read"]
        assert rd["read"]["docSw"] <= rd["read"]["vw"], rd["read"]
    for label in ("drawer", "drawerLong"):
        dr = r["t203"][label]
        touchable(dr["bar"])
        assert not dr["read"]["past"] and dr["read"]["pageSw"] <= dr["read"]["pageCw"] + 1, dr["read"]

    # QA-2026-12-09-204: at 390 the trail's steps can be read, in Decisions and in the Reader
    for where in ("decisions", "reader", "readerLong"):
        readable(r["t204"][where])
