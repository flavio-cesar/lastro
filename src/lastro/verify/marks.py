"""Marks no claim covers: where a reader may have skipped a decision.

The owner marks decisions in a way of their own ("✅ Regra", "Decisão",
"REVOGADA", "NUNCA", a date). The profile of each notebook lists them:
`decision_marks` (matched as written: case and accents count, whole words at
the edges) and `date_formats` (DD/MM/YYYY, DD/MM, YYYY-MM-DD and the like; one
date per line). A source whose notebook has no profile uses the marks and date
formats of every profile given.

Every occurrence of a mark whose section holds no verified claim goes to the
list. `run.py` scans the files a reader has had in hand (in a pack whose output
exists), minus excluded ones, copies of another source and what the profile
excludes or keeps catalog-only: at the end of a round that is the whole
collection, and mid-round it does not flood the list with unread files. A
section runs from the Markdown heading above the mark to the next heading of
the same level or higher, and holds its subsections; the text before the first
heading is a section of its own. Fenced code is skipped.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lastro.schema.profile import Profile, ProfileError, load_mapping, load_profile, load_workspace
from lastro.verify import VerifyError

SNIPPET_CHARS = 160
_HEADING = re.compile(r"^ {0,3}(#{1,6})(?:\s|$)")
_FENCE = re.compile(r"^ {0,3}(```|~~~)")
_DATE_PARTS = {
    "YYYY": r"(?:19|20)\d{2}",
    "YY": r"\d{2}",
    "MM": r"(?:0?[1-9]|1[0-2])",
    "DD": r"(?:0?[1-9]|[12]\d|3[01])",
}


def load_profiles(paths: list[str | Path]) -> dict[str, Profile]:
    """Profiles by notebook, from workspace files (every notebook they list) and profile files."""
    profiles: dict[str, Profile] = {}
    for path in paths:
        try:
            data = load_mapping(path)
            kind = "workspace" if data.get("lastro_workspace") == 1 else "profile" if data.get("lastro_profile") == 1 else None
            if kind == "workspace":
                loaded = [load_profile(entry.profile) for entry in load_workspace(path).all_notebooks()]
            elif kind == "profile":
                loaded = [load_profile(path)]
        except (ProfileError, OSError) as exc:
            raise VerifyError(str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 - a YAML syntax error: say which file
            raise VerifyError(f"{path}: {exc}") from exc
        if kind is None:
            raise VerifyError(f"{path}: neither a profile (lastro_profile: 1) nor a workspace (lastro_workspace: 1)")
        for profile in loaded:
            profiles[profile.notebook] = profile
    return profiles


def _date_pattern(fmt: str) -> str:
    out, i = [], 0
    while i < len(fmt):
        for token in ("YYYY", "DD", "MM", "YY"):
            if fmt.startswith(token, i):
                out.append(_DATE_PARTS[token])
                i += len(token)
                break
        else:
            out.append(re.escape(fmt[i]))
            i += 1
    return "".join(out)


@dataclass(frozen=True)
class MarkSet:
    marks: tuple[str, ...]
    dates: re.Pattern[str] | None

    @classmethod
    def build(cls, marks: list[str], date_formats: list[str]) -> MarkSet:
        """The profile's marks plus the revocation tags (#revogada, #revoked, ...), which mark a decision in every notebook."""
        from lastro.pairs.seals import REVOCATION_TAGS

        clean = tuple(dict.fromkeys(unicodedata.normalize("NFC", m) for m in [*marks, *REVOCATION_TAGS] if m.strip()))
        formats = sorted(dict.fromkeys(date_formats), key=len, reverse=True)
        dates = re.compile(r"(?<![\d/.-])(?:" + "|".join(_date_pattern(f) for f in formats) + r")(?![\d/-])") if formats else None
        return cls(clean, dates)


def mark_sets(profiles: dict[str, Profile]) -> tuple[dict[str, MarkSet], MarkSet]:
    """The marks of each notebook, and the union of all of them for a source with no profile."""
    by_notebook = {name: MarkSet.build(list(p.decision_marks), list(p.date_formats)) for name, p in profiles.items()}
    union = MarkSet.build(
        [m for p in profiles.values() for m in p.decision_marks],
        [f for p in profiles.values() for f in p.date_formats],
    )
    return by_notebook, union


def _is_word(ch: str) -> bool:
    return unicodedata.category(ch)[0] in "LNM"


def _find_mark(line: str, mark: str) -> int:
    """Where a mark first appears in a line on whole-word edges, or -1."""
    start = line.find(mark)
    while start != -1:
        end = start + len(mark)
        cut_left = _is_word(mark[0]) and start > 0 and _is_word(line[start - 1])
        cut_right = _is_word(mark[-1]) and end < len(line) and _is_word(line[end])
        if not (cut_left or cut_right):
            return start
        start = line.find(mark, start + 1)
    return -1


def _snippet(line: str, pos: int) -> str:
    text = line if len(line) <= SNIPPET_CHARS else line[max(0, pos - 40):][:SNIPPET_CHARS]
    return " ".join(text.split())[:SNIPPET_CHARS]


def sections(lines: list[str]) -> tuple[list[tuple[int, int]], set[int]]:
    """The section (first line, last line) of every line, and the lines inside fenced code."""
    total = len(lines)
    headings: list[tuple[int, int]] = []
    code: set[int] = set()
    fence = None
    for number, line in enumerate(lines, 1):
        opened = _FENCE.match(line)
        if fence:
            code.add(number)
            if opened and opened.group(1) == fence:
                fence = None
            continue
        if opened:
            fence = opened.group(1)
            code.add(number)
            continue
        heading = _HEADING.match(line)
        if heading:
            headings.append((number, len(heading.group(1))))
    spans: list[tuple[int, int]] = []
    preamble_end = headings[0][0] - 1 if headings else total
    current = (1, preamble_end)
    index = 0
    for number in range(1, total + 1):
        if index < len(headings) and headings[index][0] == number:
            line_no, level = headings[index]
            end = next((n - 1 for n, lv in headings[index + 1:] if lv <= level), total)
            current = (line_no, end)
            index += 1
        spans.append(current)
    return spans, code


def uncovered(
    source: dict[str, Any],
    lines: list[str],
    marks: MarkSet,
    claim_lines: list[tuple[int, int]],
) -> list[dict[str, Any]]:
    """Every mark of one source file (its lines) whose section holds none of the given claim line ranges."""
    spans, code = sections(lines)
    out = []
    for number, raw in enumerate(lines, 1):
        if number in code:
            continue
        line = unicodedata.normalize("NFC", raw)
        found: list[tuple[str, str, int]] = []
        for mark in marks.marks:
            pos = _find_mark(line, mark)
            if pos != -1:
                found.append((mark, "mark", pos))
        if marks.dates:
            date = marks.dates.search(line)
            if date:
                found.append((date.group(0), "date", date.start()))
        if not found:
            continue
        first, last = spans[number - 1]
        if any(a <= last and b >= first for a, b in claim_lines):
            continue
        for mark, kind, pos in found:
            out.append({
                "source": source["id"], "path": source["path"], "line": number, "mark": mark, "kind": kind,
                "section": [first, last], "snippet": _snippet(line, pos),
            })
    return out
