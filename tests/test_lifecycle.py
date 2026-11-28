"""The life of a rule: drafts get promoted, dates pass, rules retire, and nothing leaves the vault."""

from __future__ import annotations

import re
import subprocess
import sys

import pytest

from conftest import TODAY
from lastro import lifecycle
from lastro.demo import edit_status_in_note
from lastro.guard import GuardError
from lastro.model import STATUSES, RuleDraft
from lastro.store import NotFound, VaultError


def in_force(store, **situation):
    return sorted(row["rule"] for row in store.rules_for(**situation)["in_force"])


def freeze(store, name: str, until: str, status: str = "active"):
    store.record_rule(
        RuleDraft(name=name, title=name, rule="Freeze deploys.", origin="human", task_kinds=("deploy",), valid_until=until),
        status=status,
        confirmed_on="2026-11-01",
    )


def test_every_status_has_its_exits_and_archived_has_none():
    assert set(lifecycle.TRANSITIONS) == set(STATUSES)
    assert lifecycle.TRANSITIONS["archived"] == ()
    assert all(set(exits) <= set(STATUSES) for exits in lifecycle.TRANSITIONS.values())
    with pytest.raises(GuardError, match="cannot become active"):
        lifecycle.check_move("some-rule", "superseded", "active")
    with pytest.raises(GuardError, match="not a status"):
        lifecycle.check_move("some-rule", "active", "deleted")


@pytest.mark.parametrize(
    "value, today, past",
    [
        ("2026-11-30", "2026-12-01", True),
        ("2026-12-01", "2026-12-01", False),
        ("2026-11", "2026-12-01", True),
        ("2026-12", "2026-12-01", False),  # a month covers the whole month
        ("2026", "2026-12-31", False),  # a year covers the whole year
        ("2025", "2026-01-01", True),
        ("", "2026-12-01", False),
        (None, "2026-12-01", False),
    ],
)
def test_a_date_cut_to_a_month_or_a_year_covers_its_whole_period(value, today, past):
    assert lifecycle.is_past(value, today) is past


def test_a_rule_past_its_valid_until_drops_to_review_and_stays_in_the_vault(store):
    freeze(store, "expired", "2026-11-30")
    freeze(store, "still-valid", TODAY)
    freeze(store, "valid-this-year", "2026")

    found = store.rules_for(task_kind="deploy")
    assert sorted(row["rule"] for row in found["in_force"]) == ["still-valid", "valid-this-year"]
    assert [row["rule"] for row in found["under_review"]] == ["expired"]
    rule = store.get_rule("expired")
    assert rule["status"] == "under_review"
    assert rule["review_reason"] == f"valid_until 2026-11-30 passed (noticed on {TODAY})"
    # The note says so too: a person reading the vault sees the same status the agents get.
    note = store.note_path("Rule", "expired").read_text(encoding="utf-8")
    assert re.search(r"(?m)^status: under_review$", note)


def test_an_expired_rule_cannot_come_back_until_its_date_changes(store):
    freeze(store, "expired", "2026-11-30")
    store.stats()
    with pytest.raises(VaultError, match="has passed"):
        store.promote("expired")
    # Flipping the status by hand does not bring it back either.
    edit_status_in_note(store.note_path("Rule", "expired"), "under_review", "active")
    assert store.get_rule("expired")["status"] == "under_review"

    note = store.note_path("Rule", "expired")
    note.write_bytes(note.read_bytes().replace(b"2026-11-30", b"2027-06-30"))
    assert store.promote("expired")["changed"] is True
    rule = store.get_rule("expired")
    assert rule["status"] == "active" and "review_reason" not in rule and rule["confirmed_on"] == TODAY


def test_a_person_can_send_a_rule_to_review_and_put_it_back_by_hand(store):
    with pytest.raises(GuardError, match="say why"):
        store.send_to_review("install-with-pnpm", "   ")
    moved = store.send_to_review("install-with-pnpm", "The team is trying bun this month.")
    assert moved == {"name": "install-with-pnpm", "status": "under_review", "changed": True, "was": "active"}
    assert in_force(store, project="workstation", task_kind="install") == []
    assert store.review_queue()["under_review"][0]["review_reason"] == "The team is trying bun this month."

    edit_status_in_note(store.note_path("Rule", "install-with-pnpm"), "under_review", "active")
    rule = store.get_rule("install-with-pnpm")
    assert rule["status"] == "active" and "review_reason" not in rule and rule["confirmed_on"] == TODAY
    assert in_force(store, project="workstation", task_kind="install") == ["install-with-pnpm"]


def test_an_archived_rule_stays_reachable_and_never_comes_back(store):
    rules_before = store.stats()["nodes"]["Rule"]
    assert store.archive("install-with-npm", "Nobody uses npm here any more.")["was"] == "superseded"
    assert store.archive("install-with-npm")["changed"] is False
    assert store.stats()["nodes"]["Rule"] == rules_before

    reason = store.why("install-with-npm")
    assert reason["status"] == "archived" and reason["review_reason"] == "Nobody uses npm here any more."
    assert store.supersession_chain("install-with-npm")[0]["statuses"] == ["active", "archived"]
    with pytest.raises(VaultError, match="archived"):
        store.promote("install-with-npm")
    with pytest.raises(GuardError, match="cannot become under_review"):
        store.send_to_review("install-with-npm", "second thoughts")
    with pytest.raises(NotFound):
        store.archive("no-such-rule")


def test_a_draft_can_be_discarded_without_leaving_the_vault(store):
    store.draft_rule(RuleDraft(name="half-an-idea", title="Half an idea", rule="Maybe always squash."))
    assert store.archive("half-an-idea", "Not a rule, just a preference.")["was"] == "draft"
    assert store.get_rule("half-an-idea")["status"] == "archived"
    assert store.review_queue()["drafts"] == []


def test_a_rule_promoted_in_the_note_replaces_the_rule_it_supersedes(store):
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
    assert in_force(store, project="workstation", task_kind="install") == ["install-with-pnpm"]
    edit_status_in_note(store.note_path("Rule", "install-with-bun"), "draft", "active")
    assert in_force(store, project="workstation", task_kind="install") == ["install-with-bun"]
    assert store.get_rule("install-with-pnpm")["status"] == "superseded"
    chain = store.supersession_chain("install-with-npm")[0]
    assert chain["chain"] == ["install-with-bun", "install-with-pnpm", "install-with-npm"]


def test_the_queue_lists_what_waits_for_a_person(store):
    assert store.review_queue() == {"drafts": [], "under_review": []}
    store.draft_rule(RuleDraft(name="tag-releases", title="Tag releases", rule="Tag every release.", origin="agent"))
    store.send_to_review("no-force-push-on-shared-branches", "The branch model changed.")
    queue = store.review_queue()
    assert [(row["rule"], row["origin"]) for row in queue["drafts"]] == [("tag-releases", "agent")]
    assert [row["rule"] for row in queue["under_review"]] == ["no-force-push-on-shared-branches"]


def test_changing_what_is_in_force_from_the_command_line_needs_a_person(workspace):
    for command in (["promote", "install-with-npm"], ["archive", "install-with-pnpm"], ["review", "install-with-pnpm", "--reason", "x"]):
        done = subprocess.run(
            [sys.executable, "-m", "lastro", "--vault", str(workspace / "vault"), *command],
            capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=120,
        )
        assert done.returncode == 2 and "needs a person at the keyboard" in done.stderr, command
