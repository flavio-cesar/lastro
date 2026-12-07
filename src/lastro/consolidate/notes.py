"""The notes of the agent memories: walk, read and parse. Only reads.

A memory folder is walked for `*.md`. Three kinds of folder are never
entered, so their files are not even listed: a folder the memory excludes in
the workspace, a folder named `segredos` (whatever the workspace says) and
the folders only tools write (.git, node_modules, .obsidian, .relate). A note
the memory marks catalog-only is read, to copy and hash it, and kept apart:
it becomes no node.

A note is read once, as bytes. Its text is those bytes as UTF-8 (a byte that
is not UTF-8 becomes U+FFFD), without a byte order mark and with `\\n` line
ends. The same decoding serves the node's `original_text`, the frozen copy's
check and the proof, so the three always compare the same words.

Parsing reuses the frontmatter reading of the v1 importer
(`lastro.importers.claude_memory`): `name`, `description` and `type`. A note
with no frontmatter takes its first heading as title.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from lastro.importers import claude_memory
from lastro.inventory.scan import IGNORED_DIRS
from lastro.pairs.candidates import plain
from lastro.schema.contracts import normalize_text, source_id, strip_markdown
from lastro.schema.profile import AgentMemory, Workspace, match_glob

NEVER_ENTER = frozenset({"segredos"})
INDEX_NAME = "MEMORY.md"
INDEX_MAX_LINES = 200  # Claude Code loads at most this many lines of MEMORY.md
INDEX_MAX_BYTES = 25_000  # ... or this many bytes, whichever comes first

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MODIFIED = re.compile(r"(?m)^\s*modified:\s*[\"']?(\d{4}-\d{2}-\d{2})")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

MONTHS = {
    "jan": 1, "fev": 2, "feb": 2, "mar": 3, "abr": 4, "apr": 4, "mai": 5, "may": 5, "jun": 6, "jul": 7,
    "ago": 8, "aug": 8, "set": 9, "sep": 9, "out": 10, "oct": 10, "nov": 11, "dez": 12, "dec": 12,
}
_ISO = re.compile(r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)")
_DMY = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})(?![\d/])")
_DM = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])")
_DMON = re.compile(r"(?<![a-z0-9])(\d{1,2})(" + "|".join(MONTHS) + r")(\d{2})?(?![a-z])")

# A choice written down: a project note with one of these and a date in its text is a Decision.
DECISION_RE = re.compile(
    r"\b(decid\w*|decisao|decisoes|escolh\w*|opt(ou|amos|ei|aram)|ficou (definido|combinado|decidido)"
    r"|decided|decision\w*|chose|chosen)\b"
)
_QUOTED = re.compile(r"[\"“«]([^\"“”«»\n]{3,400})[\"”»]")


@dataclass
class Note:
    """One note of an agent memory, read and parsed."""

    memory: str
    agent: str
    memory_kind: str
    relpath: str
    path: Path
    sid: str
    layer: str = "T1"
    catalog_only: bool = False
    problem: str = ""  # set when the note could not be read
    data: bytes = b""
    sha256: str = ""
    size: int = 0
    mtime: str = ""
    mtime_ns: int = 0
    text: str = ""
    declared_type: str = ""
    note_kind: str = "other"
    name: str = ""
    description: str = ""
    title: str = ""
    body: str = ""
    lead: str = ""
    lead_line: int = 1
    lead_lines: int = 1
    modified: str | None = None
    text_dates: list[str] = field(default_factory=list)

    @property
    def ref(self) -> str:
        """How the ledger and the graph name the note: memory name, then the path inside it."""
        return f"{self.memory}/{self.relpath}"

    @property
    def stem(self) -> str:
        name = self.relpath.rsplit("/", 1)[-1]
        return name[:-3] if name.casefold().endswith(".md") else name

    @property
    def is_index(self) -> bool:
        return self.memory_kind == "claude-memory" and self.relpath == INDEX_NAME

    @property
    def line_count(self) -> int:
        return max(1, len(self.text.splitlines()))


# --- walking ----------------------------------------------------------------------------


def _dir_excluded(memory: AgentMemory, reldir: str) -> bool:
    """A folder is pruned when its name is never entered or when every file in it would be excluded."""
    name = reldir.rsplit("/", 1)[-1]
    if name.casefold() in IGNORED_DIRS or name.casefold() in NEVER_ENTER:
        return True
    probe = f"{reldir}/x.md"
    return any(match_glob(probe, pattern) for pattern in memory.exclude)


def walk(memory: AgentMemory) -> tuple[list[str], dict[str, Any]]:
    """The `.md` notes of one memory folder (relpaths, sorted) and what was left out, by count."""
    found: list[str] = []
    info: dict[str, Any] = {"pruned_folders": 0, "excluded_notes": 0, "other_files": 0, "problems": []}
    if not memory.path.is_dir():
        info["problems"].append({"problem": "missing_memory", "memory": memory.name})
        return found, info
    stack = [""]
    while stack:
        reldir = stack.pop()
        folder = memory.path / reldir if reldir else memory.path
        try:
            with os.scandir(folder) as listing:
                entries = sorted(listing, key=lambda e: e.name)
        except OSError as exc:
            info["problems"].append({"problem": "unlisted_folder", "memory": memory.name, "folder": reldir, "error": type(exc).__name__})
            continue
        for entry in entries:
            rel = f"{reldir}/{entry.name}" if reldir else entry.name
            try:
                if entry.is_dir(follow_symlinks=False):
                    if _dir_excluded(memory, rel):
                        info["pruned_folders"] += 1
                    else:
                        stack.append(rel)
                    continue
                if not entry.is_file():
                    continue
            except OSError:
                continue
            if not entry.name.casefold().endswith(".md"):
                info["other_files"] += 1
            elif memory.is_excluded(rel):
                info["excluded_notes"] += 1
            else:
                found.append(rel)
    return sorted(found), info


# --- reading ------------------------------------------------------------------------------


def decode(data: bytes) -> str:
    """The text of a note as every step compares it."""
    text = data.decode("utf-8", errors="replace")
    return text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")


def read(memory: AgentMemory, relpath: str) -> Note:
    path = memory.path / relpath
    note = Note(
        memory=memory.name, agent=memory.agent, memory_kind=memory.kind, relpath=relpath, path=path,
        sid=source_id(memory.name, relpath), layer=memory.layer, catalog_only=memory.is_catalog_only(relpath),
    )
    try:
        stat = path.stat()
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        note.problem = f"could not be read ({type(exc).__name__})"
        return note
    note.data = data
    note.sha256 = hashlib.sha256(data).hexdigest()
    note.size = len(data)
    note.mtime_ns = stat.st_mtime_ns
    note.mtime = datetime.fromtimestamp(stat.st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    note.text = decode(data)
    parse_into(note)
    return note


def collect(ws: Workspace) -> tuple[list[Note], dict[str, dict[str, Any]]]:
    """Every note of every agent memory of the workspace, sorted by memory and path."""
    notes: list[Note] = []
    summary: dict[str, dict[str, Any]] = {}
    for memory in ws.agent_memory:
        relpaths, info = walk(memory)
        info["notes"] = len(relpaths)
        summary[memory.name] = info
        notes += [read(memory, relpath) for relpath in relpaths]
    return notes, summary


# --- parsing ------------------------------------------------------------------------------


def split_frontmatter(text: str) -> tuple[str, str, int]:
    """(frontmatter, body, line number where the body starts), as the v1 importer splits it."""
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            after = text.find("\n", end + 4)
            rest = "" if after == -1 else text[after + 1:]
            return text[4:end], rest, text[: len(text) - len(rest)].count("\n") + 1
    return "", text, 1


def plain_line(text: str) -> str:
    """One line of words: no Markdown emphasis, wikilink brackets or list and heading marks."""
    line = " ".join(claude_memory._plain(strip_markdown(text)).split())
    return re.sub(r"^(?:[#>*+\-]+|\d+[.)])\s+", "", line).strip()


def parse_into(note: Note) -> None:
    frontmatter, body, start = split_frontmatter(note.text)
    kind = claude_memory._TYPE.search(frontmatter)
    note.declared_type = kind.group(1).lower() if kind else ""
    fields = {key: claude_memory._unquote(value) for key, value in claude_memory._FIELD.findall(frontmatter)}
    note.name = fields.get("name", "")
    note.description = fields.get("description", "")
    modified = _MODIFIED.search(frontmatter)
    note.modified = modified.group(1) if modified else None
    note.body = body
    if note.is_index:
        note.note_kind = "index"
    elif note.catalog_only:
        note.note_kind = "third_party"
    else:
        note.note_kind = note.declared_type or "other"
    # the lead: the first paragraph that holds words and is not only a heading
    lines = body.split("\n")
    heading = ""
    index = 0
    while index < len(lines):
        if not lines[index].strip():
            index += 1
            continue
        first = index
        while index < len(lines) and lines[index].strip():
            index += 1
        paragraph = lines[first:index]
        match = _HEADING.match(paragraph[0])
        if match and len(paragraph) == 1:
            heading = heading or plain_line(match.group(1))
            continue
        if match:
            heading = heading or plain_line(match.group(1))
            paragraph, first = paragraph[1:], first + 1
        if not any(ch.isalnum() for ch in "".join(paragraph)):
            continue
        note.lead = clean("\n".join(paragraph))
        note.lead_line = start + first
        note.lead_lines = len(paragraph)
        break
    if not note.lead:
        note.lead = note.description or heading or note.stem
        note.lead_line, note.lead_lines = start, 1
    note.title = note.description or heading or plain_line(note.lead) or note.stem
    note.text_dates = find_dates(" ".join((note.stem, note.name, note.description, body)), reference_date(note))


def clean(text: str) -> str:
    """A text Relate keeps as it is: no control characters but line ends and tabs, no edge blanks."""
    return _CONTROL.sub("", text).strip()


# --- dates -------------------------------------------------------------------------------


def reference_date(note: Note) -> date:
    """What a date written without a year is read against: the note's own modified date, else its file date."""
    for value in (note.modified, note.mtime[:10]):
        try:
            return date.fromisoformat(value or "")
        except ValueError:
            continue
    return date.today()


