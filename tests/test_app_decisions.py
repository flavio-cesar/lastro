"""The Decisions queue of `lastro app` on the invented notebook: one card per case, counts of cards, whole sentences.

QA-2026-12-09-002: items about the same places (file:line) with the same title are one card, and an answer
on it is recorded on every one of them. QA-2026-12-09-015 and 024: the line under a card's title is a whole
sentence with a fact of the case, never an instruction. QA-2026-12-09-004: a case where Lastro proposes no
winner keeps the answers `lastro decide` accepts for it.
"""

from __future__ import annotations

import shutil
from collections import Counter

import pytest

from lastro.app import start
from lastro.app.api import Api, ApiError
from lastro.decide import read_log

SHARED = frozenset({"global/AGENTS.md:8", "studio/constitution.md:18"})  # four items of the invented notebook


def places(card):
    return frozenset(f"{s['path']}:{s['line']}" for s in card["sides"])


@pytest.fixture
def api():
    ctx = start.demo_context("en")
    yield Api(ctx)
    shutil.rmtree(ctx.workdir, ignore_errors=True)


@pytest.mark.parametrize("lang", ["en", "pt"])
def test_one_card_per_case(lang):
    ctx = start.demo_context(lang)
    try:
        queue = Api(ctx).queue()
    finally:
        shutil.rmtree(ctx.workdir, ignore_errors=True)
    seen = Counter((places(c), c["title"]) for c in queue["items"])
    assert all(n == 1 for n in seen.values()), [k for k, n in seen.items() if n > 1]
    shared = [c for c in queue["items"] if places(c) == SHARED]
    assert len(shared) == 1 and len(shared[0]["twins"]) == 3, "the four items about these two lines are one card"
    # the card is the most urgent of its twins
    assert shared[0]["priority"] == "important"


def test_counts_are_cards(api):
    queue = api.queue()
    counts = api.state()["counts"]
    assert counts == queue["counts"]
    assert counts["waiting"] == len(queue["items"])
    assert counts["blocking"] == sum(1 for c in queue["items"] if c["priority"] == "blocking")
    assert counts["important"] == sum(1 for c in queue["items"] if c["priority"] == "important")
    assert counts["decided"] == 0


def test_a_note_names_the_card_of_each_item_it_waits_on(api):
    """The drawer's "Decide · N" counts cards: every item a note lists points to a card of the queue."""
    queue = api.queue()
    card_of = {c["id"]: c["id"] for c in queue["items"]} | {t: c["id"] for c in queue["items"] for t in c["twins"]}
    facts = api.facts("studio/constitution.md")
    items = [i for f in facts["lines"] for i in f["items"]]
    assert items and all(i["card"] == card_of[i["id"]] for i in items)
    assert len({i["card"] for i in items}) < len({i["id"] for i in items}), "twins are counted once"


def test_an_answer_closes_every_twin(api):
    queue = api.queue()
    card = next(c for c in queue["items"] if places(c) == SHARED)
    done = api.decide(card["id"], "approve", reason="the CI rule replaced it")
    assert sorted(done["items"]) == sorted([card["id"], *card["twins"]]) and done["skipped"] == []
    events = [e for v in api.ctx.where.vaults for e in read_log(v.log) if e.get("kind") == "decision"]
    assert {e["item"] for e in events} == {card["id"], *card["twins"]}
    assert all(e["status"] == "approved" and e["reason"] == "the CI rule replaced it" for e in events)
    after = api.queue()
    assert not [c for c in after["items"] if places(c) == SHARED], "no twin is left behind"
    assert done["counts"]["waiting"] == queue["counts"]["waiting"] - 1 == len(after["items"])
    assert done["counts"]["decided"] == 1


def test_a_written_answer_reaches_every_twin_with_its_text(api):
    card = next(c for c in api.queue()["items"] if places(c) == SHARED)
    api.decide(card["id"], "edit", text="Agents read only the latest agenda.")
    events = [e for v in api.ctx.where.vaults for e in read_log(v.log) if e.get("kind") == "decision"]
    assert len({e["item"] for e in events}) == 4
    assert all(e["status"] == "edited" and e["text"] == "Agents read only the latest agenda." for e in events)


