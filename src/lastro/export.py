"""The index file agents' hooks read, and the text block they inject.

A hook runs on every session start and before tools, so it must be fast and
must never open the Relate store (a second opener can break a checkpoint in
progress). After every operation the store writes `index.json`: the rules in
force and under review, with their scope, a one-line reason and a tag.

Each entry carries its ready-made line of text, so a hook only has to pick
the entries in scope and stop at the character limit.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Iterable

from lastro.model import tag

INDEX_SCHEMA = 1
CONTEXT_LIMIT = 1500

HEADERS = {
    "active": "Lastro rules in force here. Each one comes from a past incident; follow them.",
    "under_review": "Under review: what these depended on has changed. Ask before relying on them.",
    "more": "(+{n} more: ask the lastro rules_for tool)",
}

_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
_STATUS_ORDER = {"active": 0, "under_review": 1}

# Runs inside the store session. Scope lists are sorted in Python.
INDEX_QUERY = """
MATCH (r:Rule)
WHERE r.status IN ['active', 'under_review']
OPTIONAL MATCH (r)-[:APPLIES_TO]->(p:Project)
WITH r, collect(p.name) AS projects
OPTIONAL MATCH (r)-[:APPLIES_TO]->(t:Tool)
WITH r, projects, collect(t.name) AS tools
OPTIONAL MATCH (r)-[:APPLIES_TO]->(k:TaskKind)
WITH r, projects, tools, collect(k.name) AS task_kinds
RETURN r.name AS name, r.status AS status, r.title AS title, r.rule AS rule, r.why AS why,
       r.severity AS severity, r.enforce AS enforce, r.valid_until AS valid_until,
       r.review_reason AS review_reason, projects, tools, task_kinds
"""


def one_line(text: Any, limit: int = 200) -> str:
    """First paragraph of a text, on one line, cut at a word when it runs long."""
    if not text:
        return ""
    paragraph = str(text).strip().split("\n\n", 1)[0]
    flat = re.sub(r"\s+", " ", paragraph).strip()
    if len(flat) <= limit:
        return flat
    cut = flat[: limit - 3].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "..."


def line_for(entry: dict[str, Any]) -> str:
    """The one line of text a rule becomes when it is handed to an agent."""
    if entry["status"] == "active":
        line = f"- {entry['tag']} {entry['rule']}"
        return f"{line} Why: {entry['why']}" if entry["why"] else line
    reason = f" ({entry['review_reason']})" if entry["review_reason"] else ""
    return f"- {entry['tag']} {entry['title']}{reason}"


def build_index(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Turn the rows of INDEX_QUERY into the document written to index.json."""
    rules = []
    for row in rows:
        name = row["name"]
        entry = {
            "slug": name,
            "tag": tag(name),
            "status": row["status"],
            "title": one_line(row.get("title"), 120) or name,
            "rule": one_line(row.get("rule"), 320),
            "why": one_line(row.get("why")),
            "severity": row.get("severity") or "medium",
            "enforce": row.get("enforce") or "none",
            "valid_until": row.get("valid_until") or "",
            "review_reason": one_line(row.get("review_reason"), 240),
            "projects": sorted(row.get("projects") or []),
            "tools": sorted(row.get("tools") or []),
            "task_kinds": sorted(row.get("task_kinds") or []),
        }
        entry["line"] = line_for(entry)
        rules.append(entry)
    rules.sort(
        key=lambda r: (_STATUS_ORDER.get(r["status"], 9), _SEVERITY_ORDER.get(r["severity"], 9), r["slug"])
    )
    return {"schema": INDEX_SCHEMA, "limit": CONTEXT_LIMIT, "headers": dict(HEADERS), "rules": rules}


def dump_index(index: dict[str, Any]) -> bytes:
    """Stable bytes for an index: same vault, same file, on every system."""
    return (json.dumps(index, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def write_index(path: Path, index: dict[str, Any]) -> bool:
    """Write the index if it changed. Returns True when the file was replaced."""
    data = dump_index(index)
    try:
        if path.read_bytes() == data:
            return False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    scratch.write_bytes(data)
    os.replace(scratch, path)
    return True


def read_index(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def render_context(
    active: list[dict[str, Any]],
    under_review: list[dict[str, Any]],
    limit: int = CONTEXT_LIMIT,
    seen: Iterable[str] = (),
    headers: dict[str, str] | None = None,
) -> str:
    """The block of text a hook injects: tagged rules, most severe first, within `limit` characters.

    Rules whose slug is in `seen` were already delivered in this session and are left out.
    The hook in `sandbox/workstation/.claude/hooks/` repeats this function without
    importing it; a test keeps the two in step.
    """
    headers = headers or HEADERS
    skip = set(seen)
    active = [r for r in active if r["slug"] not in skip]
    under_review = [r for r in under_review if r["slug"] not in skip]

    lines: list[str] = []
    if active:
        lines.append(headers["active"])
        lines.extend(entry["line"] for entry in active)
    if under_review:
        lines.append(headers["under_review"])
        lines.extend(entry["line"] for entry in under_review)
    full = "\n".join(lines)
    if len(full) <= limit:
        return full

    # Too long: keep what fits and say how many were left out.
    total = len(active) + len(under_review)
    budget = limit - 60  # room for the closing note
    kept: list[str] = []
    size = 0
    for line in lines:
        extra = len(line) + (1 if kept else 0)
        if size + extra > budget:
            break
        kept.append(line)
        size += extra
    while kept and not kept[-1].startswith("- "):
        kept.pop()  # do not leave a heading with nothing under it
    shown = sum(1 for line in kept if line.startswith("- "))
    kept.append(headers["more"].format(n=total - shown))
    return "\n".join(kept)
