"""Repair: a stuck vault opens again, the unsaved write is applied and no edit is lost."""

from __future__ import annotations

import json
import shutil

import pytest
import relate

import harness
from conftest import note_hashes
from lastro import repair, vaultfiles
from lastro.cli import main
from lastro.store import FLUSH_ATTEMPTS, Store, VaultBusy, VaultChanged, VaultError

SET_TITLE = "MATCH (r:Rule {name: 'install-with-pnpm'}) SET r.title = 'Pending title'"
NEW_DRAFT = "CREATE (:Rule {name: 'pending-draft', title: 'Pending draft', status: 'draft', origin: 'test', rule: 'Not saved yet.'})"
EDITED = "ask-before-cleaning-untracked-files"


def raise_severity(store: Store, rule: str = EDITED) -> None:
    harness.edit_note(store.vault / "Rule" / f"{rule}.md", lambda text: text.replace("severity: medium", "severity: high"))


def actions(report: dict) -> dict[str, str]:
    return {action["note"]: action["action"] for action in report["actions"]}


def total(store: Store) -> int:
    return sum(vaultfiles.count_notes(store.vault).values())


def test_a_healthy_vault_is_left_alone(store):
    store.stats()
    before = note_hashes(store.vault)
    report = repair.repair(store)
    assert report["status"] == "healthy" and report["actions"] == [] and report["backup"] is None
    assert report["notes_before"] == report["notes_after"] == 17
    assert note_hashes(store.vault) == before


def test_every_clean_operation_refreshes_the_last_good_copy(store):
    store.stats()
    kept = store.state_dir / vaultfiles.LAST_GOOD
    assert set(vaultfiles.note_files(kept)) == set(vaultfiles.note_files(store.vault))
    raise_severity(store)
    store.stats()
    note = f"Rule/{EDITED}.md"
    assert vaultfiles.last_good(store.state_dir, note) == (store.vault / note).read_bytes()
    assert b"severity: high" in vaultfiles.last_good(store.state_dir, note)


def test_an_edit_made_while_a_write_was_unsaved(store):
    store.stats()
    harness.leave_unsaved_write(store.vault, SET_TITLE)
    raise_severity(store)
    (store.vault / "Rule" / "label-your-branches.md").write_bytes(b"Name the branch after the ticket.\r\n")
    (store.vault / "TaskKind" / "cleanup.md").unlink()
    with pytest.raises(VaultChanged, match="lastro repair"):
        store.stats()

    report = repair.repair(store)

    assert report["status"] == "repaired"
    assert actions(report) == {
        f"Rule/{EDITED}.md": "edit-kept",
        "Rule/label-your-branches.md": "new-note-kept",
        "TaskKind/cleanup.md": "removed-note-restored",
    }
    assert store.get_rule("install-with-pnpm")["title"] == "Pending title"  # the unsaved write
    assert store.get_rule(EDITED)["severity"] == "high"  # the edit
    made_by_hand = store.get_rule("label-your-branches")
    assert made_by_hand["status"] == "draft" and made_by_hand["rule"] == "Name the branch after the ticket."
    assert (store.vault / "TaskKind" / "cleanup.md").is_file()
    # 17 on disk when the repair started (one removed, one added by hand), 18 once the removed one is back.
    assert (report["notes_before"], report["notes_after"]) == (17, 18)
    assert report["backup"] is None and not (store.state_dir / "repair").exists() or not any((store.state_dir / "repair").iterdir())


def test_a_note_changed_by_both_sides_keeps_the_write_and_saves_the_edit(store):
    store.stats()
    harness.leave_unsaved_write(store.vault, SET_TITLE)
    harness.edit_note(store.vault / "Rule" / "install-with-pnpm.md", lambda text: text.replace("severity: medium", "severity: low"))

    report = repair.repair(store, stamp="test")

    assert report["status"] == "repaired" and actions(report) == {"Rule/install-with-pnpm.md": "conflict"}
    rule = store.get_rule("install-with-pnpm")
    assert rule["title"] == "Pending title" and rule["severity"] == "medium"
    waiting = store.state_dir / "repair" / "test" / repair.EDITS_FOLDER / "Rule" / "install-with-pnpm.md"
    assert report["backup"] == str(store.state_dir / "repair" / "test")
    assert b"severity: low" in waiting.read_bytes()
    assert "changed both by the unsaved write and by hand" in report["message"]


def test_an_unsaved_write_that_creates_a_note(store):
    store.stats()
    harness.leave_unsaved_write(store.vault, NEW_DRAFT)
    raise_severity(store)
    report = repair.repair(store)
    assert report["status"] == "repaired"
    assert (report["notes_before"], report["notes_after"]) == (17, 18)
    assert store.get_rule("pending-draft")["status"] == "draft"
    assert store.get_rule(EDITED)["severity"] == "high"


def test_windows_line_endings_are_converted_in_place(store):
    store.stats()
    note = store.vault / "Rule" / "rehearse-migrations-on-a-copy.md"
    original = note.read_bytes()
    harness.leave_unsaved_write(store.vault, SET_TITLE)
    note.write_bytes(b"\xef\xbb\xbf" + original.replace(b"\n", b"\r\n"))
    shutil.rmtree(store.state_dir / vaultfiles.LAST_GOOD)  # line endings need no earlier copy

    report = repair.repair(store)

    assert report["status"] == "repaired" and report["backup"] is None
    assert actions(report) == {"Rule/rehearse-migrations-on-a-copy.md": "line-endings-converted"}
    assert note.read_bytes() == original
    assert (report["notes_before"], report["notes_after"]) == (17, 17)
    assert store.get_rule("install-with-pnpm")["title"] == "Pending title"


