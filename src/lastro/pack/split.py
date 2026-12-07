"""Cutting a file too large for one pack into parts, at Markdown headings.

Rule 1 of the plan: a file is never cut, unless it is larger than the piece it
must fit in. Then it is cut at a heading (any level, outside code fences),
never inside a section; a section larger than the piece is cut between
paragraphs, and a paragraph larger than the piece between lines. A line that
alone does not fit cannot be cut: `Unsplittable`.

Every part keeps the original line numbers (lines counted as
`str.splitlines()`, as the quote verifier counts them), and repeats, without a
number, the chain of headings above it. The parts are contiguous and together
hold every line once.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass
from itertools import accumulate
from typing import Callable

HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]|$)")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


class Unsplittable(ValueError):
    """One line of the file is larger than the piece: no cut can make it fit."""


@dataclass(frozen=True)
class Outline:
    lines: list[str]
    headings: list[tuple[int, int]]  # (line index, level), outside code fences
    paragraphs: list[int]  # line indexes where a paragraph starts (after a blank line), outside fences

    def chain(self, index: int) -> tuple[str, ...]:
        """The headings above line `index`, outermost first. A heading at `index` drops its own level and deeper."""
        stack: list[tuple[int, str]] = []
        level_here = None
        for at, level in self.headings:
            if at >= index:
                if at == index:
                    level_here = level
                break
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, self.lines[at].strip()))
        if level_here is not None:
            stack = [entry for entry in stack if entry[0] < level_here]
        return tuple(text for _, text in stack)


def outline(lines: list[str]) -> Outline:
    headings: list[tuple[int, int]] = []
    paragraphs: list[int] = []
    fence: tuple[str, int] | None = None
    previous_blank = False
    for index, line in enumerate(lines):
        stripped = line.strip()
        if fence is not None:
            if stripped.startswith(fence[0] * fence[1]) and set(stripped) == {fence[0]}:
                fence = None
            previous_blank = False
            continue
        if index > 0 and previous_blank and stripped:
            paragraphs.append(index)
        match = FENCE_RE.match(line)
        if match:
            fence = (match.group(1)[0], len(match.group(1)))
        else:
            heading = HEADING_RE.match(line)
            if heading:
                headings.append((index, len(heading.group(1))))
        previous_blank = not stripped
    return Outline(lines, headings, paragraphs)


def _last_at_most(points: list[int], low: int, high: int) -> int | None:
    """The largest point p with low < p <= high, or None."""
    position = bisect_right(points, high) - 1
    if position >= 0 and points[position] > low:
        return points[position]
    return None


def cut(
    lines: list[str],
    limit: int,
    line_tokens: list[int],
    overhead: Callable[[int, tuple[str, ...]], int],
) -> list[tuple[int, int, tuple[str, ...]]]:
    """Parts as (start, end, headings above), 0-based, end exclusive, each estimated at most `limit` tokens.

    `line_tokens[i]` is the estimated cost of line i as a reader sees it (number,
    text and line end); `overhead(start, headings)` the cost of a part's marker,
    headings line and end marker.
    """
    shape = outline(lines)
    heads = [at for at, _ in shape.headings]
    prefix = [0, *accumulate(line_tokens)]
    parts: list[tuple[int, int, tuple[str, ...]]] = []
    start, total = 0, len(lines)
    while start < total:
        context = shape.chain(start)
        room = limit - overhead(start, context)
        end = bisect_right(prefix, prefix[start] + room) - 1
        if end <= start:
            raise Unsplittable(f"line {start + 1} alone is larger than the piece ({line_tokens[start]} tokens, room {room})")
        if end < total:
            end = _last_at_most(heads, start, end) or _last_at_most(shape.paragraphs, start, end) or end
        parts.append((start, end, context))
        start = end
    return parts
