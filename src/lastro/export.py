"""The index file agents' hooks read, and the text block they inject.

A hook runs on every session start and before tools, so it must be fast and
must never open the Relate store (a second opener can break a checkpoint in
progress). After every operation the store writes `index.json`:

* the rules in force and under review, with their scope, a one-line reason,
  what to do instead, the `enforce` setting and a tag;
* the words that tell a hook which tool and which kind of task a command is,
  taken from the `match` property of the Tool and TaskKind notes.

Each entry carries its ready-made line of text, so a hook only has to pick
the entries in scope and stop at the character limit. The hook itself is
`lastro.hook`, a file with no imports outside the standard library.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Iterable

from lastro import hook
from lastro.model import tag

INDEX_SCHEMA = 2
CONTEXT_LIMIT = hook.LIMIT
HEADERS = hook.HEADERS

_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
_STATUS_ORDER = {"active": 0, "under_review": 1}

# Both run inside the store session. Lists are sorted in Python.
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
       r.how_to_apply AS how, r.severity AS severity, r.enforce AS enforce,
       toString(r.valid_until) AS valid_until, r.review_reason AS review_reason,
       projects, tools, task_kinds
"""
TRIGGER_QUERY = """
MATCH (n)
WHERE (n:Tool OR n:TaskKind) AND n.match IS NOT NULL
RETURN labels(n)[0] AS label, n.name AS name, toString(n.match) AS words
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


def phrases(words: Any) -> list[str]:
    """'git push, git  push --force' -> ['git push', 'git push --force']: the `match` of a note as a list."""
    seen: list[str] = []
    for part in str(words or "").split(","):
        phrase = " ".join(part.split()).lower()
        if phrase and phrase not in seen:
            seen.append(phrase)
    return seen


def build_index(rows: Iterable[dict[str, Any]], triggers: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    """Turn the rows of INDEX_QUERY and TRIGGER_QUERY into the document written to index.json."""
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
            "how": one_line(row.get("how"), 240),
            "severity": row.get("severity") or "medium",
            "enforce": " ".join(str(row.get("enforce") or "none").split()),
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
    words: dict[str, dict[str, list[str]]] = {"tools": {}, "task_kinds": {}}
    for row in triggers:
        found = phrases(row.get("words"))
        if found:
            words["tools" if row["label"] == "Tool" else "task_kinds"][row["name"]] = found
    return {
        "schema": INDEX_SCHEMA,
        "limit": CONTEXT_LIMIT,
        "headers": dict(HEADERS),
        "triggers": words,
        "rules": rules,
    }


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
    """The block of text a hook injects: tagged rules within `limit` characters.

    Rules whose slug is in `seen` were already delivered in this session and are
    left out. The text comes from `lastro.hook.render`, the same function the
    hook runs, so the library and the hook cannot drift apart.
    """
    skip = set(seen)
    active = [r for r in active if r["slug"] not in skip]
    under_review = [r for r in under_review if r["slug"] not in skip]
    return hook.render(active, under_review, limit, headers or HEADERS)[0]
