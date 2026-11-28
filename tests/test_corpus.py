"""The vault the project ships with: it opens healthy, its seed script rebuilds it and its anchors bite."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import CORPUS, REPO, STARTER, TODAY, note_hashes
from lastro import anchors, doctor
from lastro.demo import copy_vault
from lastro.export import CONTEXT_LIMIT, read_index, render_context
from lastro.select import from_index
from lastro.store import Store

SHIPPED = {"active": 27, "superseded": 4, "under_review": 1}
MACHINE = "sandbox/workstation/machine.json"
WRITTEN_FOR_16_GB = ["check-free-memory-before-a-render", "two-agent-tabs-per-browser"]
LONG_DASHES = (chr(0x2014), chr(0x2013))  # em dash and en dash

# What an agent is about to do, and one rule that has to reach it.
SITUATIONS = [
    ({"tool": "file-sync", "task_kind": "sync"}, "never-sync-in-mirror-mode"),
    ({"project": "video-channel", "task_kind": "render"}, "check-free-memory-before-a-render"),
    ({"tool": "social-network", "task_kind": "reply"}, "see-whether-the-account-already-answered"),
    ({"tool": "git", "task_kind": "push"}, "code-host-calls-go-in-one-batch"),
    ({"task_kind": "cleanup"}, "see-which-process-uses-a-folder-before-removing-it"),
]


@pytest.fixture
def corpus_workspace(tmp_path: Path) -> Path:
    """A copy of the shipped vault and the example workstation, in a folder of its own."""
    copy_vault(CORPUS, tmp_path / "vault")
    shutil.copytree(REPO / "sandbox", tmp_path / "sandbox")
    return tmp_path


@pytest.fixture
def corpus(corpus_workspace: Path) -> Store:
    return Store(corpus_workspace / "vault", today=lambda: TODAY)


def test_both_vaults_declare_the_same_ontology():
    assert (CORPUS / "ontology.yaml").read_bytes() == (STARTER / "ontology.yaml").read_bytes()


def test_the_corpus_opens_healthy_with_everything_in_it(corpus):
    counts = corpus.stats()
    assert counts["nodes"] == {"Anchor": 6, "Family": 10, "Incident": 27, "Project": 1, "Rule": 32, "TaskKind": 18, "Tool": 10}
    assert counts["rules_by_status"] == SHIPPED
    assert counts["relationships"]["SUPERSEDES"] == 4
    assert counts["relationships"]["CONFLICTS_WITH"] == 2
    health = doctor.diagnose(corpus)
    assert health["healthy"] and health["findings"] == []


def test_opening_the_corpus_changes_no_note(corpus, corpus_workspace):
    corpus.sync()
    assert note_hashes(corpus_workspace / "vault") == note_hashes(CORPUS)


@pytest.mark.slow  # about a hundred writes, each one opening and closing the store
def test_the_corpus_is_what_its_seed_script_writes(tmp_path):
    vault = tmp_path / "vault"
    vault.mkdir()
    shutil.copy(CORPUS / "ontology.yaml", vault / "ontology.yaml")
    done = subprocess.run(
        [sys.executable, str(REPO / "tools" / "seed_corpus.py"), "--vault", str(vault)],
        capture_output=True, text=True, cwd=REPO, timeout=300,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert note_hashes(vault) == note_hashes(CORPUS)


def test_the_seed_script_refuses_a_vault_that_already_has_notes(corpus_workspace):
    done = subprocess.run(
        [sys.executable, str(REPO / "tools" / "seed_corpus.py"), "--vault", str(corpus_workspace / "vault")],
        capture_output=True, text=True, cwd=REPO, timeout=120,
    )
    assert done.returncode == 2 and "already holds notes" in done.stderr


def test_nothing_in_the_corpus_is_left_unused(corpus):
    counts = corpus.stats()["nodes"]
    links = corpus.links()

    def ends(kind: str, side: str) -> set[str]:
        return {link[side] for link in links if link["type"] == kind}

    assert len(ends("BORN_FROM", "to")) == counts["Incident"]
    assert len(ends("ANCHORED_ON", "to")) == counts["Anchor"]
    assert len(ends("IN_FAMILY", "to")) == counts["Family"]
    assert len(ends("IN_FAMILY", "from")) == counts["Rule"]


def test_a_replaced_rule_stays_reachable_and_out_of_force(corpus):
    chains = corpus.supersession_chain()
    assert len(chains) == 4
    assert all(chain["statuses"] == ["active", "superseded"] for chain in chains)
    replaced = {chain["chain"][-1] for chain in chains}
    in_force = {row["rule"] for row in corpus.rules_for()["in_force"]}
    assert len(in_force) == SHIPPED["active"] and not replaced & in_force


def test_a_situation_gets_a_few_rules_and_the_whole_vault_does_not_fit(corpus):
    corpus.sync()
    index = read_index(corpus.index_path)
    for situation, expected in SITUATIONS:
        in_force, under_review = from_index(index, today=TODAY, strict=True, **situation)
        block = render_context(in_force, under_review)
        slugs = [entry["slug"] for entry in in_force]
        assert expected in slugs, situation
        assert len(slugs) <= 6 and 0 < len(block) <= CONTEXT_LIMIT, situation

    # Asking without saying what the task is returns everything, and that is cut at the limit.
    everything, under_review = from_index(index, today=TODAY)
    block = render_context(everything, under_review)
    assert (len(everything), len(under_review)) == (SHIPPED["active"], SHIPPED["under_review"])
    assert len(block) <= CONTEXT_LIMIT and "more" in block.splitlines()[-1]


def test_every_anchor_holds_on_the_example_workstation(corpus, corpus_workspace):
    report = anchors.check(corpus, corpus_workspace)
    assert [entry["state"] for entry in report] == ["ok"] * 6
    assert all(entry["rules"] and not entry["demoted"] for entry in report)
    assert corpus.stats()["rules_by_status"] == SHIPPED


def test_a_machine_with_more_memory_sends_its_two_rules_to_review(corpus, corpus_workspace):
    sheet = corpus_workspace / MACHINE
    text = sheet.read_text(encoding="utf-8")
    assert '"memory_gb": 16' in text
    sheet.write_bytes(text.replace('"memory_gb": 16', '"memory_gb": 32').encode("utf-8"))

    broken = [entry for entry in anchors.check(corpus, corpus_workspace) if entry["state"] != "ok"]
    assert [entry["name"] for entry in broken] == ["the-workstation-has-16-gb"]
    assert broken[0]["demoted"] == WRITTEN_FOR_16_GB
    assert corpus.stats()["rules_by_status"] == {"active": 25, "superseded": 4, "under_review": 3}

    rendering = corpus.rules_for(project="video-channel", task_kind="render", strict=True)
    assert "check-free-memory-before-a-render" not in [row["rule"] for row in rendering["in_force"]]
    assert [row["rule"] for row in rendering["under_review"]] == ["check-free-memory-before-a-render"]
    assert "memory_gb" in rendering["under_review"][0]["review_reason"]


def test_the_notes_keep_the_conventions_of_the_corpus():
    """Dates of what happened carry only the year, and the text uses no long dash."""
    notes = [note for note in sorted(CORPUS.glob("*/*.md")) if note.name != "index.md"]
    assert len(notes) == 104
    for note in notes:
        text = note.read_text(encoding="utf-8")
        for line in re.findall(r"(?m)^(?:created_on|confirmed_on|happened_on): .*$", text):
            assert re.fullmatch(r'\w+: "\d{4}"', line), f"{note.name}: {line}"
        assert not any(dash in text for dash in LONG_DASHES), note.name
