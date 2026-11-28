"""Three ways a shared vault breaks, provoked on purpose.

For each one: provoke it on a copy of the example vault, ask `lastro doctor`
what it sees, run `lastro repair`, and check that the vault opens with every
note it had.

1. a note is edited while a write is still unsaved (the writer crashed);
2. a second program opens the vault while Lastro is saving (relate-db 1.4.0
   breaks the writer's checkpoint when that happens);
3. a note comes back with Windows line endings while a write is still unsaved
   (what `git checkout` does with core.autocrlf=true).

    python tests/coexistence/run_faults.py
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Callable

import harness
from lastro import doctor, repair, vaultfiles
from lastro.model import RuleDraft
from lastro.store import Store, VaultError

SET_TITLE = "MATCH (r:Rule {name: 'install-with-pnpm'}) SET r.title = 'Install with pnpm only'"


def _codes(report: dict[str, Any], level: str) -> list[str]:
    return sorted({finding["code"] for finding in report["findings"] if finding["level"] == level})


def _total(vault: Path) -> int:
    return sum(vaultfiles.count_notes(vault).values())


def _opens(store: Store) -> bool:
    try:
        store.stats()
        return True
    except VaultError:
        return False


def edit_during_unsaved_write() -> dict[str, Any]:
    workspace = harness.make_workspace()
    try:
        vault = workspace / "vault"
        store = Store(vault)
        store.stats()
        notes = _total(vault)
        harness.leave_unsaved_write(vault, SET_TITLE)
        harness.edit_note(
            vault / "Rule" / "ask-before-cleaning-untracked-files.md",
            lambda text: text.replace("severity: medium", "severity: high"),
        )
        stuck = not _opens(store)
        seen = doctor.diagnose(store, open_vault=False)
        fixed = repair.repair(store)
        title = store.get_rule("install-with-pnpm")["title"]
        severity = store.get_rule("ask-before-cleaning-untracked-files")["severity"]
        after = doctor.diagnose(store)
        return {
            "fault": "a note edited while a write was unsaved",
            "provoked": stuck,
            "doctor_errors": _codes(seen, "error"),
            "repair": fixed["status"],
            "actions": [f"{action['action']} {action['note']}" for action in fixed["actions"]],
            "notes_before": notes,
            "notes_expected": notes,
            "notes_after": _total(vault),
            "unsaved_write_applied": title == "Install with pnpm only",
            "edit_kept": severity == "high",
            "passed": (
                stuck
                and "blocked" in _codes(seen, "error")
                and fixed["status"] == "repaired"
                and _total(vault) == notes
                and title == "Install with pnpm only"
                and severity == "high"
                and after["healthy"]
                and after["opened"]
            ),
        }
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


def second_opener_during_checkpoint(attempts: int = 5) -> dict[str, Any]:
    """The race needs the other program to open inside a short window, so it gets a few tries."""
    last: dict[str, Any] = {}
    for attempt in range(1, attempts + 1):
        workspace = harness.make_workspace()
        try:
            vault = workspace / "vault"
            store = Store(vault)
            store.stats()
            notes = _total(vault)
            reader = harness.start_waiting_reader(vault, 30)
            error = ""
            try:
                store.draft_rule(RuleDraft(name="tag-releases", title="Tag releases", rule="Tag every release commit."))
            except VaultError as exc:
                error = str(exc)
            verdict = harness.finish_reader(reader)
            interrupted = any(
                event["kind"] == "checkpoint-interrupted" for event in vaultfiles.recent_events(store.state_dir)
            )
            seen = doctor.diagnose(store)
            fixed = repair.repair(store)
            saved = (vault / "Rule" / "tag-releases.md").is_file()
            last = {
                "fault": "a second program opened the vault during a save",
                "provoked": interrupted,
                "attempt": attempt,
                "second_opener": verdict,
                "writer_error": error,
                "doctor_warnings": _codes(seen, "warning"),
                "repair": fixed["status"],
                "notes_before": notes,
                "notes_expected": notes + 1,  # the draft being saved when the other program came in
                "notes_after": _total(vault),
                "write_saved": saved,
                "passed": (
                    interrupted
                    and not error
                    and "second-opener" in _codes(seen, "warning")
                    and seen["healthy"]
                    and fixed["status"] == "healthy"
                    and saved
                    and _total(vault) == notes + 1
                ),
            }
            if interrupted:
                return last
        finally:
            shutil.rmtree(workspace, ignore_errors=True)
    return last


def crlf_note() -> dict[str, Any]:
    workspace = harness.make_workspace()
    try:
        vault = workspace / "vault"
        store = Store(vault)
        store.stats()
        notes = _total(vault)
        note = vault / "Rule" / "rehearse-migrations-on-a-copy.md"
        harness.leave_unsaved_write(vault, SET_TITLE)
        harness.edit_note(note, lambda text: text, crlf=True)
        stuck = not _opens(store)
        seen = doctor.diagnose(store, open_vault=False)
        fixed = repair.repair(store)
        after = doctor.diagnose(store)
        return {
            "fault": "a note with Windows line endings while a write was unsaved",
            "provoked": stuck,
            "doctor_errors": _codes(seen, "error"),
            "doctor_warnings": _codes(seen, "warning"),
            "repair": fixed["status"],
            "actions": [f"{action['action']} {action['note']}" for action in fixed["actions"]],
            "notes_before": notes,
            "notes_expected": notes,
            "notes_after": _total(vault),
            "passed": (
                stuck
                and "blocked" in _codes(seen, "error")
                and "crlf" in _codes(seen, "warning")
                and fixed["status"] == "repaired"
                and b"\r\n" not in note.read_bytes()
                and _total(vault) == notes
                and store.get_rule("install-with-pnpm")["title"] == "Install with pnpm only"
                and after["healthy"]
            ),
        }
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


FAULTS: tuple[Callable[[], dict[str, Any]], ...] = (edit_during_unsaved_write, second_opener_during_checkpoint, crlf_note)


def run(say: Callable[[str], None] = print) -> dict[str, Any]:
    results = []
    for fault in FAULTS:
        result = fault()
        results.append(result)
        say(f"{'ok    ' if result['passed'] else 'FAILED'} {result['fault']}: repair says {result['repair']}, "
            f"{result['notes_expected']} notes expected, {result['notes_after']} found")
    passed = sum(1 for result in results if result["passed"])
    return {"faults": results, "passed": passed, "total": len(results), "ok": passed == len(results)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json-out", metavar="FILE")
    args = parser.parse_args()
    report = run()
    print(f"\n{report['passed']} of {report['total']} faults were noticed and repaired.")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