def test_a_written_answer_says_where_apply_puts_it(capsys):
    """QA-2026-12-09-003: each card that takes a text names the file and line `lastro apply` changes for it,
    and `lastro apply` (dry run) changes exactly that place once the text is recorded."""
    import json

    from lastro.cli import main

    ctx = start.demo_context("en")
    try:
        api = Api(ctx)
        cards = [c for c in api.queue()["items"] if any(o["effect"] == "edit" for o in c["options"])]
        assert len(cards) >= 3
        assert all(not c["edit_at"] for c in api.queue()["items"] if c not in cards), "only cards that take a text"
        kinds = set()
        run = ctx.workdir / "round" / "run"
        for card in cards:
            assert len(card["edit_at"]) == 1, card["edit_at"]  # every case of the invented notebook knows its place
            [place] = card["edit_at"]
            api.decide(card["id"], "edit", text="Agents read only the latest agenda.")
            code = main(["apply", "--workspace", str(ctx.where.workspace.source), "--resolutions", str(run / "queue" / "resolutions.jsonl"),
                         "--claims", str(run / "pairs" / "claims.jsonl"), "--inventory", str(run / "inventory" / "inventory.jsonl"),
                         "--item", card["id"], "--dry-run", "--json"])
            [item] = json.loads(capsys.readouterr().out)["items"]
            assert code == 0 and item["status"] == "edited", item
            assert (item["label"], item["line"]) == (place["path"], place["line"]), (card["kind"], place, item["label"], item["line"])
            kinds.add((card["kind"], place["below"]))
        assert ("newer_memory", True) in kinds and any(not below for _, below in kinds), kinds
    finally:
        shutil.rmtree(ctx.workdir, ignore_errors=True)


def test_later_keeps_the_card_and_its_twins_waiting(api):
    queue = api.queue()
    card = next(c for c in queue["items"] if places(c) == SHARED)
    api.decide(card["id"], "defer")
    after = api.queue()
    again = [c for c in after["items"] if places(c) == SHARED]
    assert len(again) == 1 and again[0]["status"] == "deferred" and len(again[0]["twins"]) == 3
    assert after["counts"]["waiting"] == queue["counts"]["waiting"], "a card left for later still waits"


@pytest.mark.parametrize("lang", ["en", "pt"])
def test_the_line_under_the_title_is_a_whole_sentence_with_a_fact(lang):
    ctx = start.demo_context(lang)
    try:
        items = Api(ctx).queue()["items"]
    finally:
        shutil.rmtree(ctx.workdir, ignore_errors=True)
    banned = ("replaced it.", "substituiu.", "does not pick", "não escolhe", "One is enough.", "Basta uma.")
    for card in items:
        assert not any(b in card["why"] for b in banned), card["why"]
        assert len(card["why"].split()) <= 12, card["why"]
    deploy = next(c for c in items if c["priority"] == "blocking" and "studio/constitution.md:17" in places(c))
    assert deploy["why"] == {"en": "Your words of 2026-11-20 replace note B.", "pt": "Sua fala de 20/11/2026 substitui a nota B."}[lang]
    conflict = next(c for c in items if c["kind"] == "conflict")
    assert conflict["why"] == {"en": "Neither note has a date.", "pt": "Nenhuma das duas notas tem data."}[lang]
    copy = next(c for c in items if c["kind"] == "duplicate" and "global/AGENTS.md:9" in places(c))
    assert copy["why"] == {"en": "A is read for a task; B is read always.", "pt": "A é lida por tarefa; B é lida sempre."}[lang]


def test_no_winner_lets_you_pick_a_side(api):
    """QA-2026-12-09-004: with no proposal ("<a> or <b>"), "A holds" sends approve and "B holds" sends invert;
    A is the first name of the title. Writing a text of your own stays refused (no losing line for it)."""
    snap = api.knowledge.get()
    conflict = next(c for c in api.queue()["items"] if c["kind"] == "conflict")
    assert [(o["effect"], o["label"]) for o in conflict["options"]] == [
        ("approve", "A holds"), ("invert", "B holds"), ("keep_both", "Different scope"), ("refuse", "Not a conflict")]
    assert not any(o.get("suggested") for o in conflict["options"])
    first, second = snap.items[conflict["id"]]["title"].split(" or ")
    assert [s["claim"].split("/", 1)[1] for s in conflict["sides"]] == [first, second]
    with pytest.raises(ApiError) as caught:
        api.decide(conflict["id"], "edit", text="Agents propose; Ana edits.")
    assert caught.value.status == 400 and "no winner" in caught.value.detail


@pytest.mark.parametrize("effect, status", [("approve", "approved"), ("invert", "inverted")])
def test_post_decide_records_the_side_picked(effect, status):
    from test_app import Running

    running = Running(start.demo_context("pt"))
    try:
        _, queue, _ = running.call("GET", "/api/queue")
        conflict = next(c for c in queue["items"] if c["kind"] == "conflict")
        code, done, _ = running.call("POST", "/api/decide", {"item": conflict["id"], "effect": effect})
        assert code == 200 and done["status"] == status, done
        events = [e for v in running.ctx.where.vaults for e in read_log(v.log) if e.get("item") == conflict["id"]]
        assert events and all(e["status"] == status for e in events)
        _, after, _ = running.call("GET", "/api/queue")
        assert conflict["id"] not in {c["id"] for c in after["items"]}
    finally:
        running.stop()


# --- the screen, in a real headless Chrome (tools/app_decisions_check.mjs) -------------------------


