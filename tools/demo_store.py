#!/usr/bin/env python3
"""Write, or check, the Relate store of the invented notebook kept in the repository.

`lastro demo-v2` builds its two vaults (studio and global) in a temporary folder
and throws them away. This script runs the same flow and copies the two vaults to
examples/notebook-demo/store/, so the store can be opened without running
anything first. With --check it builds them again in a temporary folder and fails
if the copy in the repository no longer matches what the demo writes.

    python tools/demo_store.py           write examples/notebook-demo/store/
    python tools/demo_store.py --check   exit 1 when the store is out of date

What is kept: the notes, ontology.yaml, the vault marker and Relate's own files
(.relate/ and the two empty .cypherlite files a read-only open looks for). What
is left out: Lastro's lock folder (.lastro/) and the index.md and log.md pages
Relate rewrites at every checkpoint. The only part of Relate's manifest that
differs from one build to the next is the time each note was written, and the
check ignores it.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STORE = REPO / "examples" / "notebook-demo" / "store"
NOTEBOOKS = ("global", "studio")
SKIP_DIRS = {".lastro"}
SKIP_FILES = {"index.md", "log.md"}

sys.path.insert(0, str(REPO / "src"))


def _kept(vault: Path) -> list[Path]:
    """The files of a vault that belong in the store, relative to it, sorted."""
    files = []
    for path in sorted(vault.rglob("*")):
        relative = path.relative_to(vault)
        if not path.is_file() or relative.parts[0] in SKIP_DIRS or relative.as_posix() in SKIP_FILES:
            continue
        files.append(relative)
    return files


def build(dest: Path) -> Path:
    """Run the demo flow quietly and copy its two vaults into `dest` (which must not exist)."""
    from lastro import demo_v2

    with tempfile.TemporaryDirectory(prefix="lastro-store-") as work:
        workspace = demo_v2.prepare(Path(work) / "run")
        vaults = workspace.parent / "vaults"
        dest.mkdir(parents=True)
        for name in NOTEBOOKS:
            for relative in _kept(vaults / name):
                target = dest / name / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(vaults / name / relative, target)
    return dest


def _manifest(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    for entry in (data.get("files") or {}).values():
        entry.pop("mtime", None)
    return data


def differences(committed: Path, fresh: Path) -> list[str]:
    """What differs between two stores, ignoring the write times in Relate's manifest."""
    found = []
    for name in NOTEBOOKS:
        a, b = committed / name, fresh / name
        have = set(_kept(a)) if a.is_dir() else set()
        want = set(_kept(b))
        found += [f"{name}/{p.as_posix()}: missing" for p in sorted(want - have)]
        found += [f"{name}/{p.as_posix()}: not written by the demo" for p in sorted(have - want)]
        for relative in sorted(have & want):
            if relative.as_posix() == ".relate/manifest.json":
                same = _manifest(a / relative) == _manifest(b / relative)
            else:
                same = (a / relative).read_bytes() == (b / relative).read_bytes()
            if not same:
                found.append(f"{name}/{relative.as_posix()}: differs")
    return found


def main(argv: list[str]) -> int:
    with tempfile.TemporaryDirectory(prefix="lastro-store-check-") as tmp:
        fresh = build(Path(tmp) / "store")
        if "--check" in argv:
            found = differences(STORE, fresh)
            for line in found[:20]:
                print(line)
            print("the store is up to date" if not found else
                  f"{len(found)} differences: run `python tools/demo_store.py` to write the store again")
            return 1 if found else 0
        if STORE.exists():
            shutil.rmtree(STORE)
        shutil.copytree(fresh, STORE)
    files = sum(len(_kept(STORE / name)) for name in NOTEBOOKS)
    print(f"wrote {STORE.relative_to(REPO).as_posix()}: {files} files in {len(NOTEBOOKS)} vaults")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
