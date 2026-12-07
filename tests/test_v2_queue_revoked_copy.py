"""The same words read once revoked and once still in force: one item, however the pair was found.

Before the fix, a pair found by its exact quote (no model, verdict `copy`)
became a duplicate that can wait, while the same two texts sent to the judge
(verdict `supersedes`, the revocation as winner) became a replaced rule still
cited, important. Which of the two a copy got depended only on which member of
the group the pair finder took as canonical. Everything here is invented.
"""

from __future__ import annotations

from typing import Any

from lastro.pairs.queue import as_ruled, resolve_pair

RULE = "Paint the fence on Sundays."


def view(cid: str, path: str, line: int, status: str, authority: str, date: str | None, read_mode: str) -> dict[str, Any]:
    return {
        "id": cid, "notebook": "garden", "category": "rule", "status": status, "authority": authority, "date": date,
        "source_date": None, "read_mode": read_mode, "level": "law", "file_kind": "law", "statement": RULE, "quote": RULE,
        "subject": "fence-paint", "scope": {}, "supersedes_hint": None, "decided_by": None, "confidence": "high",
        "platforms": ["claude"], "source": f"s-{cid[2:]}", "path": path, "lines": [line, line], "memory_index": False,
    }


REVOKED = view("c-000000000001", "garden/rules.md", 9, "revoked", "owner_quote", "2026-11-02", "on_task")
STILL = view("c-000000000002", "global/INSTRUCTIONS.md", 4, "in_force", "agent_note", None, "always")


def pair(verdict: str, winner: str | None, judge: str) -> dict[str, Any]:
    return {"kind": "pair", "id": "p-00000000000a", "a": REVOKED["id"], "b": STILL["id"], "verdict": verdict,
            "winner": winner, "confidence": "high", "why": "invented", "judge": judge, "level": "cheap"}


def test_a_copy_whose_readings_disagree_on_force_is_the_replacement_the_judge_would_call_it():
    by_quote = resolve_pair(pair("copy", None, "exact-quote"), REVOKED, STILL)
    by_judge = resolve_pair(pair("supersedes", "a", "recorded"), REVOKED, STILL)
    fields = ("resolution_kind", "priority", "rule_applied", "winner", "proposal")
    assert {k: by_quote[k] for k in fields} == {k: by_judge[k] for k in fields}
    assert (by_quote["resolution_kind"], by_quote["priority"], by_quote["rule_applied"], by_quote["winner"]) == (
        "superseded_cited", "important", "revoked_or_superseded_by_owner", "a")
    assert by_quote["proposal"].startswith('Take "Paint the fence on Sundays." (INSTRUCTIONS.md:4) out of force')


def test_the_revoked_side_wins_whichever_side_it_is():
    flipped = {**pair("copy", None, "exact-quote"), "a": STILL["id"], "b": REVOKED["id"]}
    assert as_ruled(flipped, STILL, REVOKED)["winner"] == "b"
    assert resolve_pair(flipped, STILL, REVOKED)["winner"] == "b"


def test_copies_that_agree_on_force_stay_duplicates():
    alive = {**REVOKED, "status": "in_force"}
    both_in_force = resolve_pair(pair("copy", None, "exact-quote"), alive, STILL)
    assert (both_in_force["resolution_kind"], both_in_force["priority"], both_in_force["winner"]) == ("duplicate", "can_wait", None)
    gone = {**STILL, "status": "superseded"}
    both_out = resolve_pair(pair("copy", None, "exact-quote"), REVOKED, gone)
    assert (both_out["resolution_kind"], both_out["priority"]) == ("duplicate", "can_wait")
    judged = pair("supersedes", "a", "recorded")
    assert as_ruled(judged, REVOKED, STILL) is judged  # only copies are read again