def _infer_year(day: int, month: int, ref: date) -> date | None:
    try:
        found = date(ref.year, month, day)
    except ValueError:
        return None
    if found > ref + timedelta(days=31):  # "15/12" in a note written in January is last December
        try:
            found = date(ref.year - 1, month, day)
        except ValueError:
            return None
    return found


def find_dates(text: str, ref: date) -> list[str]:
    """Every date written in the text, as ISO, sorted. DD/MM and 15jul take their year from `ref`."""
    flat = plain(text)
    found: set[date] = set()
    for y, m, d in _ISO.findall(flat):
        try:
            found.add(date(int(y), int(m), int(d)))
        except ValueError:
            pass
    for d, m, y in _DMY.findall(flat):
        year = int(y) + 2000 if len(y) == 2 else int(y)
        try:
            found.add(date(year, int(m), int(d)))
        except ValueError:
            pass
    for d, m in _DM.findall(flat):
        if 1 <= int(m) <= 12:
            value = _infer_year(int(d), int(m), ref)
            if value:
                found.add(value)
    for d, mon, y in _DMON.findall(flat):
        if y:
            try:
                found.add(date(2000 + int(y), MONTHS[mon], int(d)))
            except ValueError:
                pass
        else:
            value = _infer_year(int(d), MONTHS[mon], ref)
            if value:
                found.add(value)
    return sorted(day.isoformat() for day in found)


