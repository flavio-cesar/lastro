"""An agent, a person and a second process on one vault: a short run of the coexistence scripts.

The full run is `python tests/coexistence/run_cycles.py` (20 rounds) and
`python tests/coexistence/run_faults.py`. Their results are in docs/coexistence-test.md.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("mcp")

import harness  # noqa: E402
import obsidian_session  # noqa: E402
import run_cycles  # noqa: E402
import run_faults  # noqa: E402


def edit_the_way_the_session_asks(vault) -> None:
    """The five edits of obsidian_session.EDITS plus the optional sixth, made by a script."""
    rule = vault / "Rule"
    harness.edit_note(rule / "ask-before-cleaning-untracked-files.md", lambda t: t.replace("severity: medium", "severity: high"))
    harness.edit_note(rule / "rehearse-migrations-on-a-copy.md", lambda t: re.sub(r"(?m)^title: (.*)$", r"title: \1 first", t))
    harness.edit_note(rule / "install-with-npm.md", lambda t: t.replace("status: superseded", "status: archived"))
    harness.edit_note(rule / "no-force-push-on-shared-branches.md", lambda t: t.replace("\ntitle:", "\nvalid_until: 2027-06-30\ntitle:", 1))
    harness.edit_note(rule / "install-with-pnpm.md", lambda t: t.replace("\ntitle:", "\nreviewed: true\ntitle:", 1))
    harness.edit_note(vault / "Anchor" / "workstation-package-manager.md", lambda t: re.sub(r"(?m)^title: .*$", "title: Which package manager", t))
    (vault / ".obsidian").mkdir()
    (vault / ".obsidian" / "app.json").write_text("{}", encoding="utf-8")
    (vault / ".obsidian" / "workspace.json").write_text('{"main": {}}', encoding="utf-8")


def test_the_obsidian_session_checker_accepts_a_vault_that_survived(tmp_path):
    folder = obsidian_session.prepare(tmp_path / "session")
    edit_the_way_the_session_asks(folder / "vault")
    report = obsidian_session.verify(folder)
    assert report["ok"], [entry for entry in report["checks"] if not entry["passed"]]
    assert len(report["checks"]) >= 14 and len(report["changed_properties"]) == 6
    assert "Rule/install-with-pnpm.reviewed" in report["changed_properties"]


def test_the_obsidian_session_checker_notices_a_lost_relationship(tmp_path):
    folder = obsidian_session.prepare(tmp_path / "session")
    edit_the_way_the_session_asks(folder / "vault")
    harness.edit_note(
        folder / "vault" / "Rule" / "install-with-pnpm.md",
        lambda t: t.replace('BORN_FROM:\n  - "[[Incident/two-lockfiles-broke-the-build]]"\n', ""),
    )
    report = obsidian_session.verify(folder)
    failed = [entry["check"] for entry in report["checks"] if not entry["passed"]]
    assert not report["ok"] and failed == ["every relationship is still there"]


@pytest.mark.slow
def test_five_rounds_of_agent_person_and_checker():
    quiet: list[str] = []
    report = run_cycles.run(cycles=5, say=quiet.append)
    assert report["ok"], (report["problems"], [r for r in report["rounds"] if not r["passed"]])
    assert report["passed"] == 5 and report["rules"] == 10
    # Round 4 changed the project under an anchor: the rule behind it is under review, not active.
    assert report["rules_by_status"] == {"active": 8, "superseded": 1, "under_review": 1}


@pytest.mark.slow
def test_an_edit_during_an_unsaved_write_is_repaired():
    result = run_faults.edit_during_unsaved_write()
    assert result["passed"], result


@pytest.mark.slow
def test_windows_line_endings_during_an_unsaved_write_are_repaired():
    result = run_faults.crlf_note()
    assert result["passed"], result


@pytest.mark.slow
def test_a_second_opener_during_a_save_loses_nothing():
    result = run_faults.second_opener_during_checkpoint()
    if not result["provoked"]:
        pytest.skip("the second opener never landed inside a checkpoint on this machine")
    assert result["passed"], result
