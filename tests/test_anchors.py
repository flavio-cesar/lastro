"""Anchors: a rule drops to review when what it depends on changes, and stays there."""

from __future__ import annotations

from conftest import TODAY, note_hashes
from lastro import anchors

PACKAGE = "sandbox/workstation/package.json"
EXPECT = 'contains:"packageManager": "pnpm@'


def test_evaluate_a_file_anchor(workspace):
    assert anchors.evaluate("file", PACKAGE, "exists", workspace) == ("ok", "")
    assert anchors.evaluate("file", PACKAGE, "", workspace) == ("ok", "")
    assert anchors.evaluate("file", PACKAGE, EXPECT, workspace) == ("ok", "")
    assert anchors.evaluate("file", "sandbox/missing.json", "exists", workspace) == ("broken", "sandbox/missing.json is missing")
    assert anchors.evaluate("file", "sandbox/missing.json", "absent", workspace) == ("ok", "")
    assert anchors.evaluate("file", PACKAGE, "absent", workspace)[0] == "broken"
    assert anchors.evaluate("file", PACKAGE, 'contains:"yarn@', workspace) == ("broken", f'{PACKAGE} no longer contains "yarn@')


def test_evaluate_refuses_to_look_outside_the_workspace_or_guess(workspace):
    assert anchors.evaluate("file", "../outside.txt", "exists", workspace)[0] == "unknown"
    assert anchors.evaluate("file", str(workspace / "sandbox"), "exists", workspace)[0] == "unknown"
    assert anchors.evaluate("file", PACKAGE, "matches:whatever", workspace)[0] == "unknown"
    assert anchors.evaluate("tool", "pnpm", "exists", workspace)[0] == "unknown"
    assert anchors.evaluate("file", "", "exists", workspace)[0] == "unknown"


def test_a_broken_anchor_sends_its_rules_to_review_with_the_reason(store, workspace):
    package = workspace / PACKAGE
    original = package.read_text(encoding="utf-8")

    first = anchors.check(store, workspace)
    assert [(a["name"], a["state"], a["demoted"]) for a in first] == [("workstation-package-manager", "ok", [])]

    package.write_text(original.replace("pnpm@9.12.0", "npm@10.9.0"), encoding="utf-8")
    broken = anchors.check(store, workspace)
    assert broken[0]["state"] == "broken" and broken[0]["demoted"] == ["install-with-pnpm"]

    rule = store.get_rule("install-with-pnpm")
    assert rule["status"] == "under_review"
    assert rule["review_reason"] == (
        f"anchor workstation-package-manager broke on {TODAY}: {PACKAGE} no longer contains \"packageManager\": \"pnpm@"
    )
    found = store.rules_for(project="workstation", task_kind="install")
    assert found["in_force"] == [] and [r["rule"] for r in found["under_review"]] == ["install-with-pnpm"]


def test_a_recovered_anchor_does_not_restore_the_rule(store, workspace):
    package = workspace / PACKAGE
    original = package.read_text(encoding="utf-8")
    anchors.check(store, workspace)
    package.unlink()
    assert anchors.check(store, workspace)[0]["detail"] == f"{PACKAGE} is missing"

    package.write_text(original, encoding="utf-8")
    recovered = anchors.check(store, workspace)
    assert recovered[0]["before"] == "broken" and recovered[0]["state"] == "ok" and recovered[0]["demoted"] == []
    assert store.get_rule("install-with-pnpm")["status"] == "under_review"

    # A person looks at it and decides it still holds.
    assert store.promote("install-with-pnpm")["changed"] is True
    rule = store.get_rule("install-with-pnpm")
    assert rule["status"] == "active" and "review_reason" not in rule


def test_a_check_that_finds_nothing_new_leaves_the_notes_untouched(store, workspace):
    anchors.check(store, workspace)  # first verdict: unknown -> ok
    before = note_hashes(store.vault)
    anchors.check(store, workspace)
    anchors.check(store, workspace)
    assert note_hashes(store.vault) == before
