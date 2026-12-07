"""The text of a reading pack.

    <reader header, with the placeholders filled>
    === FILE s-0123456789ab | notebook | path/of/file.md | 2026-12-06 | lines 120 ===
    0001| first line
    ...
    === END FILE s-0123456789ab ===

A file too large for one pack is split by the planner into parts; a part
keeps the original line numbers and says which part it is. The headings above
the part come right after the marker, on one line without a number:

    === FILE s-0123456789ab | notebook | big.md | 2026-12-06 | part 2 of 3 | lines 301-640 ===
    (headings above this part, not numbered: # Guide > ## Setup)

Line numbers are what a claim cites, and the quote verifier strips them if a
reader copies them by mistake.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from lastro.schema import READER_HEADER
from lastro.schema.contracts import MIN_QUOTE_WORDS

PLACEHOLDERS = (
    "pack_id", "layer", "owner", "owner_aliases", "agents", "notebooks", "output_path",
    "batch_size", "min_quote_words", "card_only_note",
)
CARD_ONLY_NOTE = (
    "This pack is research: write only cards (one per file) and batch_done lines, no claims. "
    "Set has_decision to true when the file records a decision or a rule, so it is read again closely."
)
FILE_LINE = re.compile(r"^=== FILE (s-[0-9a-f]{12}) \| ")


@dataclass(frozen=True)
class PackFile:
    source_id: str
    notebook: str
    relpath: str
    date: str  # ISO date or "unknown"
    text: str
    first_line: int = 1  # number of the first line of this text in the original file
    part: tuple[int, int] | None = None  # (this part, number of parts)
    total_lines: int | None = None  # lines of the whole original file, for parts
    context: tuple[str, ...] = ()  # headings above a part, outermost first, repeated without numbers


CONTEXT_LINE = "(headings above this part, not numbered: {})"


def fill_header(values: dict[str, object]) -> str:
    """The reader header with every placeholder replaced. Braces of the JSON examples stay."""
    missing = [name for name in PLACEHOLDERS if name not in values]
    if missing:
        raise ValueError(f"header values missing: {', '.join(missing)}")
    text = READER_HEADER.read_text(encoding="utf-8")
    for name in PLACEHOLDERS:
        text = text.replace("{" + name + "}", str(values[name]))
    left = re.findall(r"\{(" + "|".join(PLACEHOLDERS) + r")\}", text)
    if left:
        raise ValueError(f"placeholders left in the header: {left}")
    return text


# Measured in the pilot (2026-12-06): with one output file, a reader rewrites the
# whole file at every batch (a Write replaces it), its output grows with each
# batch and one reply hit the model's 128k output ceiling. One new file per batch.
OUTPUT_FILES = "out-001.jsonl for the first batch, out-002.jsonl for the second, and so on"


def header_values(pack_id: str, layer: str, reader_context: dict[str, str], output_path: str = OUTPUT_FILES,
                  batch_size: int = 5) -> dict[str, object]:
    return {
        "pack_id": pack_id,
        "layer": layer,
        "owner": reader_context.get("owner", "the owner"),
        "owner_aliases": reader_context.get("owner_aliases", "the owner"),
        "agents": reader_context.get("agents", "Claude Code, Codex, Antigravity"),
        "notebooks": reader_context.get("notebooks", "global"),
        "output_path": output_path,
        "batch_size": batch_size,
        "min_quote_words": MIN_QUOTE_WORDS,
        "card_only_note": CARD_ONLY_NOTE if layer == "T3" else "",
    }


def render_file(item: PackFile) -> str:
    lines = item.text.splitlines()
    last = item.first_line + max(len(lines), 1) - 1
    width = max(4, len(str(last)))
    if item.part:
        span = f"part {item.part[0]} of {item.part[1]} | lines {item.first_line}-{last}"
    else:
        span = f"lines {len(lines)}"
    out = [f"=== FILE {item.source_id} | {item.notebook} | {item.relpath} | {item.date} | {span} ==="]
    if item.context:
        out.append(CONTEXT_LINE.format(" > ".join(item.context)))
    for offset, line in enumerate(lines):
        out.append(f"{item.first_line + offset:0{width}d}| {line}")
    out.append(f"=== END FILE {item.source_id} ===")
    return "\n".join(out)


def render_pack(header: str, files: list[PackFile]) -> str:
    """Header, then every file in the order given. Ends with a newline."""
    seen = set()
    for item in files:
        key = (item.source_id, item.part)
        if key in seen:
            raise ValueError(f"{item.source_id} appears twice in the pack")
        seen.add(key)
    return header.rstrip("\n") + "\n\n" + "\n\n".join(render_file(f) for f in files) + "\n"


def sources_in(pack_text: str) -> list[str]:
    """The source ids a pack holds, in order, once each."""
    found: list[str] = []
    for line in pack_text.splitlines():
        match = FILE_LINE.match(line)
        if match and match.group(1) not in found:
            found.append(match.group(1))
    return found
