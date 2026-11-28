"""The doctor: what it reads in the files, in the engine's bookkeeping and from opening the store."""

from __future__ import annotations

import json

import harness
from conftest import note_hashes
from lastro import doctor, vaultfiles
from lastro.cli import main
from lastro.model import TEXT_PROPERTIES

SET_TITLE = "MATCH (r:Rule {name: 'install-with-pnpm'}) SET r.title = 'Pending title'"


def found(report: dict) -> set[tuple[str, str, str]]:
    return {(finding["level"], finding["code"], finding["note"]) for finding in report["findings"]}


def codes(report: dict) -> list[str]:
    return sorted(finding["code"] for finding in report["findings"])


def test_the_example_vault_is_healthy(store):
    report = doctor.diagnose(store)
    assert report["healthy"] and report["opened"] and report["findings"] == []
    assert report["notes_on_disk"] == {"Anchor": 1, "Family": 2, "Incident": 3, "Project": 1, "Rule": 5, "TaskKind": 4, "Tool": 1}
    assert report["counts"]["nodes"]["Rule"] == 5


def test_text_properties_mirror_the_ontology(store):
    store.stats()
    ontology = json.loads((store.vault / ".relate" / "schema" / "ontology.json").read_text(encoding="utf-8"))
    declared = {
        label: {name for name, spec in node["properties"].items() if spec["type"] == "STRING"}
        for label, node in ontology["nodes"].items()
    }
    assert declared == {label: set(names) for label, names in TEXT_PROPERTIES.items()}


def test_what_the_notes_alone_reveal(store):
    vault = store.vault
    harness.edit_note(
        vault / "Rule" / "install-with-pnpm.md",
        lambda text: text.replace("enforce: none", "enforce: true")
        .replace("status: active", "status: approved")
        .replace('  - "[[Project/workstation]]"', '  - "[[Project/workstaton]]"\n  - "[[Rule/install-with-npm]]"')
        + "\n## why\n\nA second why.\n",
    )
    harness.edit_note(vault / "Tool" / "git.md", lambda text: text.replace("name: git", "name: Git"))
    harness.edit_note(vault / "Rule" / "rehearse-migrations-on-a-copy.md", lambda text: text, crlf=True)
    (vault / "Rule" / "Untitled.md").write_bytes(b"\xef\xbb\xbfA rule nobody named.\n")
    (vault / "loose.md").write_bytes(b"A loose note.\n")
    (vault / "Ideas").mkdir()
    (vault / "Ideas" / "one.md").write_bytes(b"An idea.\n")
    (vault / ".obsidian").mkdir()
    (vault / ".obsidian" / "app.json").write_text("{}", encoding="utf-8")
    before = note_hashes(vault)

    report = doctor.diagnose(store, open_vault=False)

    assert not report["healthy"] and report["opened"] is None
    expected = {
        ("error", "not-text", "Rule/install-with-pnpm.md"),
        ("error", "repeated-section", "Rule/install-with-pnpm.md"),
        ("warning", "unknown-value", "Rule/install-with-pnpm.md"),
        ("warning", "dangling-link", "Rule/install-with-pnpm.md"),
        ("warning", "unexpected-link", "Rule/install-with-pnpm.md"),
        ("error", "name-mismatch", "Tool/git.md"),
        ("warning", "crlf", "Rule/rehearse-migrations-on-a-copy.md"),
        ("error", "bad-name", "Rule/Untitled.md"),
        ("warning", "byte-order-mark", "Rule/Untitled.md"),
        ("warning", "stray-note", "loose.md"),
        ("warning", "unknown-folder", "Ideas"),
    }
    assert expected <= found(report), expected - found(report)
    assert not any(finding["note"].startswith(".obsidian") for finding in report["findings"])
    # Every finding says what to do about it, except the purely informative ones.
    assert all(finding["fix"] for finding in report["findings"] if finding["level"] != "info")
    assert note_hashes(vault) == before


def test_an_unsaved_write_alone_is_a_warning_and_opening_settles_it(store):
    store.stats()
    harness.leave_unsaved_write(store.vault, SET_TITLE)
    before = note_hashes(store.vault)

    looked = doctor.diagnose(store, open_vault=False)
    assert codes(looked) == ["unsaved-writes"] and looked["healthy"]
    assert note_hashes(store.vault) == before and vaultfiles.pending_writes(store.vault)

    opened = doctor.diagnose(store)
    assert opened["findings"] == [] and opened["opened"]
    assert not vaultfiles.pending_writes(store.vault)
    assert store.get_rule("install-with-pnpm")["title"] == "Pending title"


def test_an_unsaved_write_plus_an_edit_is_reported_as_blocked(store):
    store.stats()
    harness.leave_unsaved_write(store.vault, SET_TITLE)
    harness.edit_note(
        store.vault / "Rule" / "ask-before-cleaning-untracked-files.md",
        lambda text: text.replace("severity: medium", "severity: high"),
    )
    report = doctor.diagnose(store)
    assert not report["healthy"] and report["opened"] is False
    assert codes(report) == ["blocked", "does-not-open"]
    blocked = next(finding for finding in report["findings"] if finding["code"] == "blocked")
    assert "Rule/ask-before-cleaning-untracked-files.md (modified)" in blocked["message"]
    assert "lastro repair" in blocked["fix"]


def test_edits_made_by_hand_are_listed_until_the_store_absorbs_them(store):
    store.stats()
    harness.edit_note(
        store.vault / "Rule" / "ask-before-cleaning-untracked-files.md",
        lambda text: text.replace("severity: medium", "severity: high"),
    )
    (store.vault / "Rule" / "label-your-branches.md").write_bytes(b"Name the branch after the ticket.\n")
    looked = doctor.diagnose(store, open_vault=False)
    assert codes(looked) == ["edited-by-hand"] and looked["healthy"]
    message = looked["findings"][0]["message"]
    assert "ask-before-cleaning-untracked-files.md (modified)" in message and "label-your-branches.md (new)" in message
    assert doctor.diagnose(store)["findings"] == []


def test_a_second_opener_leaves_a_trace_the_doctor_reports(store):
    store.stats()
    vaultfiles.record_event(store.state_dir, "checkpoint-interrupted", "os error 5")
    report = doctor.diagnose(store)
    assert report["healthy"] and codes(report) == ["second-opener"]
    assert "1 time(s)" in report["findings"][0]["message"]


def test_the_command_exits_with_one_when_the_vault_has_an_error(store, capsys):
    vault = str(store.vault)
    assert main(["--vault", vault, "doctor"]) == 0
    assert "Nothing to report." in capsys.readouterr().out

    (store.vault / "Rule" / "Untitled.md").write_bytes(b"A rule nobody named.\n")
    assert main(["--vault", vault, "doctor", "--no-open", "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert [finding["code"] for finding in report["findings"]] == ["bad-name", "edited-by-hand"]