def test_without_an_earlier_copy_nothing_is_touched_unless_asked(store):
    store.stats()
    shutil.rmtree(store.state_dir / vaultfiles.LAST_GOOD)
    harness.leave_unsaved_write(store.vault, SET_TITLE)
    raise_severity(store)
    before = note_hashes(store.vault)

    blocked = repair.repair(store)
    assert blocked["status"] == "blocked" and "--discard-unsaved" in blocked["message"]
    assert actions(blocked) == {f"Rule/{EDITED}.md": "no-earlier-version"}
    assert note_hashes(store.vault) == before and vaultfiles.pending_writes(store.vault)

    forced = repair.repair(store, discard_unsaved=True, stamp="test")
    assert forced["status"] == "repaired"
    assert store.get_rule(EDITED)["severity"] == "high"  # the notes on disk are the truth
    assert store.get_rule("install-with-pnpm")["title"] == "Install with pnpm"  # the unsaved write is not applied
    assert (store.state_dir / "repair" / "test" / "relate-state" / "wal").is_dir()  # and it is kept, not thrown away
    assert forced["notes_after"] == 17


def test_a_dry_run_touches_nothing(store):
    store.stats()
    harness.leave_unsaved_write(store.vault, SET_TITLE)
    raise_severity(store)
    before = note_hashes(store.vault)
    report = repair.repair(store, dry_run=True)
    assert report["status"] == "would-repair" and len(report["actions"]) == 1
    assert note_hashes(store.vault) == before
    assert not (store.state_dir / "repair").exists()
    with pytest.raises(VaultChanged):
        store.stats()


def test_an_edit_that_breaks_the_vault_on_its_own_is_set_aside(store):
    store.stats()
    harness.leave_unsaved_write(store.vault, SET_TITLE)
    harness.edit_note(store.vault / "Rule" / f"{EDITED}.md", lambda text: text + "\n## why\n\nA second why.\n\n## why\n\nA third.\n")

    report = repair.repair(store, stamp="test")

    assert report["status"] == "repaired" and "NOT put back" in report["message"]
    assert actions(report) == {f"Rule/{EDITED}.md": "edit-set-aside"}
    assert store.get_rule("install-with-pnpm")["title"] == "Pending title"
    waiting = store.state_dir / "repair" / "test" / repair.EDITS_FOLDER / "Rule" / f"{EDITED}.md"
    assert b"A third." in waiting.read_bytes()


def test_a_repeated_section_needs_a_person(store):
    note = store.vault / "Rule" / "install-with-pnpm.md"
    note.write_bytes(note.read_bytes() + b"\n## why\n\nA second why.\n")
    before = note_hashes(store.vault)
    report = repair.repair(store)
    assert report["status"] == "needs-a-person" and "repeats a section heading" in report["message"]
    assert note_hashes(store.vault) == before


def test_the_command_reports_and_sets_its_exit_code(store, capsys):
    vault = str(store.vault)
    store.stats()
    assert main(["--vault", vault, "repair"]) == 0
    assert capsys.readouterr().out.startswith("healthy:")

    shutil.rmtree(store.state_dir / vaultfiles.LAST_GOOD)
    harness.leave_unsaved_write(store.vault, SET_TITLE)
    raise_severity(store)
    assert main(["--vault", vault, "repair", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "blocked"
    assert main(["--vault", vault, "repair", "--discard-unsaved"]) == 0
    assert "repaired:" in capsys.readouterr().out


# --- the save that another opener interrupts ---------------------------------


class FlakyConnection:
    """Stands for a store whose checkpoint is broken by another opener a number of times."""

    def __init__(self, failures: int, message: str = "io error: rename source not found: C:\\somewhere\\vault") -> None:
        self.failures = failures
        self.message = message
        self.calls = 0

    def flush(self) -> None:
        self.calls += 1
        if self.calls <= self.failures:
            raise relate.OperationalError(self.message)


def test_a_broken_save_is_tried_again_and_leaves_a_trace(store, monkeypatch):
    monkeypatch.setattr("lastro.store.time.sleep", lambda seconds: None)
    connection = FlakyConnection(failures=2)
    store._flush(connection)
    assert connection.calls == 3
    events = vaultfiles.recent_events(store.state_dir)
    assert [(event["kind"], event["detail"]) for event in events] == [("checkpoint-interrupted", "io error: rename source not found")]


def test_a_save_that_keeps_breaking_says_who_to_blame(store, monkeypatch):
    monkeypatch.setattr("lastro.store.time.sleep", lambda seconds: None)
    connection = FlakyConnection(failures=99, message="io error: Access is denied. (os error 5)")
    with pytest.raises(VaultBusy, match="only opener"):
        store._flush(connection)
    assert connection.calls == FLUSH_ATTEMPTS
    assert vaultfiles.recent_events(store.state_dir)[0]["detail"] == "os error 5"


def test_other_save_errors_are_not_retried(store):
    connection = FlakyConnection(failures=99, message="storage error: markdown vault body: Rule/x: body section 'why' appears twice")
    with pytest.raises(relate.Error):
        store._flush(connection)
    assert connection.calls == 1 and vaultfiles.recent_events(store.state_dir) == []
    assert isinstance(store._explain(relate.OperationalError(connection.message)), VaultError)