def note_date(note: Note) -> str | None:
    """The newest date the note's text records, not after the note was last written (a deadline is not its date)."""
    ref = reference_date(note).isoformat()
    past = [d for d in note.text_dates if d <= ref]
    return past[-1] if past else None


def fallback_date(note: Note) -> str | None:
    return note.modified or (note.mtime[:10] or None)


# --- what the text says -------------------------------------------------------------------


def is_decision(note: Note) -> bool:
    """A project note that writes down a dated choice."""
    return bool(note_date(note)) and bool(DECISION_RE.search(plain(note.body)))


def owner_words(note: Note, aliases: tuple[str, ...]) -> bool:
    """The note quotes someone in quotation marks (three words or more) and names the owner.

    With no alias configured, a quotation of three words or more is enough.
    """
    quoted = any(len(m.group(1).split()) >= 3 for m in _QUOTED.finditer(note.body))
    if not quoted:
        return False
    if not aliases:
        return True
    flat = f" {' '.join(re.findall(r'[a-z0-9]+', plain(note.text)))} "
    return any(f" {alias} " in flat for alias in aliases)


def sentences(text: str) -> list[str]:
    """Every sentence of a text, normalized: one per line part ended by . ! or ?. Empty parts are dropped."""
    out = []
    for line in text.split("\n"):
        for part in _SENTENCE_END.split(line):
            value = normalize_text(part)
            if value:
                out.append(value)
    return out
