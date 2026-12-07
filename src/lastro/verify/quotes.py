"""The quote checker: is the quote of a claim really in its source file?

No model and no fuzzy matching. A claim passes when its quote is in the file
it names, by these rules:

- word for word. Only whitespace (any run of spaces and line breaks is one
  space) and the kind of quotation mark are ignored, through
  `contracts.normalize_text` on both sides. Case and accents count;
- whole words: the quote cannot start or end inside a word ("gente" is not in
  "agente", "tex" is not in "texto");
- a line number copied from the pack (`0042| `) is removed before comparing;
- a quote of fewer than `MIN_QUOTE_WORDS` words passes only when it is a whole
  sentence of the source: a whole line without its list, heading, table, quote,
  checkbox, link or bold markers, a table cell, or a stretch closed by the start
  or end of a line or by . ! ? ; : followed by a space. A sentence wrapped over
  several lines of one paragraph counts too. Decoration at the edges (emoji,
  quotation marks, brackets, the closing period) is not part of the comparison;
- a quote found away from the lines the claim gives (by more than
  `LINE_MARGIN` lines) still passes, and `line_fix` carries the right lines;
- a quote found more than once takes the occurrence nearest the given lines;
- only when the strict match fails: the same comparison with the Markdown
  emphasis and code markers (`**`, `__`, backticks, `*one word*`) taken out of
  both sides. Words, their order, case and accents still count. Such a claim
  passes with `markdown_relaxed` set, and the run counts it apart, so the
  strict rate stays visible. (Pilot of 2026-12-07: 9 of the 10 quotes a reader
  "invented" had only dropped a bold or a backtick; the tenth was real.)

Lines are numbered as `str.splitlines()` numbers them, from 1. The packer
numbers the lines of a pack the same way.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from dataclasses import dataclass
from typing import Any

from lastro.schema.contracts import MIN_QUOTE_WORDS, normalize_text, strip_markdown, word_count

LINE_MARGIN = 2

# "0042| " at the start of a line of the quote: the pack's own numbering.
_NUMBER_AT_START = re.compile(r"(?m)^[ \t]*\d{1,6}\| ?")
# The same prefix inside the quote, when the reader joined numbered lines with a space.
_NUMBER_INSIDE = re.compile(r"(?<=\s)\d{4,6}\| ?")

_HEADING = re.compile(r"^#{1,6}(?:\s+|$)")
_LIST_ITEM = re.compile(r"^(?:[-*+]|\d{1,3}[.)])\s+")
_CHECKBOX = re.compile(r"^\[[ xX]\]\s+")
_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_SENTENCE_END = re.compile(r"[.!?;:]+(?=\s|$)")


def _is_word(ch: str) -> bool:
    return unicodedata.category(ch)[0] in "LNM"


def _core(text: str) -> str:
    """The text without decoration at its edges: emoji, quotation marks, brackets, final period."""
    i, j = 0, len(text)
    while i < j and not _is_word(text[i]):
        i += 1
    while j > i and not _is_word(text[j - 1]):
        j -= 1
    return text[i:j]


def _clean(text: str) -> tuple[str, str]:
    """One line without its Markdown markers, and what kind of line it is."""
    s = normalize_text(text)
    kind = "plain"
    while s.startswith(">"):
        s = s[1:].lstrip()
        kind = "quote"
    heading = _HEADING.match(s)
    if heading:
        kind, s = "heading", s[heading.end():]
    elif s.startswith("|"):
        kind = "table"
    else:
        item = _LIST_ITEM.match(s)
        if item:
            kind, s = "list", s[item.end():]
        box = _CHECKBOX.match(s)
        if box:
            s = s[box.end():]
    return kind, _LINK.sub(r"\1", s).replace("**", "").strip()


def _pieces(parts: list[tuple[int, str]]) -> list[tuple[str, int, int]]:
    """The sentences of consecutive lines joined with spaces, each with its first and last line."""
    joined, starts, numbers = "", [], []
    for number, text in parts:
        if joined:
            joined += " "
        starts.append(len(joined))
        numbers.append(number)
        joined += text
    out, pos = [], 0
    bounds = [m.end() for m in _SENTENCE_END.finditer(joined)]
    if not bounds or bounds[-1] < len(joined):
        bounds.append(len(joined))
    for end in bounds:
        piece = joined[pos:end]
        lead = len(piece) - len(piece.lstrip())
        if piece.strip():
            first = numbers[bisect_right(starts, pos + lead) - 1]
            last = numbers[bisect_right(starts, end - 1) - 1]
            out.append((piece, first, last))
        pos = end
    return out


class _Joined:
    """The non-empty lines of a file joined by single spaces, with a map back to line numbers."""

    def __init__(self, lines: list[str], prepare) -> None:
        parts: list[str] = []
        self.starts: list[int] = []
        self.numbers: list[int] = []
        offset = 0
        for number, line in enumerate(lines, 1):
            norm = normalize_text(prepare(line))
            if not norm:
                continue
            if parts:
                offset += 1
            self.starts.append(offset)
            self.numbers.append(number)
            parts.append(norm)
            offset += len(norm)
        self.doc = " ".join(parts)

    def line_at(self, offset: int) -> int:
        return self.numbers[bisect_right(self.starts, offset) - 1]


class SourceText:
    """A source file prepared once for many quote checks."""

    def __init__(self, text: str) -> None:
        self.lines = text.splitlines()
        self._strict = _Joined(self.lines, lambda line: line)
        self.doc = self._strict.doc
        self._plain: _Joined | None = None
        self._units: dict[bool, dict[str, list[tuple[int, int]]]] = {}

    def find(self, quote: str, plain: bool = False) -> tuple[list[tuple[int, int]], bool]:
        """Where a normalized quote is, on whole words: line ranges, and whether it only showed up inside a word.

        With `plain`, both sides are compared without Markdown emphasis and code markers.
        """
        if plain:
            if self._plain is None:
                self._plain = _Joined(self.lines, strip_markdown)
            joined = self._plain
        else:
            joined = self._strict
        doc = joined.doc
        found, partial = [], False
        start = doc.find(quote)
        while start != -1:
            end = start + len(quote)
            cut_left = _is_word(quote[0]) and start > 0 and _is_word(doc[start - 1])
            cut_right = _is_word(quote[-1]) and end < len(doc) and _is_word(doc[end])
            if cut_left or cut_right:
                partial = True
            else:
                found.append((joined.line_at(start), joined.line_at(end - 1)))
            start = doc.find(quote, start + 1)
        return found, partial

    def sentences(self, plain: bool = False) -> dict[str, list[tuple[int, int]]]:
        """Every whole sentence of the file (its core), with the lines it spans."""
        if plain not in self._units:
            units: dict[str, list[tuple[int, int]]] = {}

            def add(text: str, first: int, last: int) -> None:
                core = _core(text)
                if core:
                    units.setdefault(core, []).append((first, last))

            paragraph: list[tuple[int, str]] = []

            def close() -> None:
                if len(paragraph) > 1:
                    for piece, first, last in _pieces(paragraph):
                        add(piece, first, last)
                paragraph.clear()

            for number, line in enumerate(self.lines, 1):
                kind, text = _clean(strip_markdown(line) if plain else line)
                if not text:
                    close()
                    continue
                add(text, number, number)
                for piece, _, _ in _pieces([(number, text)]):
                    add(piece, number, number)
                if kind == "table":
                    for cell in text.strip("|").split("|"):
                        add(cell, number, number)
                if kind in ("heading", "table"):
                    close()
                    continue
                if kind == "list":
                    close()
                paragraph.append((number, text))
            close()
            self._units[plain] = units
        return self._units[plain]


@dataclass(frozen=True)
class QuoteCheck:
    ok: bool
    reason: str | None = None  # why the quote was thrown away
    quote: str | None = None  # the quote as matched: normalized, without pack line numbers
    lines: tuple[int, int] | None = None  # where the quote is in the source
    line_fix: tuple[int, int] | None = None  # set when that is away from the lines the claim gives
    markdown_relaxed: bool = False  # matched only once emphasis and code markers were taken out

    @property
    def status(self) -> str:
        return "ok" if self.ok else "invented"


def _variants(quote: str) -> list[str]:
    """The quote as written, without line numbers at line starts, and without any."""
    at_start = _NUMBER_AT_START.sub("", quote)
    out: list[str] = []
    for text in (quote, at_start, _NUMBER_INSIDE.sub("", at_start)):
        norm = normalize_text(text)
        if norm and norm not in out:
            out.append(norm)
    return out


def _nearest(ranges: list[tuple[int, int]], start: int, end: int) -> tuple[tuple[int, int], int]:
    def gap(r: tuple[int, int]) -> int:
        return max(0, start - r[1], r[0] - end)

    best = min(ranges, key=lambda r: (gap(r), abs(r[0] - start), r[0]))
    return best, gap(best)


def check_quote(claim: dict[str, Any], source: SourceText | str) -> QuoteCheck:
    """Decide whether a valid claim's quote is in the source text: ok, or invented with the reason."""
    if isinstance(source, str):
        source = SourceText(source)
    start, end = claim["line_start"], claim["line_end"]
    reason = "the quote is empty once the line numbers are removed"
    first_reason = None
    for plain in (False, True):
        # The relaxed pass strips markup from the raw quote, before normalize_text:
        # normalize_text turns a backtick into an apostrophe, and strip_markdown
        # would then miss it (a reader that drops the bold but keeps the backticks).
        for quote in _variants(strip_markdown(claim["quote"]) if plain else claim["quote"]):
            if not quote:
                continue
            words = word_count(quote)
            if words >= MIN_QUOTE_WORDS:
                found, partial = source.find(quote, plain)
                if not found:
                    reason = "the quote starts or ends inside a word of the source" if partial else "the quote is not in the source"
            else:
                core = _core(_clean(quote)[1])
                found = list(source.sentences(plain).get(core, [])) if core else []
                if not found:
                    there = source.find(quote, plain)[0]
                    reason = (
                        f"a quote of {words} words must be a whole sentence of the source; this one is only part of one"
                        if there else "the quote is not in the source"
                    )
            if found:
                lines, gap = _nearest(found, start, end)
                return QuoteCheck(True, quote=quote, lines=lines, line_fix=lines if gap > LINE_MARGIN else None,
                                  markdown_relaxed=plain)
        first_reason = first_reason or reason
    return QuoteCheck(False, reason=first_reason)
