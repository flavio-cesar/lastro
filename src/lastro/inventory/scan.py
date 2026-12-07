"""Find every file of a workspace and describe it, with no model.

A notebook is walked from its root with the profile's `include` patterns,
plus the files its profile lists under `extra`. An agent memory is walked for
`*.md`. Folders that only tools write (.git, node_modules, .obsidian, .relate)
are never entered.

A file the profile or the memory excludes is never opened: its record has
the size from the file system and no content (a sha256 of zeros, no tokens,
no words, no links). A catalog-only file is read here, to hash it and count
its tokens, and is marked `third_party`, so no package for a model carries it.
A file that cannot be read, or that is not UTF-8 and holds zero bytes, becomes
a record marked `binary` (the first also a line in the summary's problems);
the walk goes on.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from lastro.schema.contracts import source_id, word_count
from lastro.schema.profile import TIER_OF_LAYER, Profile, ProfileError, Workspace

IGNORED_DIRS = frozenset({".git", "node_modules", ".obsidian", ".relate"})
INSTRUCTION_NAMES = ("claude.md", "agents.md", "gemini.md")  # compared ignoring case
NO_CONTENT_SHA = "0" * 64
TOKENIZER = "o200k_base"
ESTIMATE = "estimate: ceil(bytes / 3.2)"
KIND_OF_LAYER = {
    "law": "law", "state": "state", "log": "agenda", "plan": "plan", "research": "research", "loose": "other",
}


@dataclass(frozen=True)
class Found:
    """A file the walk found, before it is read. `excluded` is decided by its name alone."""

    id: str
    root: str
    notebook: str
    relpath: str
    path: Path
    layer: str
    file_kind: str
    agent_origin: str | None
    excluded: str | None


def path_key(path: Path | str) -> str:
    """How two spellings of one path compare on this system (case is ignored on Windows)."""
    return os.path.normcase(os.path.normpath(str(path)))


def file_name(relpath: str) -> str:
    return relpath.rsplit("/", 1)[-1]


def file_kind(relpath: str, layer: str) -> str:
    """The kind of a notebook file, by its name first and then by its layer."""
    name = file_name(relpath).casefold()
    if name == "skill.md":
        return "skill"
    if name in INSTRUCTION_NAMES:
        return "instructions"
    if name == "00-index.md":
        return "index"
    return KIND_OF_LAYER[layer]


# --- walking ---------------------------------------------------------------------


def _walk(top: Path, problems: list[dict[str, Any]]) -> Iterator[Path]:
    """Every file under `top`. Ignored folders are skipped and links to folders are not followed."""
    stack = [top]
    while stack:
        folder = stack.pop()
        try:
            with os.scandir(folder) as listing:
                entries = list(listing)
        except OSError as exc:
            problems.append({"problem": "unlisted_folder", "path": folder.as_posix(), "error": type(exc).__name__})
            continue
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name.casefold() not in IGNORED_DIRS:
                        stack.append(Path(entry.path))
                elif entry.is_file():
                    yield Path(entry.path)
            except OSError:
                continue


def _child(parent: Path, name: str) -> Path | None:
    """The entry of `parent` called `name`, with its real spelling; case is ignored, as patterns do."""
    if name in ("", "."):
        return parent
    if name == ".." or name.casefold() in IGNORED_DIRS:
        return None
    try:
        with os.scandir(parent) as listing:
            names = [entry.name for entry in listing]
    except OSError:
        return None
    if name in names:
        return parent / name
    same = sorted(n for n in names if n.casefold() == name.casefold())
    return parent / same[0] if same else None


def _notebook_files(profile: Profile, problems: list[dict[str, Any]]) -> dict[str, Path]:
    """Files under the root that the include patterns take, by relpath.

    Each pattern is walked from its literal start (`_memoria/**/*.md` walks only
    `_memoria/`), so a root that holds much more than the notebook stays cheap.
    `profile.includes` still decides every file.
    """
    files: dict[str, Path] = {}
    for pattern in profile.include:
        parts = pattern.replace("\\", "/").strip("/").split("/")
        base: Path | None = profile.root
        for part in parts:
            if "*" in part or "?" in part:
                break
            base = _child(base, part)
            if base is None:
                break
        if base is None:
            continue
        candidates = _walk(base, problems) if base.is_dir() else iter((base,))
        for path in candidates:
            relpath = path.relative_to(profile.root).as_posix()
            if relpath not in files and profile.includes(relpath):
                files[relpath] = path
    return files


def discover(ws: Workspace, profiles: dict[str, Profile], problems: list[dict[str, Any]]) -> list[Found]:
    """Every file of every notebook, extra file and agent memory, sorted by id."""
    found: dict[str, Found] = {}

    def add(item: Found) -> None:
        if item.id in found:
            other = found[item.id]
            raise ProfileError(f"two files get the same id {item.id}: {other.root}/{other.relpath} and {item.root}/{item.relpath}")
        found[item.id] = item

    names = {entry.name for entry in ws.all_notebooks()}
    for memory in ws.agent_memory:
        if memory.name in names:
            raise ProfileError(f"{ws.source}: agent memory {memory.name!r} has the name of a notebook; give it another name")

    for entry in ws.all_notebooks():
        profile = profiles[entry.name]
        if not profile.root.is_dir():
            raise ProfileError(f"{profile.source}: root {profile.root.as_posix()} is not a folder")
        walked = set()
        for relpath, path in _notebook_files(profile, problems).items():
            walked.add(path_key(path))
            add(_notebook_file(entry.name, profile, relpath, path))
        for extra in profile.extra:
            if path_key(extra.path) in walked:
                continue
            if not extra.path.is_file():
                problems.append({"problem": "missing_extra", "root": entry.name, "relpath": extra.relpath})
                continue
            add(_notebook_file(entry.name, profile, extra.relpath, extra.path))

    for memory in ws.agent_memory:
        if not memory.path.is_dir():
            problems.append({"problem": "missing_memory", "root": memory.name, "path": memory.path.as_posix()})
            continue
        for path in _walk(memory.path, problems):
            if path.suffix.casefold() != ".md":
                continue
            relpath = path.relative_to(memory.path).as_posix()
            add(Found(
                id=source_id(memory.name, relpath), root=memory.name, notebook="ambiguous", relpath=relpath,
                path=path, layer=memory.layer, file_kind="memory", agent_origin=memory.agent or None,
                excluded="secret" if memory.is_excluded(relpath) else None,
            ))
    return [found[key] for key in sorted(found)]


def _notebook_file(root: str, profile: Profile, relpath: str, path: Path) -> Found:
    layer = profile.layer_of(relpath)
    if profile.is_excluded(relpath):
        excluded: str | None = "secret"
    elif profile.is_catalog_only(relpath):
        excluded = "third_party"
    else:
        excluded = None
    return Found(
        id=source_id(root, relpath), root=root, notebook=profile.notebook, relpath=relpath, path=path,
        layer=TIER_OF_LAYER[layer], file_kind=file_kind(relpath, layer), agent_origin=None, excluded=excluded,
    )


# --- reading -----------------------------------------------------------------------


def load_encoding() -> Any:
    """The o200k_base encoding, or None when tiktoken is missing or cannot load it (offline, no cache)."""
    try:
        import tiktoken  # type: ignore[import-untyped]

        return tiktoken.get_encoding(TOKENIZER)
    except Exception:  # noqa: BLE001 - any failure means: estimate instead
        return None


def estimate_tokens(size: int) -> int:
    """ceil(bytes / 3.2), in whole numbers: bytes / 3.2 is bytes * 5 / 16."""
    return (size * 5 + 15) // 16


def describe(found: Found, encoding: Any, problems: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str | None]:
    """The `source` record of one file and its text (None when it was not read).

    Tokens are counted on the text a reader sees: UTF-8, line ends as `\\n`.
    `read_mode`, `weight_class`, `links` and `duplicate_of` are filled later,
    when the whole workspace is known.
    """
    try:
        stat = found.path.stat()
    except OSError as exc:
        problems.append({"problem": "vanished", "root": found.root, "relpath": found.relpath, "error": type(exc).__name__})
        return None, None
    record: dict[str, Any] = {
        "kind": "source", "id": found.id, "root": found.root, "notebook": found.notebook,
        "relpath": found.relpath, "path": found.path.as_posix(), "sha256": NO_CONTENT_SHA,
        "bytes": stat.st_size, "tokens": 0, "words": 0, "layer": found.layer, "file_kind": found.file_kind,
        "read_mode": "unreached", "weight_class": "heavy", "agent_origin": found.agent_origin,
        "mtime": datetime.fromtimestamp(stat.st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "duplicate_of": None, "links": [], "excluded": found.excluded, "tokens_estimated": False,
    }
    if found.excluded == "secret":
        return record, None
    try:
        data = found.path.read_bytes()
    except OSError as exc:
        # The contract has no "unreadable" reason: a file that cannot be read is
        # kept out like a binary one, and the summary says why.
        record["excluded"] = "binary"
        problems.append({"problem": "unreadable", "root": found.root, "relpath": found.relpath, "error": type(exc).__name__})
        return record, None
    record["sha256"] = hashlib.sha256(data).hexdigest()
    record["bytes"] = len(data)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        if b"\x00" in data:  # not UTF-8 and holds zero bytes: not a text file
            record["excluded"] = "binary"
            return record, None
        text = data.decode("utf-8", errors="replace")
        problems.append({"problem": "not_utf8", "root": found.root, "relpath": found.relpath})
    if "\x00" in text:  # valid UTF-8 with a stray zero byte: still a note, but a packer should know
        problems.append({"problem": "nul_byte", "root": found.root, "relpath": found.relpath})
    text = text.lstrip("﻿").replace("\r\n", "\n")
    if encoding is None:
        record["tokens"], record["tokens_estimated"] = estimate_tokens(len(data)), True
    else:
        record["tokens"] = len(encoding.encode_ordinary(text))
    record["words"] = word_count(text)
    return record, text


def mark_duplicates(records: dict[str, dict[str, Any]]) -> None:
    """`duplicate_of`: the id of the first file (by id) with the same bytes. Unread files never match."""
    first: dict[str, str] = {}
    for key in sorted(records):
        record = records[key]
        if record["sha256"] == NO_CONTENT_SHA:
            continue
        if record["sha256"] in first:
            record["duplicate_of"] = first[record["sha256"]]
        else:
            first[record["sha256"]] = key
