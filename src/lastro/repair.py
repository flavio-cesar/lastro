"""`lastro repair`: get a stuck vault open again without losing a note.

Relate refuses to open a Markdown vault when two things are true at once: a
write is still in the log (the process that made it stopped before saving),
and a note changed on disk after that write. It cannot tell which side should
win, so it stops.

Both sides are worth keeping, and they can be had in order:

1. set the changed notes aside and put back what Relate last saw. A note whose
   only change is its line endings is converted in place. Any other note comes
   from `.lastro/last-good/`, the copy `Store` keeps after each clean operation;
2. open the vault, which replays the unsaved write;
3. put the edits back, unless the replayed write touched the same note. Then
   the write stays and the edit waits in the backup folder for a person.

Nothing is thrown away. Every edit that is not put back automatically is kept
under `.lastro/repair/<time>/your-edits/`, with the same folder layout.

A note that was removed by hand comes back: Lastro never removes a rule. To
take a rule out of circulation, set its status to `archived`.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from lastro import vaultfiles
from lastro.store import Store, VaultChanged, VaultError

EDITS_FOLDER = "your-edits"


@dataclass
class _Step:
    path: str  # relative to the vault
    kind: str  # "modified", "missing" or "new"
    source: str  # "line-endings", "last-good", "set-aside" or "unknown"
    current: bytes | None  # what is on disk now
    expected: bytes | None  # what Relate last saw


def normalize(data: bytes) -> bytes:
    """The note as Relate writes it: no byte order mark, LF line endings."""
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def _total(counts: dict[str, int]) -> int:
    return sum(counts.values())


def _plan(store: Store) -> list[_Step] | None:
    expected = vaultfiles.expected_by_engine(store.vault)
    changes = vaultfiles.changed_since_checkpoint(store.vault)
    if expected is None or changes is None:
        return None
    steps = []
    for change in changes:
        path = store.vault / change.path
        current = path.read_bytes() if path.is_file() else None
        if change.kind == "new":
            steps.append(_Step(change.path, "new", "set-aside", current, None))
            continue
        mark = expected[change.path]
        kept = vaultfiles.last_good(store.state_dir, change.path)
        if current is not None and vaultfiles.fingerprint(normalize(current)) == mark:
            steps.append(_Step(change.path, change.kind, "line-endings", current, normalize(current)))
        elif kept is not None and vaultfiles.fingerprint(kept) == mark:
            steps.append(_Step(change.path, change.kind, "last-good", current, kept))
        else:
            steps.append(_Step(change.path, change.kind, "unknown", current, None))
    return steps


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def repair(
    store: Store,
    discard_unsaved: bool = False,
    dry_run: bool = False,
    stamp: str | None = None,
) -> dict[str, Any]:
    """Bring the vault back to a state that opens. Returns a report as plain data.

    `status` is one of:
      healthy        the vault opened, there was nothing to repair
      repaired       it opens again; `actions` says what happened to each note
      would-repair   dry run: `actions` says what a real run would do
      blocked        a changed note has no known earlier version, nothing was touched
      needs-a-person the vault is stuck for a reason only an edit can fix
      failed         the repair did not work and every note was put back as it was
    """
    vault = store.vault
    with store.lock():
        before = vaultfiles.count_notes(vault)
        report: dict[str, Any] = {
            "vault": str(vault),
            "status": "healthy",
            "message": "the vault opens. Nothing to repair",
            "notes_before": _total(before),
            "notes_after": _total(before),
            "actions": [],
            "backup": None,
        }

        try:
            store.sync()
            report["notes_after"] = _total(vaultfiles.count_notes(vault))
            return report
        except VaultError as exc:
            # An edit can also break the open in a way of its own (a repeated section, say). With a
            # write still unsaved, the way out is the same: step back to what Relate last saw.
            unsaved_and_changed = vaultfiles.pending_writes(vault) and vaultfiles.changed_since_checkpoint(vault)
            if not isinstance(exc, VaultChanged) and not unsaved_and_changed:
                report.update(status="needs-a-person", message=str(exc))
                return report

        steps = _plan(store)
        unknown = [step.path for step in steps or [] if step.source == "unknown"]
        backup = store.state_dir / "repair" / (stamp or datetime.now().strftime("%Y%m%d-%H%M%S"))

        if steps is None or not steps or unknown:
            if not discard_unsaved:
                what = (
                    "no earlier version is known for: " + ", ".join(unknown)
                    if unknown
                    else "Lastro could not tell which notes changed"
                )
                report.update(
                    status="blocked",
                    message=(
                        f"{what}. Nothing was touched. Put those notes back the way they were, or run "
                        "`lastro repair --discard-unsaved`: the notes on disk become the truth and the "
                        "write that was never saved is set aside"
                    ),
                    actions=[{"note": path, "action": "no-earlier-version"} for path in unknown],
                )
                return report
            if dry_run:
                report.update(status="would-repair", message="would set the unsaved write aside and open the notes as they are")
                return report
            backup.mkdir(parents=True, exist_ok=True)
            shutil.move(str(vault / ".relate"), str(backup / "relate-state"))
            try:
                store.sync()
            except VaultError as exc:
                shutil.rmtree(vault / ".relate", ignore_errors=True)
                shutil.move(str(backup / "relate-state"), str(vault / ".relate"))
                report.update(status="needs-a-person", message=str(exc))
                return report
            report.update(
                status="repaired",
                message=(
                    "the notes on disk are the truth now. The write that was never saved is not applied; "
                    "the engine state that held it is kept in the backup folder"
                ),
                actions=[{"note": "", "action": "unsaved-write-set-aside"}],
                backup=str(backup),
                notes_after=_total(vaultfiles.count_notes(vault)),
            )
            return report

        planned = {
            "line-endings": "convert the line endings",
            "last-good": "put the earlier version back, replay the unsaved write, then put your edit back",
            "set-aside": "set the new note aside, replay the unsaved write, then put the note back",
        }
        if dry_run:
            report.update(
                status="would-repair",
                message="a real run would do the following and keep a copy of every edit",
                actions=[
                    {"note": step.path, "action": "restore-removed-note" if step.kind == "missing" else planned[step.source]}
                    for step in steps
                ],
            )
            return report

        # 1. keep every edit, then show Relate the notes it expects
        edits = backup / EDITS_FOLDER
        for step in steps:
            if step.current is not None and step.source != "line-endings":
                _write(edits / step.path, step.current)
        for step in steps:
            if step.kind == "new":
                (vault / step.path).unlink()
            else:
                _write(vault / step.path, step.expected or b"")

        # 2. open: this replays the write that never reached the notes
        try:
            store.sync()
        except VaultError as exc:
            for step in steps:
                if step.current is None:
                    (vault / step.path).unlink(missing_ok=True)
                else:
                    _write(vault / step.path, step.current)
            report.update(
                status="failed",
                message=f"the vault still does not open ({exc}). Every note was put back as it was",
                backup=str(backup),
            )
            return report

        # 3. put the edits back where the replayed write did not touch the same note
        actions = []
        undo: list[tuple[str, bytes | None]] = []
        for step in steps:
            target = vault / step.path
            if step.source == "line-endings":
                actions.append({"note": step.path, "action": "line-endings-converted"})
            elif step.kind == "missing":
                actions.append({"note": step.path, "action": "removed-note-restored"})
            elif step.kind == "new":
                if target.exists():
                    actions.append({"note": step.path, "action": "conflict", "kept_in": str(edits / step.path)})
                else:
                    _write(target, normalize(step.current or b""))
                    undo.append((step.path, None))
                    actions.append({"note": step.path, "action": "new-note-kept"})
            else:
                after_replay = target.read_bytes() if target.is_file() else None
                if after_replay == step.expected:
                    _write(target, normalize(step.current or b""))
                    undo.append((step.path, after_replay))
                    actions.append({"note": step.path, "action": "edit-kept"})
                else:
                    actions.append({"note": step.path, "action": "conflict", "kept_in": str(edits / step.path)})

        message = "the vault opens again and the unsaved write was replayed"
        if undo:
            message += ". Your edits were put back"
            try:
                store.sync()
            except VaultError as exc:
                # An edit itself keeps the vault from opening. Take the edits out again and say so.
                for path, content in undo:
                    if content is None:
                        (vault / path).unlink(missing_ok=True)
                    else:
                        _write(vault / path, content)
                store.sync()
                for action in actions:
                    if action["action"] in ("edit-kept", "new-note-kept"):
                        action.update(action="edit-set-aside", kept_in=str(edits / action["note"]))
                message = (
                    "the vault opens again and the unsaved write was replayed. Your edits were NOT put back, "
                    f"because with them the vault does not open ({exc}). They are in the backup folder"
                )

        conflicts = [action["note"] for action in actions if action["action"] == "conflict"]
        if conflicts:
            message += (
                f". {len(conflicts)} note(s) were changed both by the unsaved write and by hand: the write "
                "stays, and your version waits in the backup folder"
            )
        waiting = any(action["action"] in ("conflict", "edit-set-aside") for action in actions)
        if not waiting:
            shutil.rmtree(backup, ignore_errors=True)
        vaultfiles.record_event(store.state_dir, "repaired", f"{len(steps)} note(s)")
        report.update(
            status="repaired",
            message=message,
            actions=actions,
            backup=str(backup) if waiting else None,
            notes_after=_total(vaultfiles.count_notes(vault)),
        )
        return report
