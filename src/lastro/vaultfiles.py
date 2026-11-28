"""The vault as plain files, without opening the engine.

`lastro doctor` and `lastro repair` have to know what is on disk even when
Relate refuses to open the store, so nothing in this module imports `relate`.

Two sources say what the disk should look like:

* `.relate/manifest.json`, which Relate rewrites at every checkpoint. Its
  `files` table holds the length and the CRC-32 of every note as the engine
  last saw it. That layout belongs to relate-db 1.4.0 and is not documented,
  so every reader here answers None when the file is not shaped as expected.
* `.lastro/last-good/`, a copy of the notes that `Store` refreshes after each
  operation that ended cleanly. `repair` restores from it.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# Files Relate regenerates at every checkpoint. They are never notes.
GENERATED = ("index.md", "log.md")

# A log segment with nothing in it is just this header.
WAL_HEADER_BYTES = 8

LAST_GOOD = "last-good"
EVENTS = "events.jsonl"
_INDEX = ".index.json"


def is_note(path: Path) -> bool:
    return path.suffix == ".md" and path.name not in GENERATED and not path.name.startswith(".")


def note_files(vault: Path) -> dict[str, Path]:
    """Every note in the vault, keyed by its path relative to the vault ('Rule/x.md').

    Covers the root and one level of folders, which is where Relate keeps
    notes. Hidden folders such as `.relate`, `.obsidian` and `.trash` are skipped.
    """
    found: dict[str, Path] = {}
    try:
        entries = sorted(vault.iterdir(), key=lambda p: p.name)
    except OSError:
        return found
    for entry in entries:
        if entry.name.startswith("."):
            continue
        if entry.is_dir():
            for path in sorted(entry.iterdir(), key=lambda p: p.name):
                if path.is_file() and is_note(path):
                    found[f"{entry.name}/{path.name}"] = path
        elif entry.is_file() and is_note(entry):
            found[entry.name] = entry
    return found


def count_notes(vault: Path) -> dict[str, int]:
    """Notes on disk per folder. Notes in the vault root are counted under ''."""
    counts: dict[str, int] = {}
    for relative in note_files(vault):
        folder = relative.rpartition("/")[0]
        counts[folder] = counts.get(folder, 0) + 1
    return dict(sorted(counts.items()))


def fingerprint(data: bytes) -> tuple[int, int]:
    """Length and CRC-32, the pair Relate keeps for every note."""
    return len(data), zlib.crc32(data) & 0xFFFFFFFF


def expected_by_engine(vault: Path) -> dict[str, tuple[int, int]] | None:
    """What Relate saw at its last checkpoint: {relative path: (length, crc32)}.

    None when the vault was never opened, or when the manifest is not laid out
    the way relate-db 1.4.0 writes it.
    """
    try:
        data = json.loads((vault / ".relate" / "manifest.json").read_text(encoding="utf-8"))
        return {str(path): (int(mark["len"]), int(mark["crc"])) for path, mark in data["files"].items()}
    except (OSError, ValueError, KeyError, TypeError):
        return None


@dataclass(frozen=True)
class Change:
    path: str  # relative to the vault, with forward slashes
    kind: str  # "modified", "missing" or "new"


def changed_since_checkpoint(vault: Path) -> list[Change] | None:
    """Notes that differ from what Relate last saw. None when that is unknown."""
    expected = expected_by_engine(vault)
    if expected is None:
        return None
    changes = []
    for relative, mark in sorted(expected.items()):
        path = vault / relative
        if not path.is_file():
            changes.append(Change(relative, "missing"))
        elif fingerprint(path.read_bytes()) != mark:
            changes.append(Change(relative, "modified"))
    for relative in sorted(note_files(vault)):
        if relative not in expected:
            changes.append(Change(relative, "new"))
    return changes


def pending_writes(vault: Path) -> bool:
    """True when the write-ahead log holds writes that never reached the notes.

    That happens when a process stops between a write and its checkpoint.
    The next open replays the log, unless a note changed in the meantime.
    """
    try:
        return any(path.stat().st_size > WAL_HEADER_BYTES for path in (vault / ".relate" / "wal").glob("*.log"))
    except OSError:
        return False


def leftover_journal(vault: Path) -> bool:
    """A checkpoint journal with no checkpoint running is what a crash leaves behind."""
    return (vault / ".relate" / "checkpoint-journal").exists()


# --- the last good copy -----------------------------------------------------


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def remember(vault: Path, state_dir: Path) -> int:
    """Refresh the copy of the notes kept for `repair`. Returns how many files it copied.

    Call it only right after the store closed cleanly, when the disk and the
    engine agree. Only files whose size or modification time changed are copied.
    """
    target = state_dir / LAST_GOOD
    index_path = target / _INDEX
    try:
        known = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    sources = dict(note_files(vault))
    sources["ontology.yaml"] = vault / "ontology.yaml"
    kept = set(note_files(target)) | ({"ontology.yaml"} if (target / "ontology.yaml").is_file() else set())

    current: dict[str, list[int]] = {}
    copied = 0
    for relative, path in sources.items():
        try:
            stat = path.stat()
        except OSError:
            continue
        mark = [stat.st_size, stat.st_mtime_ns]
        current[relative] = mark
        if known.get(relative) != mark or relative not in kept:
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)
            copied += 1
    for relative in kept - set(current):
        (target / relative).unlink(missing_ok=True)
    if copied or known != current:
        _write_atomic(index_path, json.dumps(current, sort_keys=True))
    return copied


def last_good(state_dir: Path, relative: str) -> bytes | None:
    """The note as it was after the last clean operation, or None."""
    try:
        return (state_dir / LAST_GOOD / relative).read_bytes()
    except OSError:
        return None


# --- things worth remembering between runs ----------------------------------

_PATHLIKE = re.compile(r"(?:\\\\\?\\)?(?:[A-Za-z]:[\\/]|/)\S+")


def short_error(text: str) -> str:
    """An engine error without the paths, short enough for a log line."""
    match = re.search(r"os error \d+", text)
    if match:
        return match.group(0)
    cleaned = _PATHLIKE.sub("", text).strip().rstrip(":").strip()
    return cleaned[:120]


def record_event(state_dir: Path, kind: str, detail: str = "") -> None:
    """Append one line to the event log. Never raises: a log must not break an operation."""
    line = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": kind, "detail": detail}
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        with (state_dir / EVENTS).open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError:
        pass


def recent_events(state_dir: Path, days: int = 7, now: datetime | None = None) -> list[dict[str, Any]]:
    """Events of the last `days` days, oldest first."""
    try:
        lines = (state_dir / EVENTS).read_text(encoding="utf-8").splitlines()[-500:]
    except OSError:
        return []
    limit = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    events = []
    for line in lines:
        try:
            event = json.loads(line)
            if datetime.fromisoformat(event["at"]) >= limit:
                events.append(event)
        except (ValueError, KeyError, TypeError):
            continue
    return events
