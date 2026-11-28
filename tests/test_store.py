"""The store: drafts, promotion by a person, manual edits, nothing ever removed."""

from __future__ import annotations

import re
import threading
import time

import pytest

from conftest import REPO, TODAY
from lastro.demo import edit_status_in_note
from lastro.guard import GuardError
from lastro.model import IncidentDraft, RuleDraft
from lastro.store import NotFound, Store, VaultBusy, VaultError, VaultLock


def in_force(store: Store, **situation) -> list[str]:
    return [row["rule"] for row in store.rules_for(**situation)["in_force"]]


def test_example_vault_counts(store):
    counts = store.stats()
    assert counts["nodes"] == {"Anchor": 1, "Family": 2, "Incident": 3, "Project": 1, "Rule": 5, "TaskKind": 4, "Tool": 1}
    assert counts["rules_by_status"] == {"active": 4, "superseded": 1}
    assert counts["relationships"]["SUPERSEDES"] == 1


def test_a_draft_is_saved_but_not_in_force(store):
    saved = store.draft_rule(
        RuleDraft(
            name="tag-releases",
            title="Tag releases",
            rule="Tag every release commit.",
            why="An untagged release could not be rebuilt.",
            tools=("git",),
            task_kinds=("push",),
            incident=IncidentDraft(name="release-could-not-be-rebuilt", title="A release could not be rebuilt"),
        )
    )
    assert saved == {"name": "tag-releases", "status": "draft", "note": "Rule/tag-releases.md"}
    assert store.note_path("Rule", "tag-releases").is_file()
    assert "tag-releases" not in in_force(store, tool="git", task_kind="push")
    rule = store.get_rule("tag-releases")
    assert rule["origin"] == "agent" and rule["status"] == "draft" and "confirmed_on" not in rule
    assert store.why("tag-releases")["incidents"][0]["name"] == "release-could-not-be-rebuilt"


def test_a_draft_never_overwrites(store):
    with pytest.raises(GuardError, match="already exists"):
        store.draft_rule(RuleDraft(name="install-with-pnpm", title="x", rule="Use yarn."))
    assert "pnpm" in store.get_rule("install-with-pnpm")["rule"]


def test_a_failed_draft_leaves_nothing_behind(store):
    with pytest.raises(NotFound):
        store.draft_rule(RuleDraft(name="half-made", title="Half made", rule="x y", anchors=("no-such-anchor",)))
    with pytest.raises(NotFound):
        store.get_rule("half-made")


def test_delivered_text_is_refused_as_a_draft(store):
    with pytest.raises(GuardError, match="already delivered"):
        store.draft_rule(
            RuleDraft(name="echo", title="Echo", rule="- [lastro:no-force-push-on-shared-branches] Never force-push.")
        )


def test_promotion_makes_a_rule_active_and_supersedes_the_old_one(store):
    store.draft_rule(
        RuleDraft(
            name="install-with-bun",
            title="Install with bun",
            rule="Install dependencies with bun.",
            projects=("workstation",),
            task_kinds=("install",),
            supersedes=("install-with-pnpm",),
        )
    )
    result = store.promote("install-with-bun")
    assert result == {"name": "install-with-bun", "status": "active", "changed": True, "superseded": ["install-with-pnpm"]}
    assert in_force(store, project="workstation", task_kind="install") == ["install-with-bun"]
    assert store.get_rule("install-with-bun")["confirmed_on"] == TODAY
    # The replaced rules are still there, and the chain reaches back to the first one.
    assert store.get_rule("install-with-pnpm")["status"] == "superseded"
    chain = store.supersession_chain("install-with-npm")
    assert chain[0]["chain"] == ["install-with-bun", "install-with-pnpm", "install-with-npm"]
    assert store.stats()["nodes"]["Rule"] == 6


def test_only_drafts_and_rules_under_review_can_be_promoted(store):
    with pytest.raises(VaultError, match="superseded"):
        store.promote("install-with-npm")
    assert store.promote("install-with-pnpm")["changed"] is False
    with pytest.raises(NotFound):
        store.promote("no-such-rule")


def test_a_status_edit_in_the_note_is_a_promotion(store):
    store.draft_rule(RuleDraft(name="tag-releases", title="Tag releases", rule="Tag every release.", task_kinds=("push",)))
    edit_status_in_note(store.note_path("Rule", "tag-releases"), "draft", "active")
    assert "tag-releases" in in_force(store, task_kind="push")
    assert store.get_rule("tag-releases")["confirmed_on"] == TODAY


