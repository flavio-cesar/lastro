"""index.json and the text block a hook injects."""

from __future__ import annotations

import json
import os
import subprocess
import sys

from conftest import REPO
from lastro.export import CONTEXT_LIMIT, build_index, dump_index, one_line, read_index, render_context, write_index
from lastro.select import from_index

HOOK = REPO / "sandbox" / "workstation" / ".claude" / "hooks" / "lastro_session_start.py"


def run_hook(project_dir, index_path=None, project=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LASTRO_", "CLAUDE_"))}
    if index_path is not None:
        env["LASTRO_INDEX"] = str(index_path)
    if project is not None:
        env["LASTRO_PROJECT"] = project
    event = {"hook_event_name": "SessionStart", "source": "startup", "session_id": "test", "cwd": str(project_dir)}
    done = subprocess.run(
        [sys.executable, "-I", str(HOOK)], input=json.dumps(event), capture_output=True, text=True, env=env, timeout=30
    )
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_the_index_lists_rules_in_force_with_scope_reason_and_tag(store):
    store.sync()
    index = read_index(store.index_path)
    slugs = [entry["slug"] for entry in index["rules"]]
    assert slugs == [
        "no-force-push-on-shared-branches",  # high severity first, then by name
        "rehearse-migrations-on-a-copy",
        "ask-before-cleaning-untracked-files",
        "install-with-pnpm",
    ]
    entry = index["rules"][0]
    assert entry["tag"] == "[lastro:no-force-push-on-shared-branches]"
    assert entry["tools"] == ["git"] and entry["task_kinds"] == ["push"] and entry["projects"] == []
    assert entry["why"].startswith("A force-push silently discards")
    assert entry["line"].startswith("- [lastro:no-force-push-on-shared-branches] Never force-push")


def test_the_index_is_stable_and_only_rewritten_when_it_changes(store, tmp_path):
    store.sync()
    first = store.index_path.read_bytes()
    stamp = store.index_path.stat().st_mtime_ns
    store.sync()
    assert store.index_path.read_bytes() == first
    assert store.index_path.stat().st_mtime_ns == stamp
    index = read_index(store.index_path)
    assert dump_index(index) == first
    assert write_index(tmp_path / "copy.json", index) is True
    assert write_index(tmp_path / "copy.json", index) is False


def test_one_line_keeps_the_first_paragraph_and_cuts_at_a_word():
    assert one_line("First paragraph\nstill first.\n\nSecond.") == "First paragraph still first."
    cut = one_line("word " * 100, 50)
    assert len(cut) <= 50 and cut.endswith("...") and "  " not in cut
    assert one_line(None) == ""


def test_the_injected_block_respects_the_limit(store):
    rows = [
        {"name": f"rule-{n:02d}", "status": "active" if n % 4 else "under_review", "title": f"Rule {n}", "rule": "Do the careful thing every single time. " * 3,
         "why": "It went wrong once.", "severity": "medium", "review_reason": "anchor changed" if n % 4 == 0 else None}
        for n in range(40)
    ]
    index = build_index(rows)
    active, review = from_index(index)
    block = render_context(active, review)
    assert len(block) <= CONTEXT_LIMIT
    last = block.splitlines()[-1]
    assert last.startswith("(+") and "more" in last
    assert block.splitlines()[-2].startswith("- ")  # no heading left dangling
    shown = sum(1 for line in block.splitlines() if line.startswith("- "))
    assert f"(+{40 - shown} more" in last


def test_rules_already_seen_in_a_session_are_not_repeated(store):
    store.sync()
    active, review = from_index(read_index(store.index_path), project="workstation")
    block = render_context(active, review, seen={"no-force-push-on-shared-branches"})
    assert "[lastro:no-force-push-on-shared-branches]" not in block
    assert "[lastro:install-with-pnpm]" in block
    assert render_context(active, review, seen={entry["slug"] for entry in active}) == ""


def test_the_session_start_hook_prints_the_same_block_as_the_library(store, workspace):
    store.sync()
    project_dir = workspace / "sandbox" / "workstation"
    out = run_hook(project_dir)  # finds .lastro/index.json two folders up
    payload = json.loads(out)
    assert payload["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    active, review = from_index(read_index(store.index_path), project="workstation")
    assert payload["hookSpecificOutput"]["additionalContext"] == render_context(active, review)
    assert "[lastro:install-with-pnpm]" in out and len(payload["hookSpecificOutput"]["additionalContext"]) <= CONTEXT_LIMIT


def test_the_hook_leaves_out_rules_of_other_projects(store, workspace):
    store.sync()
    out = run_hook(workspace / "sandbox" / "workstation", project="another-project")
    assert "[lastro:install-with-pnpm]" not in out
    assert "[lastro:rehearse-migrations-on-a-copy]" in out


def test_the_hook_is_silent_without_an_index(tmp_path):
    assert run_hook(tmp_path) == ""
    assert run_hook(tmp_path, index_path=tmp_path / "missing.json") == ""
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert run_hook(tmp_path, index_path=broken) == ""
