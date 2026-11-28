"""grep against the graph, and exploring a copy with Relate's own tools."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import CORPUS, REPO, TODAY, note_hashes
from lastro import compare, explore
from lastro.demo import copy_vault
from lastro.store import RELATE_ENV, Store


@pytest.fixture
def corpus(tmp_path: Path) -> Store:
    copy_vault(CORPUS, tmp_path / "vault")
    return Store(tmp_path / "vault", today=lambda: TODAY)


def test_the_flat_file_holds_every_rule_ever_accepted_and_nothing_about_which_holds(corpus):
    text, sections = compare.flat_memory(corpus)
    assert len(sections) == 32 and text.startswith("# Memory\n\n## ")
    old = sections["every-session-adds-its-own-set-of-tool-servers"]
    assert old.startswith("## ") and "**Why:**" in old
    for word in ("superseded", "under_review", "status:", "[[", "SUPERSEDES"):
        assert word not in text


def test_ten_questions_get_the_same_answers_every_time(corpus):
    first, second = compare.run(corpus), compare.run(corpus)
    assert compare.digest(first) == compare.digest(second)
    assert [q["number"] for q in first["questions"]] == list(range(1, 11))
    by_number = {q["number"]: q for q in first["questions"]}
    # What a flat file cannot say: which rules were replaced, and which contradict each other.
    assert len(by_number[5]["graph"]["answer"]) == 4 and by_number[5]["grep"]["found"] == []
    assert by_number[7]["graph"]["answer"] == ["save-the-work-to-the-cloud-at-session-end", "work-frames-stay-off-the-cloud-drive"]
    assert by_number[7]["grep"]["found"] == []
    # What it can say: a question about a topic.
    assert by_number[1]["grep"]["missed"] == []
    # grep cannot tell the rule that holds from the one it replaced.
    assert by_number[6]["grep"]["stale_among_extra"] == ["every-session-adds-its-own-set-of-tool-servers"]
    totals = first["totals"]
    assert totals["of_those_grep_found"] < totals["rules_the_graph_named"]
    assert "sha256 of this result: " + compare.digest(first) in compare.table(first)


def test_the_committed_comparison_is_what_the_code_produces(corpus):
    result = compare.run(corpus)
    text, _ = compare.flat_memory(corpus)
    assert (REPO / "eval" / "results" / "compare.json").read_bytes() == compare.dump(result)
    assert (REPO / "eval" / "baselines" / "flat-memory.md").read_bytes() == text.encode("utf-8")


def test_the_command_prints_the_table_and_the_same_hash_twice(tmp_path):
    copy_vault(CORPUS, tmp_path / "vault")
    hashes = []
    for _ in range(2):
        done = subprocess.run(
            [sys.executable, "-m", "lastro", "--vault", str(tmp_path / "vault"), "compare"],
            capture_output=True, text=True, encoding="utf-8", timeout=180,
        )
        assert done.returncode == 0, done.stderr
        assert "Which rules stopped holding because a newer one replaced them?" in done.stdout
        hashes.append(done.stdout.strip().splitlines()[-1])
    assert hashes[0] == hashes[1] and hashes[0].startswith("sha256 of this result: ")


def test_explore_copies_the_vault_and_opens_nothing(tmp_path):
    before = note_hashes(CORPUS)
    # A clone where someone already ran a command on vault/ has Relate's working files there.
    engine_files = sorted(path.name for path in (CORPUS / ".relate").glob("*")) if (CORPUS / ".relate").exists() else None
    copy = explore.prepare(CORPUS, tmp_path / "copy")
    assert note_hashes(copy) == before == note_hashes(CORPUS)
    assert not (copy / ".relate").exists()
    now = sorted(path.name for path in (CORPUS / ".relate").glob("*")) if (CORPUS / ".relate").exists() else None
    assert now == engine_files
    how = explore.commands(copy)
    for shell in ("bash", "powershell"):
        assert "relate -d" in how[shell] and str(copy.name) in how[shell]
        for name, value in RELATE_ENV.items():
            assert name in how[shell] and value in how[shell]
    with pytest.raises(FileExistsError):
        explore.prepare(CORPUS, tmp_path / "copy")
    with pytest.raises(FileNotFoundError):
        explore.prepare(tmp_path / "nothing-here")


def test_the_explore_command_says_how_to_open_the_copy(tmp_path):
    done = subprocess.run(
        [sys.executable, "-m", "lastro", "--vault", str(CORPUS), "explore", "--to", str(tmp_path / "copy"), "--json"],
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert done.returncode == 0, done.stderr
    said = json.loads(done.stdout)
    assert Path(said["copy"]) == tmp_path / "copy" and (tmp_path / "copy" / "ontology.yaml").is_file()
    assert "RELATE_SNAPSHOT_FORMAT=markdown" in said["bash"]
    shutil.rmtree(tmp_path / "copy")
