"""The files `lastro app` may read and write, named as the graph names them.

A file is "<root>/<relpath>": the root is a notebook of the workspace (the
global one included) or an agent memory, and the relpath is the file under
that root, or "@extra/..." for a file a profile adds from outside its root.
That is the `path` of a `Source` node, so a link from the queue or the map
lands on the same file.

The boundary, checked on every call:

    the name has no "..", no ".", no empty part, no backslash, no drive and no leading "/"
    the root is one the workspace lists; the file resolves (links followed) under that root,
        or is exactly one of the profile's extra files
    a file the profile or the memory excludes (secrets) is never read
    only text notes (.md, .markdown, .txt, .rst, .org, .adoc), at most MAX_BYTES

Writing is narrower: the file must be a notebook file of the workspace
(`decide.notebook_file`: never an agent's own memory, never a catalogued-only
file), the app must not run read-only, and the caller must send the sha256 of
the bytes it read. If the file changed since, nothing is written. Before the
write, the old bytes are copied to the backups folder, which sits beside the
vaults and outside every notebook (`decide.check_outside_notebooks`). The file
keeps its line endings and its byte order mark.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from lastro.decide import Where, check_outside_notebooks, notebook_file
from lastro.schema.profile import AgentMemory, Profile

TEXT_SUFFIXES = (".md", ".markdown", ".txt", ".rst", ".org", ".adoc")
MAX_BYTES = 2_000_000
MAX_NAME = 1024
SKIP_DIRS = {".git", ".relate", ".obsidian", "node_modules", ".venv", "__pycache__", ".lastro"}
BOM = b"\xef\xbb\xbf"


class FileError(ValueError):
    """A file request the boundary refuses. `status` is the HTTP status that says why."""

    def __init__(self, status: int, title: str, detail: str):
        super().__init__(detail)
        self.status, self.title, self.detail = status, title, detail


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def shown_origin(real: Path, home: Path | None = None) -> str:
    """Where a file really is on this computer, as the app shows it: the whole path, with the home
    folder written `~`. Two copies of one skill in different agent folders read apart at a glance
    (QA-2026-12-10 F-17). Only the app shows it: it never enters an id, a pack or a report."""
    home = (home or Path.home()).resolve()
    try:
        return str(Path("~") / real.relative_to(home))
    except ValueError:
        return str(real)


DEMO_SHOWN_AS = "examples/notebook-demo"  # where the invented notebook lives in the repository


def demo_origin(real: Path, copy: Path) -> str | None:
    """A file of the demo's temporary copy of the notebook, written where it lives in the repository
    (examples/notebook-demo/...): `lastro app --demo` never shows the temporary folder. None outside the copy."""
    try:
        rel = real.resolve().relative_to(copy.resolve())
    except (ValueError, OSError):
        return None
    return f"{DEMO_SHOWN_AS}/{rel.as_posix()}" if rel.parts else DEMO_SHOWN_AS


def _inside(path: Path, root: Path) -> bool:
    try:
        Path(os.path.normcase(str(path))).relative_to(os.path.normcase(str(root)))
        return True
    except ValueError:
        return False


@dataclass(frozen=True)
class Root:
    """A folder the app may read: a notebook (with its profile) or an agent memory."""

    name: str
    path: Path
    notebook: str | None
    profile: Profile | None = None
    memory: AgentMemory | None = None

    def excluded(self, relpath: str) -> bool:
        if self.profile is not None:
            return self.profile.is_excluded(relpath)
        return self.memory.is_excluded(relpath) if self.memory else True

    def catalog_only(self, relpath: str) -> bool:
        if self.profile is not None:
            return self.profile.is_catalog_only(relpath)
        return self.memory.is_catalog_only(relpath) if self.memory else True


def roots_of(where: Where) -> dict[str, Root]:
    """Every root of the workspace, by the name its files carry in the graph."""
    found: dict[str, Root] = {}
    if where.workspace is None:
        return found
    for name, profile in where.profiles.items():
        found[name] = Root(name, profile.root.resolve(), name, profile=profile)
    for memory in where.workspace.agent_memory:
        found[memory.name] = Root(memory.name, memory.path.resolve(), None, memory=memory)
    return found


def check_name(name: Any) -> tuple[str, str]:
    """'studio/guide/a.md' -> ('studio', 'guide/a.md'), or FileError(400)."""
    if not isinstance(name, str) or not name or len(name) > MAX_NAME:
        raise FileError(400, "bad path", "give the file as <notebook>/<path>, as the queue and the map name it")
    if "\x00" in name or "\\" in name or ":" in name or name.startswith("/"):
        raise FileError(400, "bad path", "the path must be relative to a notebook, with forward slashes")
    parts = name.split("/")
    if len(parts) < 2 or any(part in ("", ".", "..") for part in parts):
        raise FileError(400, "bad path", "the path may not climb out of its notebook (no '..', '.' or empty part)")
    return parts[0], "/".join(parts[1:])


class Files:
    """Read and write the workspace's notes through one boundary."""

    def __init__(self, where: Where, read_only: bool, backups: Path | None):
        self.where = where
        self.read_only = read_only
        self.roots = roots_of(where)
        self.backups = backups
        if backups is not None and where.workspace is not None:
            check_outside_notebooks(backups, where.workspace, where.profiles)
        self._lock = threading.Lock()
        self._tree: list[dict[str, Any]] | None = None
        self.demo_copy: Path | None = None  # set by Api for --demo: the temporary copy of the notebook

    def shown(self, real: Path) -> str:
        """Where a file is, as the app shows it: the real path (home as ~), or, in the demo, its place in the repository."""
        if self.demo_copy is not None:
            found = demo_origin(real, self.demo_copy)
            if found is not None:
                return found
        return shown_origin(real)

    # --- naming -------------------------------------------------------------------------

    def resolve(self, name: Any) -> tuple[Root, str, Path]:
        """The root, the relpath and the real path of a file name, or FileError."""
        root_name, relpath = check_name(name)
        root = self.roots.get(root_name)
        if root is None:
            raise FileError(404, "unknown notebook", f"'{root_name}' is not a notebook or a memory of this workspace")
        if relpath.startswith("@extra/"):
            extra = next((e for e in (root.profile.extra if root.profile else ()) if e.relpath == relpath), None)
            if extra is None:
                raise FileError(404, "no such file", f"{name} is not one of the files the profile of {root_name} adds")
            real = extra.path.resolve()
        else:
            real = (root.path / relpath).resolve()
            if not _inside(real, root.path):
                raise FileError(403, "outside the notebook", f"{name} resolves outside {root_name} (a link that leaves it?)")
        if root.excluded(relpath):
            raise FileError(403, "excluded", f"the profile of {root_name} excludes {relpath}: Lastro never opens it")
        if real.suffix.casefold() not in TEXT_SUFFIXES:
            raise FileError(415, "not a note", "only Markdown and text notes open here")
        return root, relpath, real

    def writable(self, root: Root, real: Path, relpath: str) -> bool:
        if self.read_only or root.notebook is None or self.where.workspace is None or root.catalog_only(relpath):
            return False
        return notebook_file(real, root.notebook, self.where.profiles, self.where.workspace)

    # --- the tree ------------------------------------------------------------------------

    def tree(self) -> list[dict[str, Any]]:
        """Every note of every root, as relpaths, roots in workspace order (notebooks first)."""
        with self._lock:
            if self._tree is None:
                self._tree = [self._root_files(root) for root in self._ordered_roots()]
            return self._tree

    def _ordered_roots(self) -> list[Root]:
        notebooks = [r for r in self.roots.values() if r.notebook and r.notebook != "global"]
        rest = [r for r in self.roots.values() if r.notebook == "global"] + [r for r in self.roots.values() if r.notebook is None]
        return notebooks + rest

    def _root_files(self, root: Root) -> dict[str, Any]:
        """The notes of one root, found the way `lastro inventory` finds them (each include pattern
        walked from its literal start, ignored folders skipped), so the tree lists what Lastro reads."""
        from lastro.inventory.scan import _notebook_files, _walk

        found: list[str] = []
        if root.profile is not None:
            found = list(_notebook_files(root.profile, []))
        elif root.path.is_dir():
            found = [p.relative_to(root.path).as_posix() for p in _walk(root.path, [])]
        files = [rel for rel in found if Path(rel).suffix.casefold() in TEXT_SUFFIXES and not root.excluded(rel)
                 and not any(part in SKIP_DIRS for part in rel.split("/")[:-1])]
        if root.profile is not None:
            files += [e.relpath for e in root.profile.extra if e.path.is_file() and not root.excluded(e.relpath)]
        return {"root": root.name, "kind": "memory" if root.notebook is None else "notebook",
                "files": sorted(set(files), key=lambda p: (p.count("/"), p.casefold()))}

    # --- read and write ------------------------------------------------------------------

    def read(self, name: Any) -> dict[str, Any]:
        root, relpath, real = self.resolve(name)
        if not real.is_file():
            raise FileError(404, "no such file", f"{name} is not there any more")
        data = real.read_bytes()
        if len(data) > MAX_BYTES:
            raise FileError(413, "too large", f"{name} has {len(data):,} bytes; the reader opens notes up to {MAX_BYTES:,}")
        try:
            text = data.removeprefix(BOM).decode("utf-8")
        except UnicodeDecodeError:
            raise FileError(415, "not UTF-8", f"{name} is not UTF-8 text") from None
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        return {"path": f"{root.name}/{relpath}", "text": text, "sha256": sha256(data), "bytes": len(data),
                "notebook": root.notebook, "kind": "memory" if root.notebook is None else "notebook",
                "writable": self.writable(root, real, relpath), "origin": self.shown(real)}

    def origin(self, name: Any) -> str | None:
        """The real place of a file as the app shows it, or None when the app could not open it."""
        try:
            return self.shown(self.resolve(name)[2])
        except FileError:
            return None

    def save(self, name: Any, text: Any, base_sha: Any) -> dict[str, Any]:
        root, relpath, real = self.resolve(name)
        if self.read_only:
            raise FileError(403, "read only", "this app runs with --read-only: nothing is written")
        if not self.writable(root, real, relpath):
            raise FileError(403, "not a notebook file", f"{name} is not a notebook file Lastro may change (an agent's own memory never is)")
        if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_BYTES:
            raise FileError(400, "bad text", f"send the whole text of the note, at most {MAX_BYTES:,} bytes")
        if not isinstance(base_sha, str) or len(base_sha) != 64:
            raise FileError(400, "no base", "send the sha256 of the file as you read it")
        with self._lock:
            if not real.is_file():
                raise FileError(404, "no such file", f"{name} is not there any more")
            old = real.read_bytes()
            if sha256(old) != base_sha:
                raise FileError(409, "changed on disk", f"{name} changed since you opened it; open it again and redo the edit")
            new = self._bytes_like(old, text)
            if new == old:
                return {"path": f"{root.name}/{relpath}", "sha256": base_sha, "changed": False, "backup": None}
            backup = self._backup(root.name, relpath, old)
            temp = real.with_name(f".{real.name}.lastro-tmp")
            temp.write_bytes(new)
            os.replace(temp, real)
            self._log(name, base_sha, sha256(new), backup)
        return {"path": f"{root.name}/{relpath}", "sha256": sha256(new), "changed": True,
                "backup": backup.as_posix() if backup else None}

    @staticmethod
    def _bytes_like(old: bytes, text: str) -> bytes:
        """The text in the encoding habits of the old bytes: BOM, CRLF or LF."""
        body = text.replace("\r\n", "\n").replace("\r", "\n")
        if b"\r\n" in old:
            body = body.replace("\n", "\r\n")
        data = body.encode("utf-8")
        return BOM + data if old.startswith(BOM) else data

    def _backup(self, root: str, relpath: str, data: bytes) -> Path | None:
        if self.backups is None:
            return None
        self.backups.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        target = self.backups / f"{stamp}-{root}-{relpath.replace('/', '__')}"
        target.write_bytes(data)
        return target

    def _log(self, name: str, before: str, after: str, backup: Path | None) -> None:
        if self.backups is None:
            return
        line = {"kind": "file_saved", "path": name, "sha256_before": before, "sha256_after": after,
                "backup": backup.name if backup else None, "at": datetime.now(timezone.utc).isoformat()}
        with open(self.backups / "saves.jsonl", "a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
        self._tree = None