def test_a_note_written_by_hand_becomes_a_draft(store):
    note = store.vault / "Rule" / "label-your-branches.md"
    note.write_bytes(b"---\ntitle: Label your branches\n---\nName the branch after the ticket.\n\n## why\n\nNobody could tell what a branch was for.\n")
    rule = store.get_rule("label-your-branches")
    assert rule["status"] == "draft" and rule["origin"] == "human"
    assert rule["rule"] == "Name the branch after the ticket."
    assert rule["why"] == "Nobody could tell what a branch was for."
    assert "label-your-branches" not in in_force(store)


def test_a_repeated_section_typed_by_hand_gets_a_clear_error(store):
    note = store.note_path("Rule", "install-with-pnpm")
    note.write_bytes(note.read_bytes() + b"\n## why\n\nA second why.\n")
    with pytest.raises(VaultError, match="repeats a section heading"):
        store.stats()


def test_opening_and_reading_leaves_the_notes_untouched(store):
    from conftest import note_hashes

    before = note_hashes(store.vault)
    store.stats()
    store.rules_for(project="workstation")
    store.why("install-with-pnpm")
    assert note_hashes(store.vault) == before


def test_a_batch_opens_once_and_lands_together(store):
    index_before = store.index_path.stat().st_mtime_ns if store.index_path.exists() else 0
    with store.batch():
        store.ensure_node("Tool", "docker", title="docker")
        store.draft_rule(RuleDraft(name="pin-base-images", title="Pin base images", rule="Pin every base image by digest.", tools=("docker",)))
        # Still inside the block: the notes are not on disk yet, and reads see the new rule.
        assert not store.note_path("Rule", "pin-base-images").exists()
        assert store.get_rule("pin-base-images")["status"] == "draft"
    assert store.note_path("Rule", "pin-base-images").is_file() and store.note_path("Tool", "docker").is_file()
    assert store.index_path.stat().st_mtime_ns >= index_before
    # Outside the block every operation opens and closes on its own again.
    assert store.stats()["nodes"]["Rule"] == 6


def test_a_batch_that_fails_leaves_the_notes_as_they_were(store):
    from conftest import note_hashes

    store.stats()
    before = note_hashes(store.vault)
    with pytest.raises(NotFound):
        with store.batch():
            store.draft_rule(RuleDraft(name="first-of-two", title="First of two", rule="Text one."))
            store.draft_rule(RuleDraft(name="second-of-two", title="Second of two", rule="Text two.", anchors=("no-such-anchor",)))
    assert note_hashes(store.vault) == before
    assert store.stats()["nodes"]["Rule"] == 5


def test_the_code_has_no_statement_that_removes_nodes():
    sources = list((REPO / "src" / "lastro").rglob("*.py")) + list((REPO / "queries").glob("*.cypher"))
    assert len(sources) > 8
    for path in sources:
        assert not re.search(r"\b(DETACH|DELETE)\b", path.read_text(encoding="utf-8")), path.name


def test_the_lock_admits_one_holder_at_a_time(tmp_path):
    path = tmp_path / "state" / "vault.lock"
    order = []

    def second():
        with VaultLock(path, timeout=5):
            order.append("second")

    with VaultLock(path, timeout=5):
        thread = threading.Thread(target=second)
        thread.start()
        time.sleep(0.2)
        order.append("first")
    thread.join(5)
    assert order == ["first", "second"]

    outcome = []

    def impatient():
        try:
            with VaultLock(path, timeout=0.2):
                outcome.append("entered")
        except VaultBusy:
            outcome.append("busy")

    with VaultLock(path, timeout=5):
        thread = threading.Thread(target=impatient)
        thread.start()
        thread.join(5)
    assert outcome == ["busy"]


def test_the_holder_may_take_the_lock_again(tmp_path):
    path = tmp_path / "state" / "vault.lock"
    outcome = []

    def other(label):
        try:
            with VaultLock(path, timeout=0.2):
                outcome.append(f"{label}: entered")
        except VaultBusy:
            outcome.append(f"{label}: busy")

    def from_another_thread(label):
        thread = threading.Thread(target=other, args=(label,))
        thread.start()
        thread.join(5)

    with VaultLock(path, timeout=1):
        with VaultLock(path, timeout=1):
            pass
        from_another_thread("inner block left")  # the outer block still holds the vault
    from_another_thread("released")
    assert outcome == ["inner block left: busy", "released: entered"]
