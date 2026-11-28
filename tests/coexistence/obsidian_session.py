"""Check what the real Obsidian does to a vault: a session in two steps.

The other scripts in this folder imitate a person by rewriting files. This one
is for the part a script cannot stand in for: Obsidian itself, with its own
way of writing frontmatter and its own `.obsidian` folder.

    python tests/coexistence/obsidian_session.py prepare
        copies the starter vault to a new folder, records its state and prints
        five edits to make in Obsidian's Properties panel

    (open that folder as a vault in Obsidian, make the edits, close Obsidian)

    python tests/coexistence/obsidian_session.py verify FOLDER
        reads the notes back and says, check by check, whether the vault
        survived: it opens, every relationship is still there, the edits
        arrived, `.obsidian` did not turn into notes

The copy is a throwaway. The vaults of the repository are never opened in Obsidian
by this script.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

import harness
from lastro import anchors, doctor, vaultfiles
from lastro.demo import copy_vault
from lastro.model import LABELS, RuleDraft
from lastro.store import Store, VaultError

RECORD = "obsidian-session.json"

# Five edits that cover what the Properties panel can do to a note: change a
# text value, change a value used by Lastro's logic, add a date, add a
# checkbox, and edit a note that is not a rule.
EDITS = (
    ("Rule/ask-before-cleaning-untracked-files", "severity", "change medium to high"),
    ("Rule/rehearse-migrations-on-a-copy", "title", "add the word 'first' at the end"),
    ("Rule/install-with-npm", "status", "change superseded to archived"),
    ("Rule/no-force-push-on-shared-branches", "valid_until", "add this property as a date, any day next year"),
    ("Anchor/workstation-package-manager", "title", "change it to anything else"),
)
EXTRA = ("Rule/install-with-pnpm", "reviewed", "add this property as a checkbox and tick it (optional, sixth edit)")


def properties_of(note: Path) -> dict[str, Any]:
    text = note.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n").lstrip("﻿")
    frontmatter, _, _ = doctor.split_note(text)
    parsed = doctor.parse_frontmatter(frontmatter or [])
    return {key: value for key, (_, value) in parsed.items()}


def state_of(vault: Path, store: Store) -> dict[str, Any]:
    notes = vaultfiles.note_files(vault)
    return {
        "counts": store.stats()["nodes"],
        "links": store.links(),
        "properties": {relative[:-3]: properties_of(path) for relative, path in notes.items()},
        "bytes": {relative: list(vaultfiles.fingerprint(path.read_bytes())) for relative, path in notes.items()},
    }


def prepare(target: Path | None = None) -> Path:
    folder = target or Path(tempfile.mkdtemp(prefix="lastro-obsidian-"))
    vault = folder / "vault"
    copy_vault(harness.STARTER, vault)
    shutil.copytree(harness.REPO / "sandbox", folder / "sandbox")  # the anchor of the starter vault looks in here
    store = Store(vault)
    record = state_of(vault, store)
    (store.state_dir / RECORD).write_text(json.dumps(record, indent=1, sort_keys=True), encoding="utf-8")
    return folder


def verify(folder: Path) -> dict[str, Any]:
    vault = folder / "vault"
    store = Store(vault)
    before = json.loads((store.state_dir / RECORD).read_text(encoding="utf-8"))
    checks: list[dict[str, Any]] = []

    def check(name: str, passed: bool, detail: str = "") -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": detail})

    # What is on disk before Lastro touches anything.
    obsidian = vault / ".obsidian"
    check(
        "Obsidian opened this folder",
        obsidian.is_dir(),
        ", ".join(sorted(p.name for p in obsidian.iterdir()))[:200] if obsidian.is_dir() else "no .obsidian folder: open the vault in Obsidian first",
    )
    notes = vaultfiles.note_files(vault)
    changed_notes = sorted(
        relative for relative, path in notes.items()
        if list(vaultfiles.fingerprint(path.read_bytes())) != before["bytes"].get(relative)
    )
    properties_now = {relative[:-3]: properties_of(path) for relative, path in notes.items()}
    changed_properties = sorted(
        f"{note}.{key}"
        for note, now in properties_now.items()
        for key in set(now) | set(before["properties"].get(note, {}))
        if not key.isupper() and now.get(key) != before["properties"].get(note, {}).get(key)
    )
    check("five or more properties were edited", len(changed_properties) >= 5, ", ".join(changed_properties) or "none")
    for note, key, _ in EDITS:
        check(
            f"edit arrived in the file: {note} {key}",
            properties_now.get(note, {}).get(key) != before["properties"].get(note, {}).get(key),
            f"now: {properties_now.get(note, {}).get(key)!r}",
        )
    # Not a pass or fail: Relate rewrites CRLF with LF at the next open. Worth knowing all the same.
    observations = []
    with_crlf = sorted(relative for relative in changed_notes if b"\r\n" in notes[relative].read_bytes())
    observations.append("notes saved with CRLF: " + (", ".join(with_crlf) or "none"))
    with_mark = sorted(relative for relative in changed_notes if notes[relative].read_bytes().startswith(b"\xef\xbb\xbf"))
    observations.append("notes saved with a byte order mark: " + (", ".join(with_mark) or "none"))
    static = doctor.diagnose(store, open_vault=False)
    errors = [f"{finding['code']} {finding['note']}" for finding in static["findings"] if finding["level"] == "error"]
    check("the doctor finds no error in the files", not errors, "; ".join(errors))

    # Now open the store, as the next Lastro command would.
    try:
        after = state_of(vault, store)
    except VaultError as exc:
        check("the vault opens after the edits", False, str(exc))
        return {
            "folder": str(folder), "ok": False, "checks": checks, "changed_notes": changed_notes,
            "changed_properties": changed_properties, "observations": observations,
        }
    check("the vault opens after the edits", True)
    lost = [link for link in before["links"] if link not in after["links"]]
    gained = [link for link in after["links"] if link not in before["links"]]
    check("every relationship is still there", not lost, "; ".join(f"{l['from']} {l['type']} {l['to']}" for l in lost))
    check("no relationship appeared", not gained, "; ".join(f"{l['from']} {l['type']} {l['to']}" for l in gained))
    check(
        "no new label and no new node (.obsidian is not read as notes)",
        after["counts"] == before["counts"] and set(after["counts"]) <= set(LABELS),
        f"before {before['counts']}, after {after['counts']}",
    )
    graph = {
        "severity": store.get_rule("ask-before-cleaning-untracked-files").get("severity"),
        "status": store.get_rule("install-with-npm").get("status"),
        "valid_until": store.get_rule("no-force-push-on-shared-branches").get("valid_until"),
    }
    check("the graph has the edited values", graph["severity"] == "high" and graph["status"] == "archived" and bool(graph["valid_until"]), str(graph))
    check("the date arrived as text", isinstance(graph["valid_until"], str), repr(graph["valid_until"]))
    # Three real writes into notes Obsidian edited. This is a throwaway copy, so the rules may change.
    try:
        anchors.check(store, folder)  # writes the anchor's state into the Anchor note
        package = folder / "sandbox" / "workstation" / "package.json"
        package.write_text(package.read_text(encoding="utf-8").replace('"pnpm@', '"npm@'), encoding="utf-8", newline="\n")
        sent = anchors.check(store, folder)[0]["demoted"]  # writes into install-with-pnpm (the checkbox note)
        store.draft_rule(
            RuleDraft(
                name="obsidian-session-check",
                title="Obsidian session check",
                rule="Written after the session.",
                supersedes=("no-force-push-on-shared-branches",),
            )
        )
        replaced = store.promote("obsidian-session-check")["superseded"]  # writes into the note that got a date
        check(
            "Lastro can still write to the edited notes",
            sent == ["install-with-pnpm"] and replaced == ["no-force-push-on-shared-branches"],
            f"sent to review: {sent}; superseded: {replaced}",
        )
    except VaultError as exc:
        check("Lastro can still write to the edited notes", False, str(exc))
    stable = {relative: list(vaultfiles.fingerprint(path.read_bytes())) for relative, path in vaultfiles.note_files(vault).items()}
    store.stats()
    again = {relative: list(vaultfiles.fingerprint(path.read_bytes())) for relative, path in vaultfiles.note_files(vault).items()}
    check("opening again changes no note", stable == again)
    health = doctor.diagnose(store)
    check("the doctor reports a healthy vault at the end", health["healthy"], ", ".join(f["code"] for f in health["findings"]))

    return {
        "folder": str(folder),
        "ok": all(entry["passed"] for entry in checks),
        "checks": checks,
        "changed_notes": changed_notes,
        "changed_properties": changed_properties,
        "observations": observations,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_command = commands.add_parser("prepare", help="make a copy of the starter vault to open in Obsidian")
    prepare_command.add_argument("--to", metavar="FOLDER", help="where to put the copy (default: a new temporary folder)")
    verify_command = commands.add_parser("verify", help="check the copy after the edits")
    verify_command.add_argument("folder")
    verify_command.add_argument("--json-out", metavar="FILE")
    args = parser.parse_args()

    if args.command == "prepare":
        folder = prepare(Path(args.to) if args.to else None)
        print(f"Open this folder as a vault in Obsidian:\n  {folder / 'vault'}\n")
        print("In the Properties panel of each note, make these edits:")
        for number, (note, key, what) in enumerate(EDITS, 1):
            print(f"  {number}. {note}: {key}: {what}")
        print(f"  6. {EXTRA[0]}: {EXTRA[1]}: {EXTRA[2]}")
        print(f"\nClose Obsidian, then run:\n  python tests/coexistence/obsidian_session.py verify \"{folder}\"")
        return 0

    report = verify(Path(args.folder))
    for entry in report["checks"]:
        print(f"{'ok    ' if entry['passed'] else 'FAILED'} {entry['check']}" + (f"  ({entry['detail']})" if entry["detail"] else ""))
    for observation in report.get("observations", []):
        print(f"note   {observation}")
    passed = sum(1 for entry in report["checks"] if entry["passed"])
    print(f"\n{passed} of {len(report['checks'])} checks passed.")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
