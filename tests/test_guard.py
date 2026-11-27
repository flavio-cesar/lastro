"""Names and text that would leave the vault stuck must never reach it."""

from __future__ import annotations

import pytest

from lastro import guard
from lastro.guard import GuardError
from lastro.model import RuleDraft


@pytest.mark.parametrize("name", ["ok", "no-force-push", "a1", "x" * 80, "rule-2026-11"])
def test_good_names_pass(name):
    assert guard.check_name(name) == name


@pytest.mark.parametrize(
    "name",
    ["x", "Upper-Case", "with space", "ação", "a/b", "a.b", "-lead", "trail-", "x" * 81, "con", "nul", "com1", "lpt9", "index", "log", "", None, 7],
)
def test_bad_names_are_refused(name):
    with pytest.raises(GuardError):
        guard.check_name(name)


def test_slugify_makes_safe_names_or_nothing():
    assert guard.slugify("Não apagar a pasta de Dados!") == "nao-apagar-a-pasta-de-dados"
    assert guard.slugify("  Run the tests  ") == "run-the-tests"
    assert guard.slugify("?") == ""
    assert guard.slugify("CON") == ""
    assert len(guard.slugify("word " * 40)) <= 80


@pytest.mark.parametrize(
    "line",
    ["## why", "## Why", "## WHY now", "## how_to_apply", "## what_happened", "## rule"],
)
def test_section_headings_inside_text_are_defused(line):
    cleaned = guard.clean_text(f"Before.\n\n{line}\nAfter.")
    assert f"\n#{line}\n" in cleaned
    assert f"\n{line}\n" not in cleaned


def test_other_text_is_left_alone():
    text = "Steps:\n- one\n\n## Background\n### why\n```\ngit push\n```"
    assert guard.clean_text(text) == text
    assert guard.clean_text("  padded\r\nlines\r  ") == "padded\nlines"
    assert guard.clean_text(None) == ""


def test_delivered_text_cannot_come_back_as_a_new_rule():
    with pytest.raises(GuardError, match="already delivered"):
        guard.refuse_echo("fine", "- [lastro:some-rule] Never do the thing.")


def test_a_name_that_differs_only_in_case_is_refused(store):
    # A person created this note by hand, with capitals in the file name.
    (store.vault / "Rule" / "Keep-Backups.md").write_bytes(b"Keep three backups.\n")
    with pytest.raises(GuardError, match="already exists"):
        store.draft_rule(RuleDraft(name="keep-backups", title="Keep backups", rule="Keep backups."))
    assert store.stats()["nodes"]["Rule"] == 6  # the vault still opens, nothing was added


def test_text_with_a_section_heading_does_not_poison_the_vault(store):
    store.draft_rule(
        RuleDraft(
            name="poison-attempt",
            title="Poison attempt",
            rule="Do the thing.",
            why="First.\n\n## why\nA second heading with the section name.",
            how_to_apply="## what_happened\nNot a section.",
        )
    )
    saved = store.get_rule("poison-attempt")
    assert saved["why"] == "First.\n\n### why\nA second heading with the section name."
    assert saved["how_to_apply"] == "### what_happened\nNot a section."
    assert store.stats()["nodes"]["Rule"] == 6
