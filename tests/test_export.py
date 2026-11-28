"""index.json and the text block a hook injects. The hook itself is tested in test_hook.py."""

from __future__ import annotations

from lastro.export import CONTEXT_LIMIT, build_index, dump_index, one_line, read_index, render_context, write_index
from lastro.select import from_index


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
