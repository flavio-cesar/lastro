"""An agent, a person and a second process on one vault: a short run of the coexistence scripts.

The full run is `python tests/coexistence/run_cycles.py` (20 rounds) and
`python tests/coexistence/run_faults.py`. Their results are in docs/coexistence-test.md.
"""

from __future__ import annotations

import pytest

pytest.importorskip("mcp")

import run_cycles  # noqa: E402
import run_faults  # noqa: E402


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
