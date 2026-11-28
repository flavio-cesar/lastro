"""The importer turns Claude Code memory notes into drafts, and into nothing more than drafts."""

from __future__ import annotations

import shutil
import subprocess
import sys

import pytest

from conftest import REPO, note_hashes
from lastro.guard import GuardError
from lastro.importers import claude_memory
from lastro.model import RuleDraft

SAMPLES = REPO / "tests" / "fixtures" / "claude-memory"
IMPORTED = ["ask-before-force-push", "close-preview-servers", "keep-two-agent-tabs", "reply-in-the-owners-language"]


def test_a_note_is_split_into_rule_reason_and_how():
    parsed = claude_memory.parse(SAMPLES / "feedback-close-preview-servers.md")
    assert parsed.kind == "feedback" and parsed.name == "close-preview-servers"
    assert parsed.title == "Close preview servers as soon as the check is done"
    assert parsed.rule.startswith("Stop every preview server") and "**" not in parsed.rule
    assert parsed.why.startswith("Three idle preview servers")
    assert parsed.how_to_apply.startswith("When a check needed a server")


def test_the_older_layout_and_portuguese_markers_are_read_too():
    parsed = claude_memory.parse(SAMPLES / "feedback-reply-in-the-owners-language.md")
    assert parsed.kind == "feedback"
    assert parsed.rule.startswith("Responda sempre no idioma")
    assert parsed.why.startswith("O dono reclamou") and parsed.how_to_apply.startswith("Antes de enviar")


def test_links_between_notes_become_plain_text():
    parsed = claude_memory.parse(SAMPLES / "feedback-ask-before-force-push.md")
    assert "[[" not in parsed.rule and "the note about servers" in parsed.rule


def test_every_feedback_note_becomes_a_draft_and_nothing_else_does(store):
    before = sorted(row["rule"] for row in store.rules_for()["in_force"])
    report = claude_memory.run(store, SAMPLES).as_dict()

    assert sorted(entry["name"] for entry in report["imported"]) == IMPORTED
    assert sorted(entry["file"] for entry in report["skipped"]) == ["project-release-freeze.md", "reference-ci-dashboard.md"]
    assert all("not feedback" in entry["reason"] for entry in report["skipped"])
    assert report["needs_why"] == ["keep-two-agent-tabs"]

    for name in IMPORTED:
        rule = store.get_rule(name)
        assert rule["status"] == "draft" and rule["origin"] == "importer"
        assert rule["source"].startswith("claude-memory/feedback-")
    assert store.get_rule("keep-two-agent-tabs")["needs_why"] == "yes"
    assert "needs_why" not in store.get_rule("close-preview-servers")
    # Nothing an importer writes is in force.
    assert sorted(row["rule"] for row in store.rules_for()["in_force"]) == before

    queue = store.review_queue()["drafts"]
    assert sorted(row["rule"] for row in queue) == IMPORTED
    assert [row["rule"] for row in queue if row["needs_why"]] == ["keep-two-agent-tabs"]


def test_importing_twice_adds_nothing(store):
    claude_memory.run(store, SAMPLES)
    again = claude_memory.run(store, SAMPLES).as_dict()
    assert again["imported"] == []
    assert sum("already in the vault" in entry["reason"] for entry in again["skipped"]) == len(IMPORTED)
    assert store.stats()["rules_by_status"]["draft"] == len(IMPORTED)


def test_a_dry_run_writes_nothing(store):
    before = note_hashes(store.vault)
    report = claude_memory.run(None, SAMPLES, dry_run=True).as_dict()
    assert sorted(entry["name"] for entry in report["imported"]) == IMPORTED
    assert note_hashes(store.vault) == before


def test_the_source_folder_is_only_read(store, tmp_path):
    folder = tmp_path / "memory"
    shutil.copytree(SAMPLES, folder)
    before = note_hashes(folder)
    claude_memory.run(store, folder)
    assert note_hashes(folder) == before


def test_text_lastro_already_delivered_is_not_imported_again(store, tmp_path):
    folder = tmp_path / "memory"
    folder.mkdir()
    (folder / "feedback-echo.md").write_bytes(
        b"---\nname: feedback-echo\nmetadata:\n  type: feedback\n---\n\n"
        b"- [lastro:no-force-push-on-shared-branches] Never force-push to a branch other people pull from.\n"
    )
    report = claude_memory.run(store, folder).as_dict()
    assert report["imported"] == [] and "already delivered" in report["skipped"][0]["reason"]


def test_hidden_characters_and_credentials_never_reach_the_vault(store):
    zero_width = chr(0x200B)
    with pytest.raises(GuardError, match="invisible character"):
        store.draft_rule(RuleDraft(name="hidden", title="Hidden", rule=f"Always run the{zero_width} tests."))
    fake_key = "sk-" + "a1B2" * 8
    with pytest.raises(GuardError, match="credential"):
        store.draft_rule(RuleDraft(name="leaky", title="Leaky", rule="Use the key.", why=f"The key is {fake_key}."))
    assert store.stats()["nodes"]["Rule"] == 5


def test_the_command_line_imports_and_shows_the_queue(workspace):
    vault = workspace / "vault"
    done = subprocess.run(
        [sys.executable, "-m", "lastro", "--vault", str(vault), "import", str(SAMPLES)],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "imported as drafts: 4" in done.stdout and "marked needs_why" in done.stdout
    queue = subprocess.run(
        [sys.executable, "-m", "lastro", "--vault", str(vault), "queue"],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert queue.returncode == 0 and "Drafts to read (4)" in queue.stdout and "no reason given" in queue.stdout
