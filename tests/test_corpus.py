"""The vault the project ships with: it opens healthy, its seed script rebuilds it and its anchors bite."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import CORPUS, REPO, STARTER, TODAY, note_hashes
from lastro import anchors, doctor, hook, queries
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
    # The vault ships with its anchors already holding, so a check on a fresh clone changes no note.
    assert [entry["before"] for entry in report] == ["ok"] * 6
    assert note_hashes(corpus_workspace / "vault") == note_hashes(CORPUS)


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


def test_the_six_named_queries_answer_for_the_shipped_vault(corpus, corpus_workspace):
    assert queries.names() == ["anchor-drift", "in-force", "open-conflicts", "reoffending-families", "supersession-chain", "why"]

    # in-force: what holds here and now
    syncing = corpus.rules_for(tool="file-sync", task_kind="sync", strict=True)
    assert "never-sync-in-mirror-mode" in [row["rule"] for row in syncing["in_force"]]

    # why: the incident behind a rule
    reason = corpus.why("never-sync-in-mirror-mode")
    assert [incident["name"] for incident in reason["incidents"]] == ["mirror-sync-erased-what-only-the-destination-had"]
    assert reason["families"] == ["destructive-operations"]

    # supersession-chain: nothing is removed, only replaced
    chains = {tuple(chain["chain"]) for chain in corpus.supersession_chain()}
    assert ("heavy-tool-servers-run-as-one-instance-in-the-hub", "every-session-adds-its-own-set-of-tool-servers") in chains

    # open-conflicts: one pair can apply at once, the other is kept apart by its scope
    pairs = corpus.conflicts(include_settled=True)
    assert [(row["rule"], row["other"], row["open"], row["kept_apart_by"]) for row in pairs] == [
        ("music-sits-lower-in-long-videos", "music-stays-audible-in-short-videos", False, "kind of task"),
        ("save-the-work-to-the-cloud-at-session-end", "work-frames-stay-off-the-cloud-drive", True, None),
    ]
    assert [row["rule"] for row in corpus.conflicts()] == ["save-the-work-to-the-cloud-at-session-end"]

    # reoffending-families: where the same kind of mistake came back
    families = corpus.reoffending_families()
    assert [(row["family"], row["incidents"]) for row in families[:5]] == [
        ("machine-memory", 4), ("owner-conventions", 4), ("video-production", 4),
        ("destructive-operations", 3), ("external-actions", 3),
    ]
    assert len(families) == 9 and len(corpus.reoffending_families(1)) == 10
    assert families[0]["incident_names"] == sorted(families[0]["incident_names"])

    # anchor-drift: nothing drifted in the vault as shipped
    assert corpus.anchor_drift() == []
    sheet = corpus_workspace / MACHINE
    original = sheet.read_bytes()
    sheet.write_bytes(original.replace(b'"memory_gb": 16', b'"memory_gb": 32'))
    anchors.check(corpus, corpus_workspace)
    drift = corpus.anchor_drift()
    assert [(row["anchor"], row["state"], row["rule"], row["rule_status"]) for row in drift] == [
        ("the-workstation-has-16-gb", "broken", rule, "under_review") for rule in WRITTEN_FOR_16_GB
    ]
    # The file goes back, and the rules still wait for a person.
    sheet.write_bytes(original)
    anchors.check(corpus, corpus_workspace)
    assert [(row["state"], row["rule_status"]) for row in corpus.anchor_drift()] == [("ok", "under_review")] * 2


def test_named_queries_run_from_the_command_line_with_their_defaults(corpus_workspace):
    for name, expected in (("open-conflicts", "work-frames-stay-off-the-cloud-drive"), ("reoffending-families", "machine-memory"), ("anchor-drift", "(0 rows)")):
        done = subprocess.run(
            [sys.executable, "-m", "lastro", "--vault", str(corpus_workspace / "vault"), "query", name],
            capture_output=True, text=True, encoding="utf-8", timeout=120,
        )
        assert done.returncode == 0 and expected in done.stdout, done.stdout + done.stderr


def test_the_hook_hands_out_the_shipped_rules_at_the_right_moment(corpus, corpus_workspace, monkeypatch):
    corpus.sync()
    for name in ("LASTRO_INDEX", "LASTRO_PROJECT", "LASTRO_TODAY", "CLAUDE_PROJECT_DIR"):
        monkeypatch.delenv(name, raising=False)
    project = corpus_workspace / "sandbox" / "workstation"

    def says(session: str, **event) -> dict:
        reply = hook.respond("claude", "", {"session_id": session, "cwd": str(project), **event})
        return (reply or {}).get("hookSpecificOutput", {})

    def before(command: str) -> dict:
        return says(command, hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": command})

    def tags(reply: dict) -> list[str]:
        return [part.split("]")[0] for part in reply.get("additionalContext", "").split("[lastro:")[1:]]

    opening = says("start", hook_event_name="SessionStart", source="startup")
    text = opening["additionalContext"]
    assert len(text) <= CONTEXT_LIMIT
    # The rules that hold everywhere come in full. Every other rule is there by its title, most severe first.
    assert tags(opening) == ["answer-in-the-owners-language", "close-what-you-opened", "save-the-work-to-the-cloud-at-session-end"]
    assert "- Never sync in mirror mode" in text and "- One debug browser per project" in text
    assert "- No wildcard internal certificate on the reverse proxy (under review)" in text
    assert text.splitlines()[-1] == "(+8 more: ask the lastro rules_for tool)"

    assert before("ls -la") == {}
    assert tags(before("robocopy D:/project E:/copy /E")) == ["never-sync-in-mirror-mode"]
    assert tags(before("ffmpeg -i in.mp4 out.mp4")) == ["check-free-memory-before-a-render"]
    assert tags(before("rm -rf ./old-profile")) == ["see-which-process-uses-a-folder-before-removing-it", "measure-one-folder-at-a-time"]
    assert tags(before("git worktree add ../second")) == ["make-git-fail-fast-in-a-windowless-shell", "parallel-agents-work-in-separate-worktrees"]

    for command, rule in (
        ("robocopy D:/project E:/copy /MIR", "never-sync-in-mirror-mode"),
        ("rsync -a --delete src/ dst/", "never-sync-in-mirror-mode"),
        ("git ls-remote origin", "code-host-calls-go-in-one-batch"),
        ("adb shell cmd clipboard set-primary-clip text", "never-use-the-emulator-clipboard"),
    ):
        refused = before(command)
        assert refused.get("permissionDecision") == "deny", command
        assert refused["permissionDecisionReason"].startswith(f"[lastro:{rule}]") and "What to do instead:" in refused["permissionDecisionReason"]
