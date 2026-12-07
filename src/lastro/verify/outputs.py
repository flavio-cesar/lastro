"""The output of one reader, read line by line.

Where it is. A reader writes one new file per batch, in a folder named after
the pack: `<outputs>/<platform>/<pack id>/out-001.jsonl`, `out-002.jsonl`, ...
(three digits). The files are read in numeric order, as one file. A number
missing between out-001 and the last one is reported; a file in the folder
whose name is not `out-NNN.jsonl` is not read and is reported. The older
layout, one file `<outputs>/<platform>/<pack id>.jsonl`, still works, and so
do both without the platform folder.

What is in it. JSON Lines: `claim`, `card` and `batch_done` records, every one
carrying the pack it belongs to. Each line is either valid (it parses, is one
of those three kinds, passes `contracts.validate` and names the right pack) or
invalid with a reason code and a sentence:

    not_utf8           the bytes of the line are not UTF-8
    not_json           the line does not parse as JSON
    not_reader_record  it parses, but is not a claim, card or batch_done
    invalid_record     the contract refuses it (missing, wrong or invented field)
    wrong_pack         a valid record that names another pack

Every record and every invalid line keeps its file name and its line number in
that file. Blank lines are skipped. Nothing here checks quotes or sources: that
needs the inventory, and is done by `run.py`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lastro.schema.contracts import validate

READER_KINDS = ("claim", "card", "batch_done")
BATCH_FILE_RE = re.compile(r"^out-(\d{3})\.jsonl$")
_TEXT_LIMIT = 300

Located = tuple[str, int, dict[str, Any]]  # file name, line number in that file, record


@dataclass
class OutputFiles:
    """Where the output of one pack is: the files to read, in order, and what is odd about them."""

    location: Path  # the pack's folder, or its single file
    files: list[Path]
    missing_batch_files: list[str] = field(default_factory=list)  # out-NNN.jsonl absent before the last one
    ignored: list[Path] = field(default_factory=list)  # in the folder, but not out-NNN.jsonl


def batch_files(folder: Path) -> OutputFiles:
    numbered: dict[int, Path] = {}
    ignored = []
    for entry in sorted(folder.iterdir()):
        match = BATCH_FILE_RE.match(entry.name)
        if match and entry.is_file():
            numbered[int(match.group(1))] = entry
        else:
            ignored.append(entry)
    order = sorted(numbered)
    last = order[-1] if order else 0
    missing = [f"out-{n:03d}.jsonl" for n in range(1, last + 1) if n not in numbered]
    return OutputFiles(folder, [numbered[n] for n in order], missing, ignored)


def locate_output(outputs: Path, platform: str, pack: str) -> tuple[OutputFiles | None, list[str]]:
    """The output of a pack (None: not there yet), and warnings about what was found."""
    warnings: list[str] = []
    found: list[OutputFiles] = []
    for base in (outputs / platform, outputs):
        folder, single = base / pack, base / f"{pack}.jsonl"
        if folder.is_dir():
            batch = batch_files(folder)
            warnings += [f"pack {pack}: {path} is not an out-NNN.jsonl batch file and was not read" for path in batch.ignored]
            if batch.files:
                found.append(batch)
            else:
                warnings.append(f"pack {pack}: the folder {folder} holds no batch file yet")
        if single.is_file():
            found.append(OutputFiles(single, [single]))
    for other in found[1:]:
        warnings.append(f"pack {pack}: {other.location} was not read; {found[0].location} was")
    return (found[0] if found else None), warnings


def candidate_paths(outputs: Path, platform: str, pack: str) -> set[Path]:
    """Every file `locate_output` looks at or warns about for a pack: none of them is an orphan."""
    paths = set()
    for base in (outputs / platform, outputs):
        paths.add((base / f"{pack}.jsonl").resolve())
        if (base / pack).is_dir():
            paths.update(p.resolve() for p in (base / pack).rglob("*"))
    return paths


@dataclass
class ReaderOutput:
    files: list[Path]
    pack: str
    lines: int = 0  # lines that are not blank
    claims: list[Located] = field(default_factory=list)
    cards: list[Located] = field(default_factory=list)
    batches: list[Located] = field(default_factory=list)
    invalid: list[dict[str, Any]] = field(default_factory=list)  # file, line, reason, detail, kind, source, record or text

    @property
    def valid(self) -> int:
        return len(self.claims) + len(self.cards) + len(self.batches)


def _invalid(name: str, number: int, reason: str, detail: str, record: Any = None, text: str | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {"file": name, "line": number, "reason": reason, "detail": detail}
    if isinstance(record, dict):
        item["kind"] = record.get("kind") if isinstance(record.get("kind"), str) else None
        item["source"] = record.get("source") if isinstance(record.get("source"), str) else None
        item["record"] = record
    else:
        item["kind"] = item["source"] = None
        item["text"] = (text or "")[:_TEXT_LIMIT]
    return item


def read_output(files: str | Path | list[Path], pack: str) -> ReaderOutput:
    """Every line of a pack's output files, in order, as valid records by kind and invalid lines with the reason."""
    paths = [Path(files)] if isinstance(files, (str, Path)) else [Path(p) for p in files]
    out = ReaderOutput(files=paths, pack=pack)
    for path in paths:
        _read_file(path, out)
    return out


def _read_file(path: Path, out: ReaderOutput) -> None:
    name, pack = path.name, out.pack
    data = path.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    for number, raw in enumerate(data.split(b"\n"), 1):
        raw = raw.rstrip(b"\r")
        if not raw.strip():
            continue
        out.lines += 1
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            out.invalid.append(_invalid(name, number, "not_utf8", "the line is not UTF-8 text", text=raw.decode("utf-8", "replace")))
            continue
        try:
            record = json.loads(text)
        except ValueError as exc:
            where = f" (line {exc.lineno}, column {exc.colno})" if isinstance(exc, json.JSONDecodeError) else ""
            out.invalid.append(_invalid(name, number, "not_json", f"the line is not JSON: {getattr(exc, 'msg', exc)}{where}", text=text))
            continue
        if not isinstance(record, dict):
            out.invalid.append(_invalid(name, number, "invalid_record", "the record is not a JSON object", text=text))
            continue
        kind = record.get("kind")
        if kind not in READER_KINDS:
            out.invalid.append(_invalid(name, number, "not_reader_record", f"kind {kind!r} is not something a reader writes (claim, card, batch_done)", record))
            continue
        problems = validate(record)
        wrong_pack = isinstance(record.get("pack"), str) and record["pack"] != pack
        if wrong_pack:
            problems.append(f"pack is {record['pack']!r}, but this file belongs to pack {pack!r}")
        if problems:
            reason = "wrong_pack" if wrong_pack and len(problems) == 1 else "invalid_record"
            out.invalid.append(_invalid(name, number, reason, "; ".join(problems), record))
            continue
        {"claim": out.claims, "card": out.cards, "batch_done": out.batches}[kind].append((name, number, record))
