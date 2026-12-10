"""The fourth QA round of Decisions, the Reader, the note drawer and the frame (tools/app_qa4_check.mjs).

In a real headless Chrome, on the invented notebook: the note filter lives only in the address (the
Decisions tab opens all the cards); the note chip names the place the cards show and each side on the note
says so; a decision in its undo window is announced (`lastro:pending`) and the Map's drawer counts it as
taken; the Map's trail reads at 1100; the Reader's closed panels take no focus at 390; the theme changes
colour over a short transition. Needs Node and Chrome.

Also, with no browser: no card says "law" (QA-2026-12-09-207).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from lastro.app import cards, start
from lastro.app.api import Api
from lastro.app.server import AppServer
from test_app_browser import TOOLS, chrome

AGENDA_NOTE = "claude-memory/feedback-read-whole-agenda.md"  # the note tools/app_qa4_check.mjs filters by
LAW = re.compile(r"\b(lei|leis|law|laws)\b", re.IGNORECASE)
ASSETS = Path(__file__).resolve().parents[1] / "src" / "lastro" / "app" / "assets"


def words_of(value) -> list[str]:
    if isinstance(value, dict):
        return [w for v in value.values() for w in words_of(v)]
    return [value] if isinstance(value, str) else []


def test_no_card_says_law():
    """QA-2026-12-09-207: a card says "Regra" / "rule", never "lei" / "law", in its title, why and answers."""
    for table in (cards.SUMMARY, cards.LABELS):
        for lang in ("pt", "en"):
            bad = [w for w in words_of(table[lang]) if LAW.search(w)]
            assert not bad, (lang, bad)
    for lang in ("pt", "en"):
        ctx = start.demo_context(lang)
        try:
            items = Api(ctx).queue()["items"]
            memory = [c for c in items if c["kind"] == "newer_memory"]
            assert memory, "the invented notebook has a newer memory card"
            for c in items:
                # the proposal comes from pairs/ as it is on disk ("duas leis"), and is said on the Map's queue
                said = [c["title"], c["why"], c["summary"], c["proposal"] or "", *(o["label"] for o in c["options"])]
                assert not [s for s in said if LAW.search(s)], (lang, c["id"], said)
            rule = {"pt": "A regra continua valendo", "en": "The rule still holds"}[lang]
            assert any(o["label"] == rule for o in memory[0]["options"]), memory[0]["options"]
        finally:
            shutil.rmtree(ctx.workdir, ignore_errors=True)
    # words that are not cards' own (an agent's options, the queue's proposal) are said with "rule" too
    assert cards.rule_words("Duas leis: a Lei do estúdio vale") == "Duas regras: a Regra do estúdio vale"
    assert cards.rule_words("two laws; the law holds") == "two rules; the rule holds"
    assert cards.rule_words("o leitor lê a leitura") == "o leitor lê a leitura"
    # and the front's own words for a card
    for name in ("i18n.js", "screens/decisoes-card.js", "screens/decisoes-head.js", "screens/decisoes-note.js"):
        text = (ASSETS / name).read_text(encoding="utf-8")
        strings = re.findall(r'"([^"\n]*)"|`([^`\n]*)`', text)
        bad = [a or b for a, b in strings if LAW.search(a or b) and "law" != (a or b)]  # "law" alone is the brand icon's name
        assert not bad, (name, bad)


def run_check(lang: str = "pt") -> dict:
    node, browser = shutil.which("node"), chrome()
    if not node or not browser:
        pytest.skip("needs Node and Chrome")
    ctx = start.demo_context(lang)
    server = AppServer(Api(ctx))
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        shots = [os.environ["LASTRO_QA4_SHOTS"]] if os.environ.get("LASTRO_QA4_SHOTS") else []  # a folder for the screenshots
        done = subprocess.run([node, str(TOOLS / "app_qa4_check.mjs"), browser, server.url(""), *shots],
                              capture_output=True, text=True, encoding="utf-8", timeout=420)
        r = json.loads(done.stdout.strip().splitlines()[-1])
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(ctx.workdir, ignore_errors=True)
    assert "error" not in r, r
    assert not r["errors"], r["errors"]
    return r


def readable(trail: dict) -> None:
    """Every step of the trail on screen whole, or cut with an ellipsis and at least 36 px wide."""
    assert not trail.get("hidden") and trail["steps"], trail
    assert not trail["overflow"], trail
    for s in trail["steps"]:
        assert s["sw"] <= s["cw"] + 1 or (s["ellipsis"] and s["cw"] >= 36), s
    assert all(g <= 24 for g in trail["gaps"]), trail


def same_colour(a: str, b: str) -> bool:
    return re.findall(r"[\d.]+", a) == re.findall(r"[\d.]+", b)


@pytest.fixture(scope="module")
def r():
    return run_check("pt")


@pytest.mark.slow
def test_206_the_chip_names_the_place_and_the_side_says_it(r):
    # QA-2026-12-09-206: the chip names the note (since the fifth round, the file you opened: test_app_qa5.py), the
    # whole sentence in its tooltip; each card says how it is about it, and each side in the note carries a
    # visible, quiet "Nesta nota" that is no button
    f = r["t206"]
    places = [s["place"] for s in f["sides"]]
    assert places and all(n >= 1 for n in f["cards"]), f
    assert all(p.split(":")[0] == AGENDA_NOTE for p in places), f
    assert f["chip"] == AGENDA_NOTE.split("/")[-1], f
    assert f["claimText"] and f["claimText"] in f["tip"], f
    for s in f["sides"]:
        assert s["label"] == "Nesta nota" and s["seen"], s
        assert s["tag"] != "BUTTON" and not s["focusable"] and s["cursor"] != "pointer", s
        assert s["border"] in ("0px", None) and s["bg"] in ("rgba(0, 0, 0, 0)", "transparent"), s



@pytest.mark.slow
def test_302_the_note_filter_lives_in_the_address(r):
    # QA-2026-12-09-302: the tab opens all the cards (none of the note's filter), as a reload does; the back
    # arrow brings the filtered list back, its address saying so
    for step in ("tab", "reload"):
        s = r["t302"][step]
        assert s["hash"] == "#/decisoes" and s["chip"] is None and s["allPressed"] == "true", (step, s)
        assert s["cards"] == s["title"] == s["badge"] and s["cards"] > 3 and not s["empty"], (step, s)
    assert r["t302"]["tab"]["cards"] == r["t302"]["reload"]["cards"], r["t302"]
    back = r["t302"]["back"]
    assert "nota=" in back["hash"] and back["chip"] and back["cards"] < r["t302"]["tab"]["cards"], back



@pytest.mark.slow
def test_301_a_pending_decision_is_announced_and_counted(r):
    # QA-2026-12-09-301: a decision says which items it takes, the card and its twins, at once; undone, the same
    # items come back; nothing was sent
    t = r["t301"]
    assert t["target"], t
    ids = [t["target"]["id"], *t["target"]["twins"]]
    assert t["decided"] == [{"items": ids, "undone": False}], t
    assert t["undone"] == [{"items": ids, "undone": False}, {"items": ids, "undone": True}], t
    assert t["sent"] == 0, t
    # the Map's drawer counts a decision in its undo window as taken, and counts it again once undone
    assert t["mapReady"], t
    d = t["drawer"]
    n = lambda text: 0 if not text else (int(text.split("·")[-1]) if "·" in text else 1)  # noqa: E731
    assert n(d["before"]) >= 2 and n(d["pending"]) == n(d["before"]) - 1 and n(d["undone"]) == n(d["before"]), d



@pytest.mark.slow
def test_204_the_map_trail_reads_where_room_is_short(r):
    # QA-2026-12-09-204: on the Map with a note open, at 1100 and wherever room is short, every step reads
    for label in ("map1100", "map1280", "map1180"):
        readable(r["t204"][label])



@pytest.mark.slow
def test_309_the_theme_changes_over_a_short_transition(r):
    # QA-2026-12-09-309, as QA-2026-12-10 F-15 changed it: no colour transition per element (each one crossed
    # over on its own clock and the screen came apart); the bar has its new colour within the first frames,
    # never a colour in between, and nothing moves on the page. The one cross-fade, of the whole screen, is
    # tests/test_app_f3.py's.
    c = r["t309"]
    assert not same_colour(c["from"], c["to"]), c
    assert not [x for x in c["transitions"] or [] if x["prop"] == "background-color"], c["transitions"]
    middle = [s for s in c["samples"] if not same_colour(s[1], c["from"]) and not same_colour(s[1], c["to"])]
    assert not middle, c["samples"]
    assert same_colour(c["samples"][1][1], c["to"]) and same_colour(c["samples"][-1][1], c["to"]), c["samples"]
    assert all(s[2] == c["boxFrom"] for s in c["samples"]) and c["moves"] == 0, c


@pytest.mark.slow
def test_308_closed_reader_panels_take_no_focus(r):
    # QA-2026-12-09-308: at 390 the closed panels are inert and Tab never lands in them; open, they take focus
    p = r["t308"]
    for state in ("closed", "factsClosed"):
        assert p[state]["facts"]["inert"] and p[state]["facts"]["reach"] == 0, (state, p[state])
        assert p[state]["tree"]["inert"] and p[state]["tree"]["reach"] == 0, (state, p[state])
    assert "facts" not in p["tab"] and "tree" not in p["tab"], p["tab"]
    assert not p["factsOpen"]["facts"]["inert"] and p["factsOpen"]["facts"]["reach"] > 0, p["factsOpen"]
    assert not p["treeOpen"]["tree"]["inert"] and p["treeOpen"]["tree"]["reach"] > 0, p["treeOpen"]
    assert not p["wide"]["facts"]["inert"] and not p["wide"]["tree"]["inert"], p["wide"]  # at 1440 both are columns
