"""Text edits on one source file, and the diff that shows them. Pure: text in, text out.

Three operations, none of which removes a line:

    mark     append a marker to the end of a line (before any trailing spaces)
    replace  put new words in place of an old sentence written once, as is, on one line
    insert   add a new line right below a line, with the same indentation and list mark

Lines are counted as the verifier counts them (`str.splitlines`), and every
line keeps its own ending, so a file with CRLF stays CRLF and the bytes Lastro
did not touch stay the same.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from lastro.schema.contracts import normalize_text, strip_markdown

BOM = "﻿"
_LEAD = re.compile(r"^(\s*(?:>\s*)*(?:[-*+]\s+)?)")
_TRAIL = re.compile(r"^(.*?)(\s*)$", re.S)


@dataclass(frozen=True)
class Op:
    kind: str  # mark | replace | insert
    line: int  # 1-based, in the file as read
    text: str  # the marker, the new words, or the new line
    old: str | None = None  # replace: the words that go


def split(text: str) -> list[str]:
    return text.splitlines(keepends=True)


def body(line: str) -> str:
    """A line without its ending."""
    return line.rstrip("\r\n\x0b\x0c\x1c\x1d\x1e\x85  ")


def _ending(line: str) -> str:
    return line[len(body(line)):]


def decode(data: bytes) -> tuple[str, bool]:
    """The text of a file and whether it started with a byte order mark."""
    text = data.decode("utf-8")
    if text.startswith(BOM):
        return text[1:], True
    return text, False


def encode(text: str, bom: bool) -> bytes:
    return ((BOM if bom else "") + text).encode("utf-8")


def quote_on(lines: list[str], first: int, last: int, quote: str) -> bool:
    """The quote is on these lines: same words in order (`normalize_text`), or the same once Markdown is set aside."""
    if first < 1 or last < first or last > len(lines):
        return False
    span = " ".join(body(line) for line in lines[first - 1:last])
    strict = normalize_text(quote)
    if strict and strict in normalize_text(span):
        return True
    loose = normalize_text(strip_markdown(quote))
    return bool(loose) and loose in normalize_text(strip_markdown(span))


def verbatim_line(lines: list[str], first: int, last: int, words: str) -> int | None:
    """The one line of the span that holds these words exactly once, as written."""
    hits = [n for n in range(max(first, 1), min(last, len(lines)) + 1) if body(lines[n - 1]).count(words) == 1]
    return hits[0] if len(hits) == 1 and words.strip() else None


def apply_ops(text: str, ops: list[Op]) -> tuple[str, list[int]]:
    """The new text and where the inserted lines are (1-based, in the new text, in order)."""
    lines = split(text)
    eol = "\r\n" if "\r\n" in text else "\n"
    inserted: list[int] = []
    offset = 0
    order = {"mark": 0, "replace": 1, "insert": 2}  # on one line, an insert goes last: it moves what follows
    for op in sorted(ops, key=lambda o: (o.line, order.get(o.kind, 3))):
        index = op.line - 1 + offset
        if not 0 <= index < len(lines):
            raise ValueError(f"line {op.line} is not in the file")
        line = lines[index]
        content, ending = body(line), _ending(line)
        if op.kind == "mark":
            head, tail = _TRAIL.match(content).groups()
            lines[index] = head + op.text + tail + ending
        elif op.kind == "replace":
            if not op.old or content.count(op.old) != 1:
                raise ValueError(f"line {op.line} does not hold the old words exactly once")
            lines[index] = content.replace(op.old, op.text) + ending
        elif op.kind == "insert":
            lead = _LEAD.match(content).group(1)
            if not ending:  # the last line of a file with no final line end
                lines[index] = content + eol
                new = lead + op.text
            else:
                new = lead + op.text + ending
            lines.insert(index + 1, new)
            inserted.append(index + 2)
            offset += 1
        else:
            raise ValueError(f"unknown edit '{op.kind}'")
    return "".join(lines), inserted


def shift(line: int, inserted: list[int]) -> int:
    """Where a line of the file as read is after lines were inserted (positions in order)."""
    for position in inserted:
        if line >= position:
            line += 1
    return line


def diff(old: str, new: str, label: str, context: int = 2) -> str:
    """A unified diff, one line per file line, without line ends."""
    a = [body(line) for line in split(old)]
    b = [body(line) for line in split(new)]
    return "\n".join(difflib.unified_diff(a, b, fromfile=f"a/{label}", tofile=f"b/{label}", lineterm="", n=context))
