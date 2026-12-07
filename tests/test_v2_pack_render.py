"""The text of a reading pack: header filled, files marked, lines numbered."""

from __future__ import annotations

import pytest

from lastro.pack.render import PackFile, fill_header, header_values, render_pack, sources_in

CONTEXT = {"owner": "Ana", "owner_aliases": "Ana, a dona", "agents": "Claude Code, Codex", "notebooks": "work, global"}


def test_header_fills_every_placeholder_and_keeps_the_json_examples() -> None:
    header = fill_header(header_values("T1-claude-01", "T1", CONTEXT))
    assert "pack T1-claude-01, layer T1" in header
    assert "Owner (the person who decides): Ana." in header
    assert '{"kind":"claim","pack":"T1-claude-01"' in header
    assert '"source":"s-1"' in header  # the examples keep their braces
    assert "{owner}" not in header and "{pack_id}" not in header
    assert "only cards" not in header


def test_research_packs_ask_for_cards_only() -> None:
    assert "write only cards" in fill_header(header_values("T3-agy-01", "T3", CONTEXT))


def test_missing_values_are_refused() -> None:
    values = header_values("P", "T1", CONTEXT)
    values.pop("owner")
    with pytest.raises(ValueError, match="owner"):
        fill_header(values)


def test_files_are_numbered_and_parts_keep_original_lines() -> None:
    a = PackFile("s-aaaaaaaaaaaa", "work", "rules.md", "2026-12-06", "first\nsecond")
    b = PackFile("s-bbbbbbbbbbbb", "work", "big.md", "unknown", "x\ny\nz", first_line=301, part=(2, 3))
    text = render_pack("HEADER", [a, b])
    assert "=== FILE s-aaaaaaaaaaaa | work | rules.md | 2026-12-06 | lines 2 ===\n0001| first\n0002| second\n=== END FILE s-aaaaaaaaaaaa ===" in text
    assert "=== FILE s-bbbbbbbbbbbb | work | big.md | unknown | part 2 of 3 | lines 301-303 ===\n0301| x" in text
    assert text.startswith("HEADER\n\n") and text.endswith("\n")
    assert sources_in(text) == ["s-aaaaaaaaaaaa", "s-bbbbbbbbbbbb"]


def test_a_file_cannot_enter_a_pack_twice() -> None:
    a = PackFile("s-aaaaaaaaaaaa", "work", "rules.md", "unknown", "x")
    with pytest.raises(ValueError, match="twice"):
        render_pack("H", [a, a])