@pytest.mark.slow
@pytest.mark.parametrize("size", ["1440x900", "1100x700"])
def test_the_decisions_screen(size):
    import json
    import subprocess
    import threading

    from lastro.app.server import AppServer
    from test_app_browser import TOOLS, chrome

    node, browser = shutil.which("node"), chrome()
    if not node or not browser:
        pytest.skip("needs Node and Chrome")
    ctx = start.demo_context("pt")
    server = AppServer(Api(ctx))
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    width, height = size.split("x")
    try:
        done = subprocess.run([node, str(TOOLS / "app_decisions_check.mjs"), browser, server.url(""), width, height],
                              capture_output=True, text=True, encoding="utf-8", timeout=300)
        r = json.loads(done.stdout.strip().splitlines()[-1])
        events = [e for v in ctx.where.vaults for e in read_log(v.log) if e.get("kind") == "decision"]
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(ctx.workdir, ignore_errors=True)
    assert "error" not in r, r
    assert not r["errors"], r["errors"]
    # 002: one card per case
    assert r["twins"]["repeated"] == 0 and r["twins"]["cards"] >= 12, r["twins"]
    # 011: the blocking count at most twice in the first fold
    assert len(r["blockingInFold"]) <= 2, r["blockingInFold"]
    # 015: whole sentences, no English in the screen's own words
    assert not r["words"]["english"] and not r["words"]["unfinished"], r["words"]
    # 004: "A vale" and "B vale", keys A and B, each naming the file of its side
    nw = r["noWinner"]
    assert [o[:3] for o in nw["options"][:2]] == [["approve", "A vale", "A"], ["invert", "B vale", "B"]], nw
    assert [o[3] + ".md" for o in nw["options"][:2]] == nw["sides"], nw
    # F-17: each side shows the real place of its file, whole, with the folders where the two part marked
    assert all(w.replace("\\", "/").split(":")[0].endswith("/" + s) and "@extra" not in w for w, s in zip(nw["whole"], nw["sides"])), nw
    assert nw["diffs"] and "constitution.md" in nw["diffs"], nw
    assert nw["rows"] == 1, "the four answers fit on one row"
    # 030: the keys are shown in the tooltips; A decides the card in focus, typing in a field never does
    assert ["Tecla A", "A"] in r["keyTips"]["options"] and r["keyTips"]["later"].endswith("Tecla D"), r["keyTips"]
    # 030 (retest): D and E are shown on "Later" and "Other: write it", as A and B are in the emblems
    shown = r["keyTips"]["shown"]
    assert shown["D"] == "D" and shown["E"] == "E" and shown["inside"], shown
    assert r["keyChosen"], "the key A chose the answer of the card in focus"
    assert r["typed"] == {"value": "a", "chosen": False, "leaving": False}, r["typed"]
    # 013: "Later" keeps the card in view, last in its group, marked; menu and head agree, before and after it is sent
    later = r["later"]
    assert later["present"] and later["mark"] and later["last"] and later["height"] > 100, later
    assert later["menu"] == later["head"], later
    assert r["laterSent"]["present"] and r["laterSent"]["mark"] and r["laterSent"]["menu"] == r["laterSent"]["head"], r["laterSent"]
    # 017: the filters' names follow the numbers shown; undo brings the card back where it was, with the focus
    after = r["afterKey"]["after"]
    assert int(after["head"]) == int(r["afterKey"]["before"]["head"]) - 1 and after["menu"] == after["head"], r["afterKey"]
    assert all(c["name"].endswith(" " + c["shown"]) for c in after["chips"]), after["chips"]
    assert r["afterKey"]["focusOnCard"], "after a decision the focus moves to the card that took its place"
    # 103: the word of the blocking count follows its number, decided by key and brought back by undo
    plural = lambda n: f"{n} bloqueante" if n == 1 else f"{n} bloqueantes"  # noqa: E731
    for counted in (r["afterKey"]["before"], after, r["undo"]):
        n = int(counted["blk"].split()[0]) if counted["blk"] else 0
        assert not n or counted["blk"] == plural(n), counted
    assert after["blk"] == "1 bloqueante", (r["afterKey"]["before"]["blk"], after["blk"])
    assert r["undo"]["focused"] and r["undo"]["index"] == r["keyIndex"], r["undo"]
    assert all(c["name"].endswith(" " + c["shown"]) for c in r["undo"]["chips"]), r["undo"]["chips"]
    # 003: the words say what happens to the text
    assert r["composer"]["label"] == "Texto novo da regra"
    # the place `lastro apply` changes (test_a_written_answer_says_where_apply_puts_it): the memory card's
    # text goes on a new line below the law it updates
    assert r["otherToast"] == "Texto novo guardado. Entra abaixo de constitution.md:9 quando você aplicar.", r["otherToast"]
    # 019: the whole composer in view; "Other: write it" never alone on a row
    assert r["composer"]["buttonBottom"] <= min(r["composer"]["viewport"], r["composer"]["listBottom"]), r["composer"]
    assert r["composer"]["focusInField"]
    assert r["otherRow"]["rows"] == 1 or r["otherRow"]["sharing"] > 1, r["otherRow"]
    assert all(o["rows"] == 1 or o["sharing"] > 1 for o in r["otherRows"]), r["otherRows"]
    assert r["laterSent"]["present"] and any(e["status"] == "deferred" for e in events)
