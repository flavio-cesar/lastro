"""The frozen copy: every note of every agent memory, copied byte for byte, with a manifest.

    <out>/memoria-congelada/<date>/<memory name>/<path of the note>
    <out>/memoria-congelada/<date>/manifesto.json

The bytes copied are the ones the note was read with, so the copy is exactly
what the ledger describes. After writing, every copy is read back and its
sha256 compared with the note's. The memory folders are never written: the
copy only reads them (the caller checks that the output folder lies outside
every memory and notebook).

Nothing frozen is ever overwritten. A second freeze on the same date reuses
the folder when every note is still the same; when one changed, the new copy
goes to `<date>-2` (then `-3`, ...) and the earlier one stays as it was.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from lastro.consolidate.notes import Note

FROZEN_DIR = "memoria-congelada"
MANIFEST = "manifesto.json"


def _sha(path: Path) -> str | None:
    try:
        with open(path, "rb") as handle:
            return hashlib.sha256(handle.read()).hexdigest()
    except OSError:
        return None


def _wanted(notes: list[Note]) -> dict[tuple[str, str], str]:
    return {(n.memory, n.relpath): n.sha256 for n in notes if not n.problem}


def _manifest_files(folder: Path) -> dict[tuple[str, str], str] | None:
    try:
        data = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
        return {(f["memory"], f["relpath"]): f["sha256"] for f in data["files"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _folder(base: Path, day: str, wanted: dict[tuple[str, str], str]) -> tuple[Path, bool]:
    """The folder of this freeze and whether it already holds exactly these notes."""
    for n in range(1, 1000):
        name = day if n == 1 else f"{day}-{n}"
        folder = base / name
        if not folder.exists():
            return folder, False
        if _manifest_files(folder) == wanted:
            return folder, True
    raise RuntimeError(f"{base}: too many frozen copies for {day}")


def freeze(notes: list[Note], out: Path, day: str) -> dict[str, Any]:
    """Copy every readable note, check each copy by its hash and write the manifest."""
    base = out / FROZEN_DIR
    wanted = _wanted(notes)
    folder, reused = _folder(base, day, wanted)
    files: list[dict[str, Any]] = []
    mismatches: list[str] = []
    for note in sorted(notes, key=lambda n: (n.memory, n.relpath)):
        if note.problem:
            continue
        target = folder / note.memory / note.relpath
        if not reused:
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "wb") as handle:
                handle.write(note.data)
            os.utime(target, ns=(note.mtime_ns, note.mtime_ns))
        if _sha(target) != note.sha256:
            mismatches.append(note.ref)
        files.append({
            "memory": note.memory, "relpath": note.relpath, "origin": note.path.as_posix(),
            "copy": target.relative_to(folder).as_posix(), "sha256": note.sha256, "bytes": note.size,
            "mtime": note.mtime,
        })
    if not reused:
        manifest = {"version": 1, "date": day, "folder": folder.name, "files": files}
        folder.mkdir(parents=True, exist_ok=True)
        (folder / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return {
        "folder": folder.relative_to(out).as_posix(), "reused": reused, "files": len(files),
        "bytes": sum(f["bytes"] for f in files), "verified": len(files) - len(mismatches), "mismatches": mismatches,
        "unreadable": sorted(n.ref for n in notes if n.problem),
    }


def frozen_index(out: Path) -> dict[str, str]:
    """sha256 -> path of a frozen copy with those bytes (relative to `out`), across every freeze in `out`."""
    base = out / FROZEN_DIR
    index: dict[str, str] = {}
    if not base.is_dir():
        return index
    for folder in sorted(p for p in base.iterdir() if p.is_dir()):
        try:
            data = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for item in data.get("files", []):
            copy = folder / item.get("copy", "")
            if isinstance(item.get("sha256"), str) and copy.is_file():
                index.setdefault(item["sha256"], copy.relative_to(out).as_posix())
    return index
