"""capture: an agent proposes a note, and it becomes a draft. It is never in force on its own.

    lastro capture --workspace FILE [--notebook N] --text "..." [--category rule|decision|memory|state]
                   [--agent NAME] [--subject S] [--project P] [--tool T] [--task-kind K]
                   [--source PATH [--line N]] [--title T]

The node gets `status: draft` and `authority: agent_note`, the agent's name in
`extracted_by` (`capture:<agent>`) and today's date. It is linked to what the
vault already holds:

    APPLIES_TO   the project, tool and kind of task given; a word an agent types
                 (`rclone`) goes to the node whose name, title or `match` phrase it
                 is, and only a word nobody knows becomes a new node
    MENTIONED_IN the source file the agent wrote it in, when the vault knows that
                 file (`--source`, matched by path), at `--line`

Claims that look like it (the same subject, or a quarter of their content
words in common) come back as `related`, and `audit-review` offers the agent
those pairs first: a draft is compared before anyone relies on it. A text that
is already a claim of the vault (the same quote) is not captured twice: the
existing claim comes back. The text is checked like every text that reaches a
vault (no hidden characters, nothing shaped like a key, no delivery tag).

After the write, BRIEF.md is written again. The draft is not in it: only a
person puts a claim in force.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from lastro import guard
from lastro.graphload.plan import node_name, title_of
from lastro.graphload.vault import VaultWriter, open_read
from lastro.pairs.candidates import content_words, jaccard
from lastro.protocol import brief, match
from lastro.protocol.context import ProtocolError, Target
from lastro.schema.contracts import CATEGORY_LABEL, MAX_STATEMENT_CHARS, claim_id, normalize_text

CATEGORIES = ("rule", "decision", "memory", "state")
BODY = {"Rule": "rule", "Decision": "statement", "Memory": "statement", "State": "statement"}
DATE = {"Rule": "date_on", "Decision": "decided_on", "Memory": "date_on", "State": "as_of"}
RELATED_MIN = 0.25
RELATED_MAX = 5
MESSAGE = "Saved as a draft. It is not in force until a person approves it."


def _clean(text: str) -> str:
    value = guard.clean_text(text)
    guard.refuse_unsafe(value)
    guard.refuse_echo(value)
    value = " ".join(value.split())
    if not value:
        raise ProtocolError("give the text of the note: what to do, what was decided, or what holds")
    if len(value) > MAX_STATEMENT_CHARS:
        raise ProtocolError(f"the note has {len(value)} characters; keep it to {MAX_STATEMENT_CHARS} (one rule, one decision, one fact)")
    return value


def _source_of(nb_sources: list[dict[str, Any]], wanted: str) -> dict[str, Any] | None:
    path = wanted.replace("\\", "/").strip("/")
    exact = [s for s in nb_sources if s["path"] == path]
    if exact:
        return exact[0]
    tail = [s for s in nb_sources if s["path"].endswith("/" + path) or path.endswith("/" + s["path"].split("/", 1)[-1])]
    return tail[0] if len(tail) == 1 else None


def related(text: str, subject: str | None, notebook: match.Notebook, exclude: str = "") -> list[dict[str, Any]]:
    """Claims that look like this text: the same subject, or a quarter of the content words."""
    words = content_words(text)
    found = []
    for claim in notebook.claims:
        if claim.name == exclude:
            continue
        score = jaccard(words, claim.words)
        same = bool(subject) and claim.subject == subject
        if same or score >= RELATED_MIN:
            found.append((-(score + (0.5 if same else 0)), claim.name, claim))
    found.sort()
    return [{"name": c.name, "category": c.category, "status": c.status, "text": c.text, "where": c.where(),
             "similarity": round(-neg, 3)} for neg, _, c in found[:RELATED_MAX]]


def capture(
    target: Target,
    text: str,
    category: str = "rule",
    agent: str = "agent",
    subject: str | None = None,
    projects: tuple[str, ...] = (),
    tools: tuple[str, ...] = (),
    task_kinds: tuple[str, ...] = (),
    source: str | None = None,
    line: int | None = None,
    title: str | None = None,
    today: str | None = None,
) -> dict[str, Any]:
    """Write one draft claim. Returns its name, what it was linked to and what looks like it."""
    if category not in CATEGORIES:
        raise ProtocolError(f"category must be one of {', '.join(CATEGORIES)}")
    statement = _clean(text)
    agent = " ".join((agent or "agent").split())[:60] or "agent"
    guard.refuse_unsafe(agent)
    label = CATEGORY_LABEL[category]
    today = today or date.today().isoformat()
    subject_slug = (guard.slugify(subject)[:60].strip("-") or None) if subject else None
    notebook = match.read_notebook(target.vault) if target.loaded else None

    key = normalize_text(statement)
    if notebook is not None:
        for claim in notebook.claims:
            if claim.quote and normalize_text(claim.quote) == key or normalize_text(claim.text) == key:
                return {"notebook": target.notebook, "created": False, "name": claim.name, "label": claim.label,
                        "status": claim.status, "in_force": claim.in_force, "links": [], "related": [],
                        "message": f"Already in the vault as `{claim.name}` ({claim.status}). Nothing was written."}

    ident = claim_id(f"capture:{target.notebook}", statement)
    taken = {c.name for c in notebook.claims} if notebook else set()
    name, size = node_name(subject_slug or statement, ident, category), 6
    while name in taken and size < 12:
        size += 2
        name = node_name(subject_slug or statement, ident, category, size)
    guard.check_name(name)

    props: dict[str, Any] = {
        "title": guard.clean_text(title)[:100] if title else title_of(statement),
        BODY[label]: statement,
        "status": "draft",
        "authority": "agent_note",
        "notebook": target.notebook,
        "subject": subject_slug,
        "quote": statement,
        "extracted_by": f"capture:{agent}",
        DATE[label]: today,
    }
    if label == "Memory":
        props.update(agent_origin=agent, about=subject_slug, first_seen=today)
    if label == "State":
        props["stale"] = "no"
    props = {k: v for k, v in props.items() if v is not None}

    links: list[str] = []
    scope_rows: list[tuple[str, str, dict[str, Any] | None]] = []  # label, name, props of a new node
    empty = match.Notebook(target.notebook, [], {"Tool": {}, "TaskKind": {}, "Project": {}}, [], set(), [])
    for values, scope_label in ((projects, "Project"), (tools, "Tool"), (task_kinds, "TaskKind")):
        for value in values:
            if label == "State" and scope_label != "Project":
                continue
            resolved, known = match.resolve_scope(value, scope_label, notebook or empty)
            if not resolved:
                continue
            guard.check_name(resolved)
            scope_rows.append((scope_label, resolved, None if known else {"title": guard.clean_text(value)[:100]}))

    source_row = None
    if source:
        with_sources = []
        if target.loaded:
            with open_read(target.vault) as session:
                with_sources = session.read("MATCH (s:Source) RETURN s.name AS name, s.path AS path")
        source_row = _source_of(with_sources, source)

    writer = VaultWriter(target.vault)
    with writer.session() as session:
        session.merge_nodes(label, [(name, props)])
        for scope_label, scope_name, new_props in scope_rows:
            session.merge_nodes(scope_label, [(scope_name, new_props or {})])
            session.link("APPLIES_TO", label, scope_label, [(name, scope_name, {})])
            links.append(f"APPLIES_TO {scope_label}/{scope_name}" + (" (new)" if new_props else ""))
        if source_row is not None:
            first = max(1, int(line or 1))
            session.link("MENTIONED_IN", label, "Source", [(name, source_row["name"], {
                "line_start": first, "line_end": first, "quote": statement, "copy_state": "current"})], key=("line_start",))
            links.append(f"MENTIONED_IN {source_row['path']}:{first}")
    notes = []
    if source and source_row is None:
        notes.append(f"the vault knows no file '{source}': the draft is linked to no source")
    brief.write_brief_file(target, today=today)
    after = match.read_notebook(target.vault)
    return {
        "notebook": target.notebook, "created": True, "name": name, "label": label, "status": "draft",
        "in_force": False, "links": links, "related": related(statement, subject_slug, after, exclude=name),
        "notes": notes, "message": MESSAGE,
    }


def short_text(result: dict[str, Any]) -> str:
    lines = [f"{result['message']} `{result['name']}` ({result['label']}, {result['status']})"]
    for link in result["links"]:
        lines.append(f"  linked: {link}")
    for item in result.get("related", []):
        lines.append(f"  looks like `{item['name']}` ({item['status']}, {item['similarity']}): {item['text']}")
    for note in result.get("notes", []):
        lines.append(f"  note: {note}")
    return "\n".join(lines)
