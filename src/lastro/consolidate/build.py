"""From routed, classified and reconciled notes to the ledger, the queue and one plan per vault.

Pure: nothing here reads a vault or writes a file. `command.py` gathers the
inputs and writes what comes out.

Where the original text goes (proof 3 rests on this)
    Only `Memory` carries `original_text` in the v2 ontology, and the contract is
    not changed here. So every routed note gets one Memory node that keeps its
    whole text: for a `user` or untyped note that node is the destination itself
    (status active); for a Rule, Decision, State or Reference, or when the note is
    a copy of a canonical claim, it is a companion `texto-<file>-<id>` (status
    archived, so no brief hands it out), linked to the destination through the
    note's own Source (both are MENTIONED_IN it; a Reference is FROM_SOURCE it).

One note, one ledger row (`contracts.COVERAGE_COLUMNS`)
    node        `Label/name` of the destination ("" when archived)
    situation   mapped, copy_of, stale_state or archived
    target_ref  copy_of: the canonical claim; stale_state: the newer State; mapped with
                a queue item: the resolution id; archived: the frozen copy ("" if none)

A note routed to `global` goes to every vault with `notebook: global`, as
claims do in `lastro load-graph`; it is reconciled against the global vault.
Ambiguous, catalog-only (third party) and unreadable notes are archived: their
text stays in the frozen copy and a person routes them.

MEMORY.md is a Source read always (its row maps to that Source and its text
is kept by a companion in the global vault). Each of its lines that links to a
note becomes a MENTIONED_IN with `copy_state: truncated` from that note's
destination (from the companion when the destination is a Reference, which has
no MENTIONED_IN), so the graph shows that only that short line is what the
agent really reads at start.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote

from lastro.consolidate.notes import (
    DECISION_RE, INDEX_MAX_BYTES, INDEX_MAX_LINES, Note, fallback_date, note_date, owner_words, plain_line,
)
from lastro.consolidate.reconcile import CLAIM_CATEGORY, CONSOLIDATE_MARK, Canon, Outcome, classify, line_of, reconcile
from lastro.consolidate.route import Route
from lastro.graphload import weights
from lastro.graphload.plan import Plan, clean_quote, node_name, one_line, resolution_name, slug, title_of
from lastro.inventory.scan import estimate_tokens
from lastro.pairs import queue as queue_mod
from lastro.pairs.candidates import plain
from lastro.pairs.claims import LEVEL_RANK
from lastro.schema.contracts import MAX_STATEMENT_CHARS, MAX_SUMMARY_CHARS, pair_id, validate

CLAIM_LABELS = ("Rule", "Decision", "State", "Memory")
DATE_FIELD = {"Rule": "date_on", "Decision": "decided_on", "State": "as_of", "Memory": "date_on"}
BODY_FIELD = {"Rule": "rule", "Decision": "statement", "State": "statement", "Memory": "statement"}
NAME_FALLBACK = {"Rule": "rule", "Decision": "decision", "State": "state", "Memory": "memory", "Reference": "reference"}
_MDLINK = re.compile(r"\]\(\s*<?([^)>\s]+?\.md)>?(?:#[^)]*)?\s*\)", re.IGNORECASE)
_WIKI = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")


@dataclass
class Entry:
    """What became of one note."""

    note: Note
    route: Route
    label: str | None
    notebook: str = ""
    vaults: list[str] = field(default_factory=list)
    outcome: Outcome | None = None
    date: str | None = None
    owner: bool = False
    node: str = ""
    node_vaults: list[str] = field(default_factory=list)
    text_node: str = ""
    text_vaults: list[str] = field(default_factory=list)
    situation: str = ""
    target_ref: str = ""
    reason: str = ""
    resolution: dict[str, Any] | None = None

    def row(self, today: str) -> dict[str, str]:
        return {
            "path": self.note.ref, "sha256": self.note.sha256, "agent": self.note.agent, "note_kind": self.note.note_kind,
            "notebook": self.notebook, "node": self.node, "situation": self.situation, "target_ref": self.target_ref,
            "approved_by": "", "date": today,
        }


@dataclass
class Built:
    plans: dict[str, Plan]
    entries: list[Entry]
    resolutions: list[dict[str, Any]]
    existing: dict[str, set[str]]  # vault -> refs of nodes already there that a row or a link names
    index: list[dict[str, Any]]


@dataclass
class Context:
    vaults: list[str]
    global_vault: str | None
    canon: dict[str, list[Canon]]
    names: dict[str, set[tuple[str, str]]]  # vault -> (label, name) of every node already there
    foreign: dict[str, set[tuple[str, str]]]  # vault -> nodes another step wrote (a new name must not land on one)
    decided: dict[str, dict[str, str | None]]  # vault -> resolution name -> status already there
    sources: dict[str, dict[str, Any]]  # inventory records by source id
    frozen: dict[str, str]  # sha256 -> frozen copy
    today: str
    lang: str = "pt"
    aliases: tuple[str, ...] = ()


# --- MEMORY.md -------------------------------------------------------------------------------


def index_links(note: Note) -> list[tuple[int, str, str]]:
    """(line number, line, target relpath) for every link of the index to a note of the same memory."""
    found = []
    for number, line in enumerate(note.text.split("\n"), 1):
        targets = [unquote(m.group(1)) for m in _MDLINK.finditer(line)]
        targets += [unquote(m.group(1)).strip() + ".md" for m in _WIKI.finditer(line) if not m.group(1).strip().lower().endswith(".md")]
        targets += [unquote(m.group(1)).strip() for m in _WIKI.finditer(line) if m.group(1).strip().lower().endswith(".md")]
        for target in targets:
            target = target.replace("\\", "/")
            while target.startswith("./"):
                target = target[2:]
            found.append((number, line, target))
    return found


def index_cut(note: Note) -> int:
    """The last line Claude Code still loads: 200 lines or 25,000 bytes, whichever comes first."""
    total = 0
    lines = note.text.splitlines()
    for number, line in enumerate(lines, 1):
        total += len(line.encode("utf-8")) + 1
        if number > INDEX_MAX_LINES or total > INDEX_MAX_BYTES:
            return number - 1
    return len(lines)


# --- props ----------------------------------------------------------------------------------


def _cut(text: str, size: int) -> str:
    return title_of(text, size) if len(text) > size else text


def source_props(note: Note, record: dict[str, Any] | None) -> dict[str, Any]:
    if record:
        return {
            "path": f"{record['root']}/{record['relpath']}", "sha256": note.sha256 or record["sha256"], "layer": record["layer"],
            "kind": record["file_kind"], "tokens": record["tokens"], "read_mode": record["read_mode"],
            "weight_class": record["weight_class"], "agent_origin": record.get("agent_origin"),
            "notebook": record["notebook"], "mtime": note.mtime or record["mtime"],
        }
    return {
        "path": note.ref, "sha256": note.sha256, "layer": note.layer, "kind": "memory", "tokens": estimate_tokens(note.size),
        "read_mode": "always" if note.is_index else "unreached", "weight_class": "daily", "agent_origin": note.agent or None,
        "notebook": "ambiguous", "mtime": note.mtime,
    }


def text_props(note: Note, notebook: str, when: str | None) -> dict[str, Any]:
    """The companion that keeps the whole note: out of force, with no quote (a later load never takes it for a claim)."""
    return {
        "title": title_of(f"original: {note.ref}"), "statement": _cut(plain_line(note.lead) or note.title, MAX_STATEMENT_CHARS),
        "status": "archived", "about": "original_text", "first_seen": when, "agent_origin": note.agent or None,
        "authority": "agent_note", "notebook": notebook, "date_on": when, "confidence": "high",
        "extracted_by": CONSOLIDATE_MARK, "original_text": note.text,
    }


# --- the plan -------------------------------------------------------------------------------


def build(notes: list[Note], routes: dict[str, Route], ctx: Context) -> Built:
    plans = {name: Plan(name) for name in ctx.vaults}
    existing: dict[str, set[str]] = defaultdict(set)
    resolutions: list[dict[str, Any]] = []
    entries: list[Entry] = []

    # the lines of each MEMORY.md that point at a note
    pointed: dict[tuple[str, str], list[tuple[int, str]]] = defaultdict(list)
    for note in notes:
        if note.is_index and not note.problem:
            for number, line, target in index_links(note):
                pointed[(note.memory, target)].append((number, line))
    index_notes = {n.memory: n for n in notes if n.is_index and not n.problem}
    index_vaults: dict[str, set[str]] = defaultdict(set)
    index_mentions: dict[str, int] = defaultdict(int)

    def archive(entry: Entry, reason: str) -> None:
        entry.situation, entry.reason = "archived", reason
        entry.target_ref = ctx.frozen.get(entry.note.sha256, "")

    def free(label: str, make: Any, targets: list[str]) -> str:
        size, name = 6, make(6)
        while any((label, name) in ctx.foreign.get(v, set()) for v in targets) and size < 12:
            size += 2
            name = make(size)
        return name

    for note in sorted(notes, key=lambda n: n.ref):
        route = routes[note.ref]
        entry = Entry(note=note, route=route, label=classify(note))
        entries.append(entry)
        if note.is_index:
            entry.notebook = "global"
            continue
        if note.problem:
            archive(entry, "unreadable")
            continue
        if note.note_kind == "third_party":
            archive(entry, "third_party")
            continue
        entry.notebook = route.notebook
        if route.notebook == "ambiguous":
            archive(entry, "ambiguous")
            continue
        targets = list(ctx.vaults) if route.notebook == "global" else [route.notebook] if route.notebook in plans else []
        if not targets:
            archive(entry, "no_vault")
            continue
        home = ctx.global_vault if route.notebook == "global" and ctx.global_vault in plans else targets[0]
        entry.vaults = targets
        entry.date, entry.owner = note_date(note), owner_words(note, ctx.aliases)
        entry.outcome = reconcile(note, entry.label or "Memory", ctx.canon.get(home, []), entry.date, entry.owner)
        _place(entry, home, ctx, plans, existing, pointed, index_notes, index_vaults, index_mentions, free)

    # MEMORY.md: a Source read always, its text kept in the global vault, a row of its own
    index_report = []
    for entry in entries:
        note = entry.note
        if not note.is_index or note.problem:
            if note.is_index:
                archive(entry, "unreadable")
            continue
        home = ctx.global_vault if ctx.global_vault in plans else (ctx.vaults[0] if ctx.vaults else None)
        if home is None:
            archive(entry, "no_vault")
        else:
            record = ctx.sources.get(note.sid)
            text_name = free("Memory", lambda size: f"texto-{slug(note.stem, 40) or 'nota'}-{note.sid[2:2 + size]}", [home])
            when = fallback_date(note)
            plans[home].node("Memory", text_name, text_props(note, "global", when))
            vaults = sorted(index_vaults[note.memory] | {home})
            for vault in vaults:
                plans[vault].node("Source", note.sid, source_props(note, record))
            plans[home].link("MENTIONED_IN", "Memory", text_name, "Source", note.sid,
                             {"line_start": 1, "line_end": note.line_count, "quote": clean_quote(note.lead), "copy_state": "current"},
                             key=("line_start",))
            entry.situation, entry.node, entry.node_vaults = "mapped", f"Source/{note.sid}", vaults
            entry.text_node, entry.text_vaults = f"Memory/{text_name}", [home]
            entry.vaults = vaults
        links = index_links(note)
        known = {n.relpath for n in notes if n.memory == note.memory and not n.is_index}
        broken = sorted({target for _, _, target in links if target not in known})
        cut = index_cut(note)
        lines = len(note.text.splitlines())
        index_report.append({
            "memory": note.memory, "path": note.ref, "lines": lines, "bytes": note.size,
            "max_lines": INDEX_MAX_LINES, "max_bytes": INDEX_MAX_BYTES,
            "lines_left": INDEX_MAX_LINES - lines, "bytes_left": INDEX_MAX_BYTES - note.size,
            "over_limit": lines > INDEX_MAX_LINES or note.size > INDEX_MAX_BYTES, "last_line_loaded": cut,
            "links": len(links), "links_resolved": len(links) - sum(1 for _, _, t in links if t in broken),
            "links_broken": broken, "links_beyond_cut": sum(1 for number, _, _ in links if number > cut),
            "notes_in_memory": len(known), "notes_not_indexed": len(known - {t for _, _, t in links}),
            "truncated_mentions": index_mentions[note.memory],
        })

    for entry in entries:
        if entry.resolution:
            resolutions.append(entry.resolution)
    resolutions.sort(key=lambda r: (queue_mod.PRIORITY_ORDER[r["priority"]], r["notebook"], r["id"]))
    return Built(plans=plans, entries=entries, resolutions=resolutions, existing=dict(existing), index=index_report)


def _place(entry: Entry, home: str, ctx: Context, plans: dict[str, Plan], existing: dict[str, set[str]],
           pointed: dict[tuple[str, str], list[tuple[int, str]]], index_notes: dict[str, Note],
           index_vaults: dict[str, set[str]], index_mentions: dict[str, int], free: Any) -> None:
    """Plan one routed note in each of its vaults: Source, destination, text keeper, mentions, queue item."""
    note, outcome, label = entry.note, entry.outcome, entry.label or "Memory"
    assert outcome is not None
    targets = entry.vaults
    record = ctx.sources.get(note.sid)
    sprops = source_props(note, record)
    when = entry.date or fallback_date(note)
    authority = "owner_quote" if entry.owner else "agent_note"
    lines = pointed.get((note.memory, note.relpath), [])
    index_note = index_notes.get(note.memory)
    modes = [sprops["read_mode"]] + (["always"] if lines and index_note else [])
    mentions = 1 + (len(lines) if index_note else 0)

    def exists(ref_label: str, name: str, vault: str) -> bool:
        return (ref_label, name) in ctx.names.get(vault, set())

    reuse = outcome.reuse if outcome.reuse and all(exists(outcome.reuse.label, outcome.reuse.name, v) for v in targets) else None
    canonical = outcome.target if outcome.situation == "copy_of" else None
    typed_name = None
    if canonical is None and reuse is None:
        typed_name = free(label, lambda size: node_name(note.title, note.sid, NAME_FALLBACK[label], size), targets)
    text_name = None
    if not (typed_name and label == "Memory"):
        text_name = free("Memory", lambda size: f"texto-{slug(note.stem, 40) or 'nota'}-{note.sid[2:2 + size]}", targets)

    # the destination
    if canonical is not None:
        entry.situation, entry.node, entry.target_ref = "copy_of", canonical.ref, canonical.ref
        entry.node_vaults = [v for v in targets if exists(canonical.label, canonical.name, v)]
    elif reuse is not None:
        entry.situation, entry.node, entry.node_vaults = "mapped", reuse.ref, list(targets)
    else:
        entry.situation = outcome.situation
        entry.node, entry.node_vaults = f"{label}/{typed_name}", list(targets)
        if outcome.situation == "stale_state" and outcome.target is not None:
            entry.target_ref = outcome.target.ref
    entry.text_node = f"Memory/{text_name or typed_name}"
    entry.text_vaults = list(targets)

    statement = _cut(plain_line(note.lead) or note.title, MAX_STATEMENT_CHARS)
    for vault in targets:
        plan = plans[vault]
        plan.node("Source", note.sid, sprops)
        notebook = "global" if entry.route.notebook == "global" else vault
        dest: tuple[str, str] | None = None
        if typed_name:
            props: dict[str, Any] = {"title": title_of(note.title)}
            if label == "Reference":
                props.update({
                    "summary": _cut(one_line(plain_line(note.description or note.lead)), MAX_SUMMARY_CHARS), "date_on": when,
                    "tokens": sprops["tokens"], "has_decision": "yes" if DECISION_RE.search(plain(note.body)) else "no", "notebook": notebook,
                    "source_path": note.ref, "extracted_by": CONSOLIDATE_MARK,
                })
                plan.node("Reference", typed_name, props)
                plan.link("FROM_SOURCE", "Reference", typed_name, "Source", note.sid)
            else:
                weight = weights.compute(CLAIM_CATEGORY[label], [sprops["kind"]], modes, mentions, authority, when, ctx.today)
                stale = outcome.situation == "stale_state"
                props.update({
                    BODY_FIELD[label]: statement, "status": "superseded" if stale else "active", "quote": clean_quote(note.lead),
                    "authority": authority, "notebook": notebook, "confidence": "high", "extracted_by": CONSOLIDATE_MARK,
                    DATE_FIELD[label]: when, "weight": weight.value, "weight_why": weight.why,
                    "read_mode": min(modes, key=["always", "on_task", "on_demand", "unreached"].index),
                })
                props["subject"] = slug(note.stem, 40) or None
                if label == "State":
                    props["stale"] = "yes" if stale else "no"
                if label == "Memory":
                    props.update({"about": note.note_kind, "first_seen": when, "agent_origin": note.agent or None,
                                  "original_text": note.text})
                plan.node(label, typed_name, props)
                plan.link("MENTIONED_IN", label, typed_name, "Source", note.sid,
                          {"line_start": note.lead_line, "line_end": note.lead_line + note.lead_lines - 1,
                           "quote": clean_quote(note.lead), "copy_state": "current"}, key=("line_start",))
                dest = (label, typed_name)
                if stale and outcome.target is not None and exists("State", outcome.target.name, vault):
                    plan.link("SUPERSEDES", "State", outcome.target.name, "State", typed_name)
                    existing[vault].add(outcome.target.ref)
        if text_name:
            plan.node("Memory", text_name, text_props(note, notebook, when))
            plan.link("MENTIONED_IN", "Memory", text_name, "Source", note.sid,
                      {"line_start": 1, "line_end": note.line_count, "quote": clean_quote(note.lead), "copy_state": "current"},
                      key=("line_start",))
        if canonical is not None and exists(canonical.label, canonical.name, vault):
            line = line_of(note, canonical.quote)
            text = note.text.split("\n")[line - 1] if 0 < line <= len(note.text.split("\n")) else note.lead
            plan.link("MENTIONED_IN", canonical.label, canonical.name, "Source", note.sid,
                      {"line_start": line, "line_end": line, "quote": clean_quote(text) or clean_quote(note.lead), "copy_state": "current"},
                      key=("line_start",))
            existing[vault].add(canonical.ref)
            dest = (canonical.label, canonical.name)
        if reuse is not None:
            existing[vault].add(reuse.ref)
            dest = (reuse.label, reuse.name)
        if dest is None or dest[0] not in CLAIM_LABELS:
            dest = ("Memory", text_name or typed_name or "")
        # the lines of MEMORY.md that point here: truncated mentions
        if index_note is not None and lines:
            plan.node("Source", index_note.sid, source_props(index_note, ctx.sources.get(index_note.sid)))
            index_vaults[note.memory].add(vault)
            for number, line_text in lines:
                plan.link("MENTIONED_IN", dest[0], dest[1], "Source", index_note.sid,
                          {"line_start": number, "line_end": number, "quote": clean_quote(line_text), "copy_state": "truncated"},
                          key=("line_start",))
                index_mentions[note.memory] += 1

    # the queue
    if outcome.queue and outcome.target is not None and home in plans and exists(outcome.target.label, outcome.target.name, home):
        mine = entry.node if entry.node.split("/", 1)[0] in CLAIM_LABELS else entry.text_node  # no ABOUT reaches a Reference
        record = _resolution(entry, outcome.queue, outcome.target, mine, sprops["read_mode"], authority, ctx)
        entry.resolution = record
        entry.target_ref = record["id"]
        name = resolution_name(record["id"])
        a_name, b_name = mine.split("/", 1)[1], outcome.target.name
        title = f"{a_name} over {b_name}" if record["winner"] == "a" else f"{b_name} over {a_name}" if record["winner"] == "b" else f"{a_name} or {b_name}"
        props = {
            "title": title, "kind": record["resolution_kind"], "priority": record["priority"], "proposal": one_line(record["proposal"]),
            "rule_applied": record["rule_applied"], "status": record["status"], "decided_by": None, "decided_on": None,
            "reason": None, "notebook": record["notebook"],
        }
        if ctx.decided.get(home, {}).get(name) not in (None, "open"):
            for key in ("status", "decided_by", "decided_on", "reason"):
                props.pop(key)
        plans[home].node("Resolution", name, props)
        a_label, a_rest = mine.split("/", 1)
        plans[home].link("ABOUT", "Resolution", name, a_label, a_rest)
        plans[home].link("ABOUT", "Resolution", name, outcome.target.label, outcome.target.name)
        existing[home].add(outcome.target.ref)


def _resolution(entry: Entry, kind: str, target: Canon, mine: str, read_mode: str, authority: str, ctx: Context) -> dict[str, Any]:
    note = entry.note
    a = {
        "id": mine, "notebook": entry.route.notebook, "quote": note.lead, "statement": note.title, "path": note.ref,
        "lines": [note.lead_line, note.lead_line], "date": entry.date, "level": "memory", "authority": authority,
        "status": "in_force", "read_mode": read_mode, "subject": None, "scope": {}, "supersedes_hint": None,
    }
    b = {
        "id": target.ref, "notebook": target.notebook or entry.route.notebook, "quote": target.quote, "statement": target.title,
        "path": target.path or target.ref, "lines": [target.line, target.line], "date": target.date, "level": target.level,
        "authority": target.authority or "agent_note", "status": "in_force" if target.status in (None, "active") else "unknown",
        "read_mode": target.read_mode or "unreached", "subject": target.subject, "scope": {}, "supersedes_hint": None,
    }
    if kind == "newer_memory":
        rule = "law_over_memory" if LEVEL_RANK[b["level"]] > LEVEL_RANK["memory"] else "newer_same_level"
        winner: str | None = "a"
        priority = "important"
    else:
        rule, winner = queue_mod.precedence({"verdict": "conflicts", "winner": None}, a, b)
        if queue_mod.irreversible(a, b):
            priority = "blocking"
        elif b["read_mode"] in ("always", "on_task"):
            priority = "important"
        else:
            priority = "can_wait"
    ident = "r-" + hashlib.sha1(f"{note.sid}\n{target.ref}".encode("utf-8")).hexdigest()[:12]
    record = {
        "kind": "resolution", "id": ident, "pair": pair_id(mine, target.ref), "a": mine, "b": target.ref,
        "notebook": entry.route.notebook, "resolution_kind": kind, "priority": priority,
        "proposal": queue_mod.proposal(kind, rule, winner, a, b, ctx.lang), "winner": winner, "rule_applied": rule,
        "status": "open",
    }
    problems = validate(record, "resolution")
    if problems:
        raise ValueError(f"{note.ref}: the queue item breaks the contract: {'; '.join(problems)}")
    return record
