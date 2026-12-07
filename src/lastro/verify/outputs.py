"""One reader output file, read line by line.

A reader writes JSON Lines: `claim`, `card` and `batch_done` records, every one
carrying the pack it belongs to. Each line is either valid (it parses, is one
of those three kinds, passes `contracts.validate` and names the right pack) or
invalid with a reason code and a sentence:

    not_utf8           the bytes of the line are not UTF-8
    not_json           the line does not parse as JSON
    not_reader_record  it parses, but is not a claim, card or batch_done
    invalid_record     the contract refuses it (missing, wrong or invented field)
    wrong_pack         a valid record that names another pack

Blank lines are skipped. Nothing here checks quotes or sources: that needs the
inventory, and is done by `run.py`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lastro.schema.contracts import validate

READER_KINDS = ("claim", "card", "batch_done")
_TEXT_LIMIT = 300


@dataclass
class ReaderOutput:
    path: Path
    pack: str
    lines: int = 0  # lines that are not blank
    claims: list[tuple[int, dict[str, Any]]] = field(default_factory=list)  # (line number, record)
    cards: list[tuple[int, dict[str, Any]]] = field(default_factory=list)
    batches: list[tuple[int, dict[str, Any]]] = field(default_factory=list)
    invalid: list[dict[str, Any]] = field(default_factory=list)  # line, reason, detail, kind, source, record or text

    @property
    def valid(self) -> int:
        return len(self.claims) + len(self.cards) + len(self.batches)


def _invalid(number: int, reason: str, detail: str, record: Any = None, text: str | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {"line": number, "reason": reason, "detail": detail}
    if isinstance(record, dict):
        item["kind"] = record.get("kind") if isinstance(record.get("kind"), str) else None
        item["source"] = record.get("source") if isinstance(record.get("source"), str) else None
        item["record"] = record
    else:
        item["kind"] = item["source"] = None
        item["text"] = (text or "")[:_TEXT_LIMIT]
    return item


def read_output(path: str | Path, pack: str) -> ReaderOutput:
    """Every line of one reader output, sorted into valid records by kind and invalid lines with the reason."""
    path = Path(path)
    out = ReaderOutput(path=path, pack=pack)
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
            out.invalid.append(_invalid(number, "not_utf8", "the line is not UTF-8 text", text=raw.decode("utf-8", "replace")))
            continue
        try:
            record = json.loads(text)
        except ValueError as exc:
            where = f" (line {exc.lineno}, column {exc.colno})" if isinstance(exc, json.JSONDecodeError) else ""
            out.invalid.append(_invalid(number, "not_json", f"the line is not JSON: {getattr(exc, 'msg', exc)}{where}", text=text))
            continue
        if not isinstance(record, dict):
            out.invalid.append(_invalid(number, "invalid_record", "the record is not a JSON object", text=text))
            continue
        kind = record.get("kind")
        if kind not in READER_KINDS:
            out.invalid.append(_invalid(number, "not_reader_record", f"kind {kind!r} is not something a reader writes (claim, card, batch_done)", record))
            continue
        problems = validate(record)
        wrong_pack = isinstance(record.get("pack"), str) and record["pack"] != pack
        if wrong_pack:
            problems.append(f"pack is {record['pack']!r}, but this file belongs to pack {pack!r}")
        if problems:
            reason = "wrong_pack" if wrong_pack and len(problems) == 1 else "invalid_record"
            out.invalid.append(_invalid(number, reason, "; ".join(problems), record))
            continue
        {"claim": out.claims, "card": out.cards, "batch_done": out.batches}[kind].append((number, record))
    return out
