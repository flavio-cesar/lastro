"""What label a memory note becomes, and what it is to the notebook it was routed to.

Classification (by the frontmatter `type`)

    feedback   -> Rule
    project    -> Decision when its text writes down a dated choice, else State
    reference  -> Reference
    user       -> Memory
    any other  -> Memory
    MEMORY.md  -> no claim node: it is a Source read always, and each of its lines
                  a truncated mention of the note it points to
    catalog-only (third party) -> no node: archived in the frozen copy

Reconciliation, against the claims of the notebook already in its vault
(`canon`: Rule, Decision, State and Memory nodes with at least one mention in
a notebook file, so a node that only memory notes mention is never taken for
the canonical text). The first that applies:

    stale_state  the note is a dated State and the vault holds a State of the same
                 subject with a newer date (no queue item: a newer state wins alone)
    copy_of      the note says what a canonical claim says: its lead (first paragraph)
                 is the claim's quote, or it holds the quote word for word and its lead
                 shares at least half of the quote's words (case, accents and
                 punctuation aside). The note becomes a mention of that claim
    conflict     same subject (the note's description and first sentence share at least
                 3 content words with the claim, and at least 35% of the words of both,
                 numbers aside) and one side negates what the other affirms: a queue item
    newer_memory same subject, the note carries the owner's words and is newer than the
                 claim: a queue item, "update the canonical", important
    mapped       none of the above: a new node

A node a reader already made of this very note (a claim of the note loaded
by `lastro load-graph`, mentioned in no notebook file) is reused as the
destination when the note's lead is its quote, so the graph does not hold the
same rule twice.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from lastro.consolidate.notes import Note, is_decision, plain_line
from lastro.graphload.plan import loose
from lastro.graphload.vault import open_read
from lastro.pairs.candidates import content_words, plain
from lastro.pairs.claims import level_of
from lastro.schema.contracts import strip_markdown

CONSOLIDATE_MARK = "lastro-consolidate"  # extracted_by of every node this step writes
LABEL_OF_KIND = {"feedback": "Rule", "reference": "Reference", "user": "Memory"}
CLAIM_CATEGORY = {"Rule": "rule", "Decision": "decision", "State": "state", "Memory": "memory"}
LIVE_STATUSES = (None, "active", "under_review", "draft")
NEGATIONS = frozenset({
    "nao", "nunca", "jamais", "nem", "nenhum", "nenhuma", "proibido", "proibida",
    "never", "not", "dont", "doesnt", "cannot", "cant", "forbidden",
})
SAME_MIN_WORDS = 4  # a quote shorter than this is too generic to call a note its copy
RELATED_SHARED = 3  # same subject: at least this many content words in common ...
RELATED_MIN = 0.35  # ... and at least this share of all the words of both (Jaccard)
RELATED_OVERLAP = 0.5  # a copy's lead shares at least half of the quote's words
_SENTENCE = re.compile(r"(?<=[.!?])\s+")

CANON_QUERY = (
    "MATCH (c)-[m:MENTIONED_IN]->(s:Source) WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory'] "
    "RETURN labels(c)[0] AS label, c.name AS name, c.quote AS quote, c.title AS title, c.status AS status, "
    "c.authority AS authority, c.notebook AS notebook, c.subject AS subject, c.date_on AS date_on, "
    "c.decided_on AS decided_on, c.as_of AS as_of, c.read_mode AS read_mode, c.extracted_by AS extracted_by, "
    "s.name AS source, s.notebook AS source_notebook, s.path AS path, s.kind AS kind, m.line_start AS line"
)
CLAIMS_QUERY = (
    "MATCH (c) WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory'] "
    "RETURN labels(c)[0] AS label, c.name AS name, c.extracted_by AS extracted_by"
)
REFERENCES_QUERY = "MATCH (r:Reference) RETURN r.name AS name, r.extracted_by AS extracted_by"
SOURCES_QUERY = "MATCH (s:Source) RETURN s.name AS name"
RESOLUTIONS_QUERY = "MATCH (q:Resolution) RETURN q.name AS name, q.status AS status"


def classify(note: Note) -> str | None:
    if note.note_kind in ("index", "third_party"):
        return None
    if note.note_kind == "project":
        return "Decision" if is_decision(note) else "State"
    return LABEL_OF_KIND.get(note.note_kind, "Memory")


@dataclass
class Canon:
    """A claim node already in a vault, with what reconciliation needs to know of it."""

    label: str
    name: str
    quote: str = ""
    title: str = ""
    status: str | None = None
    authority: str | None = None
    notebook: str | None = None
    subject: str | None = None
    date: str | None = None
    read_mode: str | None = None
    extracted_by: str | None = None
    sources: set[str] = field(default_factory=set)
    in_notebook: bool = False  # mentioned in at least one notebook file
    path: str = ""  # the notebook file it is mentioned in (the first by path), and the line
    line: int = 1
    kind: str = "law"

    @property
    def ref(self) -> str:
        return f"{self.label}/{self.name}"

    @property
    def level(self) -> str:
        return level_of(CLAIM_CATEGORY[self.label], self.kind)


def canon_from_rows(rows: list[dict[str, Any]]) -> list[Canon]:
    found: dict[tuple[str, str], Canon] = {}
    for row in sorted(rows, key=lambda r: (r["label"], r["name"], r.get("path") or "", r.get("line") or 0)):
        key = (row["label"], row["name"])
        item = found.get(key)
        if item is None:
            item = found[key] = Canon(
                label=row["label"], name=row["name"], quote=row.get("quote") or "", title=row.get("title") or "",
                status=row.get("status"), authority=row.get("authority"), notebook=row.get("notebook"),
                subject=row.get("subject"), date=row.get("date_on") or row.get("decided_on") or row.get("as_of"),
                read_mode=row.get("read_mode"), extracted_by=row.get("extracted_by"),
            )
        item.sources.add(row["source"])
        if row.get("source_notebook") not in (None, "ambiguous") and not item.in_notebook:
            item.in_notebook = True
            item.path, item.line, item.kind = row.get("path") or "", row.get("line") or 1, row.get("kind") or "law"
    return [found[key] for key in sorted(found)]


@dataclass
class VaultView:
    """What one loaded vault already holds, as far as consolidation cares."""

    canon: list[Canon] = field(default_factory=list)
    names: set[tuple[str, str]] = field(default_factory=set)  # every node a link may point at
    foreign: set[tuple[str, str]] = field(default_factory=set)  # nodes another step wrote
    decided: dict[str, str | None] = field(default_factory=dict)  # resolution name -> status


def read_vault(vault: Path) -> VaultView:
    """Read a loaded vault, read-only and under its lock."""
    with open_read(vault) as session:
        mentions = session.read(CANON_QUERY)
        claims = session.read(CLAIMS_QUERY)
        references = session.read(REFERENCES_QUERY)
        sources = session.read(SOURCES_QUERY)
        resolutions = session.read(RESOLUTIONS_QUERY)
    view = VaultView(canon=canon_from_rows(mentions))
    view.names = {(r["label"], r["name"]) for r in claims} | {("Reference", r["name"]) for r in references}
    view.names |= {("Source", r["name"]) for r in sources} | {("Resolution", r["name"]) for r in resolutions}
    view.foreign = {(r["label"], r["name"]) for r in claims if r.get("extracted_by") != CONSOLIDATE_MARK}
    view.foreign |= {("Reference", r["name"]) for r in references if r.get("extracted_by") != CONSOLIDATE_MARK}
    view.decided = {r["name"]: r.get("status") for r in resolutions}
    return view


# --- comparing ----------------------------------------------------------------------------


@lru_cache(maxsize=8192)  # every note meets every claim of its vault: each text is reduced once
def _loose(text: str) -> str:
    return loose(strip_markdown(text or ""))


@lru_cache(maxsize=8192)
def negates(text: str) -> bool:
    words = set(plain(text).replace("'", "").replace("’", "").split())
    words = {w.strip(".,;:!?()[]\"") for w in words}
    return bool(words & NEGATIONS)


def overlap(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


@lru_cache(maxsize=8192)
def words(text: str) -> frozenset[str]:
    """Content words without numbers: two dated sentences do not share a subject because they share a year."""
    return frozenset(w for w in content_words(text) if not w.isdigit())


def first_sentence(text: str) -> str:
    line = plain_line(text)
    return _SENTENCE.split(line, maxsplit=1)[0] if line else ""


def key_text(note: Note) -> str:
    """What a note is about, in a few words: its description and the first sentence of its lead."""
    return " ".join(part for part in (note.description, first_sentence(note.lead)) if part)


def same(note: Note, claim: Canon) -> bool:
    quote = _loose(claim.quote)
    if len(quote.split()) < SAME_MIN_WORDS:
        return False
    if quote in (_loose(note.lead), _loose(note.description)):
        return True
    body = f" {_loose(note.body)} "
    return f" {quote} " in body and overlap(content_words(note.lead), content_words(claim.quote)) >= RELATED_OVERLAP


def related(note: Note, claim: Canon) -> float:
    """Jaccard of the note's key words and the claim's (0 when they do not share the subject)."""
    mine = words(key_text(note))
    theirs = words(" ".join((claim.quote, (claim.subject or "").replace("-", " "))))
    shared = len(mine & theirs)
    if shared < RELATED_SHARED:
        return 0.0
    score = shared / len(mine | theirs)
    return score if score >= RELATED_MIN else 0.0


def line_of(note: Note, quote: str) -> int:
    """The line of the note that holds the claim's quote (its first words), or the lead's line."""
    wanted = _loose(quote)
    if wanted:
        for number, line in enumerate(note.text.split("\n"), 1):
            if _loose(line) and (_loose(line) in wanted or wanted in _loose(line)) and len(_loose(line).split()) >= 3:
                return number
    return note.lead_line


@dataclass
class Outcome:
    situation: str  # mapped, copy_of, stale_state
    target: Canon | None = None  # the canonical claim (copy_of, stale_state) or the other side of a queue item
    queue: str | None = None  # conflict, newer_memory
    reuse: Canon | None = None
    why: str = ""


def reconcile(note: Note, label: str, canon: list[Canon], date: str | None, owner: bool) -> Outcome:
    """What one routed note is to its notebook. `date` is the date its text records; `owner`: it carries the owner's words."""
    own = sorted(
        (c for c in canon if not c.in_notebook and note.sid in c.sources and c.extracted_by != CONSOLIDATE_MARK and same(note, c)),
        key=lambda c: c.ref,
    )
    reuse = own[0] if own else None
    canonical = [c for c in canon if c.in_notebook and c.extracted_by != CONSOLIDATE_MARK]
    if label == "State" and date:
        newer = [c for c in canonical if c.label == "State" and c.date and c.date > date and related(note, c)]
        if newer:
            best = max(newer, key=lambda c: (c.date or "", c.name))
            return Outcome("stale_state", best, None, reuse, f"{best.ref} is a newer state ({best.date} > {date})")
    copies = [c for c in canonical if same(note, c)]
    if copies:
        best = min(copies, key=lambda c: (c.label != label, c.status not in LIVE_STATUSES, -_date_rank(c.date), c.ref))
        return Outcome("copy_of", best, None, reuse, f"the note says what {best.ref} says")
    live = [(related(note, c), c) for c in canonical if c.status in LIVE_STATUSES]
    live = [(score, c) for score, c in live if score > 0]
    against = [(score, c) for score, c in live if negates(key_text(note)) != negates(c.quote)]
    if against:
        best = max(against, key=lambda item: (item[0], item[1].ref))[1]
        return Outcome("mapped", best, "conflict", reuse, f"same subject as {best.ref}, and one of them negates it")
    if owner and date:
        newer_than = [(score, c) for score, c in live if not c.date or c.date < date]
        if newer_than:
            best = max(newer_than, key=lambda item: (item[0], item[1].ref))[1]
            return Outcome("mapped", best, "newer_memory", reuse, f"the owner's words, newer than {best.ref} ({best.date or 'undated'})")
    return Outcome("mapped", None, None, reuse, "no claim of the notebook says it")


def _date_rank(value: str | None) -> int:
    return int((value or "0000-00-00").replace("-", "")[:8] or 0)
