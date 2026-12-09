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


def test_no_winner_keeps_the_answers_decide_accepts(api):
    """QA-2026-12-09-004: "A holds" and "B holds" would be approve and invert, which `lastro decide` refuses
    for a case with no winner (record.refusal). The card offers what is accepted, and the refusal stands."""
    conflict = next(c for c in api.queue()["items"] if c["kind"] == "conflict")
    assert [o["effect"] for o in conflict["options"]] == ["keep_both", "refuse"]
    for effect in ("approve", "invert"):
        with pytest.raises(ApiError) as caught:
            api.decide(conflict["id"], effect)
        assert caught.value.status == 400 and "no winner" in caught.value.detail
