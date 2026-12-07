"""A claim out of force whose text still reads as a rule in force. No model.

A reader can mark a claim `revoked`, `suspended` or `superseded` because the
notebook says so somewhere else, while the line of the claim, or the heading
of its section, still carries the owner's mark of a rule in force (one of the
`decision_marks` of the notebook's profile, such as "✅ Regra") and no mark of
revocation. An agent that reads that section follows the old rule. This step
reads the source file (checked against the inventory's sha256, as the
verifier does) and writes one record per such claim to `seals.jsonl`:

    {"kind": "seal", "claim", "source", "path", "notebook", "status", "claim_lines": [a, b],
     "seal_line", "mark", "seal_text"}

Seal marks are the profile's decision marks minus those that are themselves
marks of revocation; they are matched as written (case and accents count) on
whole-word edges, as `lastro.verify.marks` matches them. A mark of revocation
is a revocation tag (`#revogada`, `#substituida`, `#revoked`, `#superseded`,
what `lastro apply` writes), a revocation mark of the profile, any word
starting with REVOCATION_STEMS, a REVOCATION_PHRASE, or strikethrough (`~~`),
on the lines of the claim or on the heading, matched without accents and in
lowercase. The marks of a claim read in an agent
memory come from the profile of the notebook it was routed to.

The queue turns each stale seal into an item (`superseded_cited`): mark the
text as revoked.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

from lastro.pairs.claims import OUT_OF_FORCE
from lastro.pairs.text import plain
from lastro.schema.profile import Profile

REVOCATION_STEMS = (
    "revog", "remov", "suspen", "substitu", "cancel", "desativ", "obsolet", "encerrad",
    "revok", "remove", "suspend", "supersed", "replac", "deprecat", "retire",
)
REVOCATION_PHRASES = ("nao vale mais", "fora de vigor", "sem efeito", "no longer", "not in force")
# The tags `lastro apply` writes on a line it takes out of force (and a person may type them too). They are
# marks of revocation for every notebook, whatever its profile lists, and the verifier looks for them too.
REVOCATION_TAGS = ("#revogada", "#revogado", "#substituida", "#substituído", "#substituída", "#substituido",
                   "#revoked", "#superseded")
_TAG = re.compile(r"(?<![\w#])#(?:revogad[ao]|substitu[ií]d[ao]|revoked|superseded)(?![\w-])", re.IGNORECASE)
_REVOCATION = re.compile(
    r"\b(?:" + "|".join(REVOCATION_STEMS) + r")\w*|" + "|".join(re.escape(p) for p in REVOCATION_PHRASES) + r"|~~"
)
_HEADING = re.compile(r"^ {0,3}#{1,6}(?:\s|$)")
SNIPPET = 160


def _is_word(ch: str) -> bool:
    return unicodedata.category(ch)[0] in "LNM"


def has_mark(line: str, mark: str) -> bool:
    """The mark appears in the line on whole-word edges (as the verifier matches marks)."""
    start = line.find(mark)
    while start != -1:
        end = start + len(mark)
        cut_left = _is_word(mark[0]) and start > 0 and _is_word(line[start - 1])
        cut_right = _is_word(mark[-1]) and end < len(line) and _is_word(line[end])
        if not (cut_left or cut_right):
            return True
        start = line.find(mark, start + 1)
    return False


def has_revocation_tag(text: str) -> bool:
    """The line carries #revogada, #substituida, #revoked or #superseded (any case, with or without the accent)."""
    return bool(_TAG.search(unicodedata.normalize("NFC", text)))


def is_revocation(text: str) -> bool:
    return has_revocation_tag(text) or bool(_REVOCATION.search(plain(text)))


def seal_marks(profile: Profile | None, every: list[Profile]) -> tuple[str, ...]:
    marks = profile.decision_marks if profile else tuple(m for p in every for m in p.decision_marks)
    clean = [unicodedata.normalize("NFC", m) for m in marks if m.strip()]
    return tuple(dict.fromkeys(m for m in clean if not is_revocation(m)))


def revocation_marks(profile: Profile | None, every: list[Profile]) -> tuple[str, ...]:
    """The decision marks of revocation the seal looks for: the profile's own (REVOGADA, ...) plus the tags."""
    marks = profile.decision_marks if profile else tuple(m for p in every for m in p.decision_marks)
    clean = [unicodedata.normalize("NFC", m) for m in marks if m.strip()]
    return tuple(dict.fromkeys([m for m in clean if is_revocation(m)] + list(REVOCATION_TAGS)))


def heading_of(lines: list[str], number: int) -> int | None:
    """The Markdown heading above a line (outside fenced code), or None."""
    from lastro.verify.marks import sections

    spans, code = sections(lines)
    first = spans[number - 1][0]
    if first in code or not _HEADING.match(lines[first - 1]):
        return None
    return first


def find_seals(unified: list[dict[str, Any]], inventory: list[dict[str, Any]], profiles: dict[str, Profile],
               base: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Every claim out of force whose line or heading still carries a seal and no revocation mark."""
    from lastro.verify.quotes import SourceText
    from lastro.verify.run import Sources

    texts = Sources(inventory, base)
    every = list(profiles.values())
    found: list[dict[str, Any]] = []
    stats = {"out_of_force": 0, "checked": 0, "marked_revoked": 0, "no_seal": 0, "unreadable": 0, "stale_seals": 0}
    for item in unified:
        claim = item["claim"]
        if claim["status"] not in OUT_OF_FORCE:
            continue
        stats["out_of_force"] += 1
        text = texts.get(item["source"]["id"])
        if not isinstance(text, SourceText) or not text.lines:
            stats["unreadable"] += 1
            continue
        lines = text.lines
        first, last = item.get("line_fix") or (claim["line_start"], claim["line_end"])
        first, last = max(1, min(first, len(lines))), max(1, min(last, len(lines)))
        heading = heading_of(lines, first)
        checked = list(range(first, last + 1)) + ([heading] if heading and heading < first else [])
        source_nb = item["source"].get("notebook")
        profile = profiles.get(source_nb if source_nb not in (None, "ambiguous") else item["route"]) or profiles.get(item["route"])
        marks = seal_marks(profile, every)
        stats["checked"] += 1
        hits = [(n, m) for n in sorted(checked) for m in marks if has_mark(unicodedata.normalize("NFC", lines[n - 1]), m)]
        if not hits:
            stats["no_seal"] += 1
            continue
        revoked = revocation_marks(profile, every)
        if any(is_revocation(lines[n - 1]) or any(has_mark(lines[n - 1], m) for m in revoked) for n in checked):
            stats["marked_revoked"] += 1
            continue
        seal_line, mark = hits[0]
        found.append({
            "kind": "seal", "claim": item["claim_id"], "source": item["source"]["id"],
            "path": f"{item['source'].get('root')}/{item['source'].get('relpath')}", "notebook": item["route"],
            "status": claim["status"], "claim_lines": [first, last], "seal_line": seal_line, "mark": mark,
            "seal_text": " ".join(lines[seal_line - 1].split())[:SNIPPET],
        })
    stats["stale_seals"] = len(found)
    return found, stats
