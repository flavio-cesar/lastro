"""timeline: the history of one claim, from the `timeline` named query.

    lastro timeline --workspace FILE [--notebook N] CLAIM

CLAIM is the name of a claim node (what `brief` and `check-action` show between
backticks). A name that is not a claim lists up to five claims whose name or
title holds the words given, so the agent can ask again.
"""

from __future__ import annotations

from typing import Any

from lastro.graphload import queries as named
from lastro.protocol import match
from lastro.protocol.context import ProtocolError, Target

EVENT_TEXT = {
    "stated": "stated", "mentioned": "mentioned in", "superseded_by": "replaced by", "supersedes": "replaces",
    "queue": "queue item",
}


def run(target: Target, claim: str) -> dict[str, Any]:
    name = (claim or "").strip()
    if not name:
        raise ProtocolError("give the name of a claim")
    if not target.loaded:
        raise ProtocolError("the vault was never loaded: there is no history yet")
    rows = named.run(target.vault, "timeline", {"claim": name})
    if rows:
        notebook = match.read_notebook(target.vault)
        found = notebook.by_name().get(name)
        head = {"name": name, "category": found.category if found else None, "status": found.status if found else None,
                "text": found.text if found else None}
        return {"notebook": target.notebook, "claim": head, "events": rows, "suggestions": [],
                "message": f"{len(rows)} event(s)"}
    words = [w for w in name.casefold().replace("-", " ").split() if len(w) > 2]
    notebook = match.read_notebook(target.vault)
    suggestions = [
        {"name": c.name, "status": c.status, "title": c.title}
        for c in notebook.claims
        if words and all(w in (c.name + " " + c.title).casefold().replace("-", " ") for w in words)
    ][:5]
    return {"notebook": target.notebook, "claim": None, "events": [], "suggestions": suggestions,
            "message": f"no claim named '{name}'" + (": did you mean one of these?" if suggestions else "")}


def short_text(result: dict[str, Any]) -> str:
    if not result["events"]:
        lines = [result["message"]]
        lines += [f"  `{s['name']}` ({s['status']}): {s['title']}" for s in result["suggestions"]]
        return "\n".join(lines)
    head = result["claim"]
    lines = [f"`{head['name']}` ({head['category']}, {head['status']}): {head['text']}"]
    for row in result["events"]:
        where = f":{row['line']}" if row.get("line") else ""
        lines.append(f"  {row.get('date') or 'no date':10}  {EVENT_TEXT.get(row['event'], row['event'])} "
                     f"{row.get('other') or ''}{where}" + (f" ({row['detail']})" if row.get("detail") else ""))
    return "\n".join(lines)
