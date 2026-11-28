"""Anchors: a rule drops to review when what it depends on changes, and stays there."""

from __future__ import annotations

import pytest

from conftest import TODAY, note_hashes
from lastro import anchors
from lastro.model import RuleDraft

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
    assert anchors.evaluate("service", "pnpm", "exists", workspace)[0] == "unknown"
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


def test_a_rule_a_person_confirmed_after_the_break_stays_in_force(store, workspace):
    package = workspace / PACKAGE
    original = package.read_text(encoding="utf-8")
    anchors.check(store, workspace)
    package.write_text(original.replace("pnpm@9.12.0", "npm@10.9.0"), encoding="utf-8")
    assert anchors.check(store, workspace)[0]["demoted"] == ["install-with-pnpm"]

    # "Yes, it still holds": by the command, or by editing `status` in the note.
    store.promote("install-with-pnpm")
    again = anchors.check(store, workspace)
    assert again[0]["state"] == "broken" and again[0]["demoted"] == []
    assert store.get_rule("install-with-pnpm")["status"] == "active"

    note = store.vault / "Rule" / "install-with-pnpm.md"
    assert store.send_to_review("install-with-pnpm", "looking again")["changed"] is True
    note.write_bytes(note.read_bytes().replace(b"status: under_review", b"status: active"))
    assert anchors.check(store, workspace)[0]["demoted"] == []
    assert store.get_rule("install-with-pnpm")["status"] == "active"

    # What the check finds changes again: the earlier answer was about another situation.
    package.unlink()
    gone = anchors.check(store, workspace)
    assert gone[0]["detail"] == f"{PACKAGE} is missing" and gone[0]["demoted"] == ["install-with-pnpm"]


def test_a_check_that_finds_nothing_new_leaves_the_notes_untouched(store, workspace):
    anchors.check(store, workspace)  # first verdict: unknown -> ok
    before = note_hashes(store.vault)
    anchors.check(store, workspace)
    anchors.check(store, workspace)
    assert note_hashes(store.vault) == before


def test_a_tool_anchor_looks_for_the_program_on_path(workspace, monkeypatch):
    monkeypatch.setattr(anchors.shutil, "which", lambda name: "/usr/bin/pnpm" if name == "pnpm" else None)
    assert anchors.evaluate("tool", "pnpm", "exists", workspace) == ("ok", "")
    assert anchors.evaluate("tool", "pnpm", "", workspace) == ("ok", "")
    assert anchors.evaluate("tool", "pnpm", "absent", workspace) == ("broken", "pnpm is on PATH")
    assert anchors.evaluate("tool", "yarn", "exists", workspace) == ("broken", "yarn is not on PATH")
    assert anchors.evaluate("tool", "yarn", "absent", workspace) == ("ok", "")
    # The target is a name. It is never run, so a command line is not accepted.
    assert anchors.evaluate("tool", "pnpm --version; echo x", "exists", workspace)[0] == "unknown"


def test_a_version_anchor_compares_an_installed_package(workspace):
    assert anchors.evaluate("version", "relate-db", "==1.4.0", workspace) == ("ok", "")
    assert anchors.evaluate("version", "relate-db", ">=1.4", workspace) == ("ok", "")
    assert anchors.evaluate("version", "relate-db", ">=2", workspace) == ("broken", "relate-db is 1.4.0, expected >=2")
    assert anchors.evaluate("version", "no-such-package-here", "==1", workspace) == (
        "broken",
        "no-such-package-here is not installed",
    )
    assert anchors.evaluate("version", "relate-db", "latest", workspace)[0] == "unknown"


@pytest.mark.parametrize(
    "installed, expect, verdict",
    [
        ("1.4.0", "==1.4", True),
        ("1.4.1", "==1.4", False),
        ("1.10.0", ">1.9", True),  # by number, not by text
        ("2.0.0rc1", ">=2", True),
        ("1.4.0", "<1.4.0", False),
        ("1.4.0", "!=1.5", True),
        ("1.4.0", "~=1.4", None),
    ],
)
def test_versions_compare_by_number(installed, expect, verdict):
    assert anchors.compare_versions(installed, expect) is verdict


def test_a_date_anchor_holds_until_its_date(workspace):
    assert anchors.evaluate("date", "2026-12-31", "before", workspace, TODAY) == ("ok", "")
    assert anchors.evaluate("date", "2026-11-30", "before", workspace, TODAY) == ("broken", "2026-11-30 has passed")
    assert anchors.evaluate("date", "2026", "before", workspace, TODAY) == ("ok", "")
    assert anchors.evaluate("date", "next week", "before", workspace, TODAY)[0] == "unknown"
    assert anchors.evaluate("date", "2026-12-31", "after", workspace, TODAY)[0] == "unknown"


def test_each_kind_of_anchor_can_send_a_rule_to_review(store, workspace, monkeypatch):
    monkeypatch.setattr(anchors.shutil, "which", lambda name: None)
    store.record_anchor("the-old-cli-is-installed", "tool", "old-cli", "exists", "The old CLI is installed")
    store.record_anchor("relate-is-still-1-4", "version", "relate-db", "==1.4.0", "Relate is still 1.4")
    store.record_anchor("the-freeze-is-on", "date", "2026-11-30", "before", "The release freeze is on")
    store.record_anchor("a-mystery", "file", "sandbox/workstation/package.json", "matches:x", "Cannot be judged")
    pairs = (
        ("use-the-old-cli", "the-old-cli-is-installed"),
        ("pin-relate", "relate-is-still-1-4"),
        ("no-deploys", "the-freeze-is-on"),
        ("mystery-rule", "a-mystery"),
    )
    for name, anchor in pairs:
        store.record_rule(
            RuleDraft(name=name, title=name, rule="Text of the rule.", origin="human", anchors=(anchor,)),
            status="active",
            confirmed_on="2026-11-01",
        )

    report = {entry["name"]: entry for entry in anchors.check(store, workspace)}
    assert report["the-old-cli-is-installed"]["demoted"] == ["use-the-old-cli"]
    assert report["relate-is-still-1-4"]["state"] == "ok" and report["relate-is-still-1-4"]["demoted"] == []
    assert report["the-freeze-is-on"]["demoted"] == ["no-deploys"]
    # An anchor nobody can judge is reported and demotes nothing.
    assert report["a-mystery"]["state"] == "unknown" and report["a-mystery"]["demoted"] == []
    assert store.get_rule("mystery-rule")["status"] == "active"
    assert "2026-11-30 has passed" in store.get_rule("no-deploys")["review_reason"]
