"""The JSON API of `lastro app`, with no HTTP in it: each method takes plain values and returns a dict.

    state()                         who, which notebooks, the language, read-only or not, the counts
    queue()                         the open and deferred items as cards (see cards.py), most urgent first
    decide(item, effect, ...)       one answer, written by `lastro decide`'s own code: the Resolution node
                                    and the decisions log beside each vault. Nothing else records it.
    tree()                          every note of the workspace, by notebook and memory
    read_file(path)                 one note, its sha256, and what Lastro knows about each of its lines
    save_file(path, text, sha256)   write one note, only from the sha256 it was read at (files.py)
    graph() / node(notebook, id)    the notebooks with a map, and what the map knows about one node

Errors are `ApiError`, which the server turns into RFC 9457 problem details.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lastro.app import cards
from lastro.app.files import FileError, Files
from lastro.app.graphs import Graphs
from lastro.app.knowledge import PRIORITY_RANK, Knowledge, claim_text
from lastro.decide import ANSWERS, DecideError, Where
from lastro.guard import GuardError
from lastro.schema.contracts import MAX_STATEMENT_CHARS, MAX_WHY_CHARS


class ApiError(Exception):
    def __init__(self, status: int, title: str, detail: str):
        super().__init__(detail)
        self.status, self.title, self.detail = status, title, detail


@dataclass
class Context:
    """Everything one running app works on."""

    where: Where
    lang: str
    read_only: bool
    workdir: Path                     # the app's own temporary folder (graph pages)
    backups: Path | None
    resolutions: list[Path] = field(default_factory=list)   # resolutions.jsonl files, for `options`
    demo: bool = False


def _records(paths: list[Path]) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for path in paths:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict) and record.get("kind") == "resolution" and isinstance(record.get("id"), str):
                found[record["id"]] = record
    return found


class Api:
    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.files = Files(ctx.where, ctx.read_only, ctx.backups)
        self.knowledge = Knowledge(ctx.where.vaults)
        self.graphs = Graphs(ctx.where.vaults, ctx.workdir / "graph", ctx.lang)
        self.records = _records(ctx.resolutions)

    # --- state and queue --------------------------------------------------------------

    def state(self) -> dict[str, Any]:
        snap = self.knowledge.get()
        waiting = [i for i in snap.items.values() if i.get("status") in ("open", "deferred")]
        ws = self.ctx.where.workspace
        return {
            "lang": self.ctx.lang, "read_only": self.ctx.read_only, "demo": self.ctx.demo,
            "owner": (ws.reader_context.get("owner") if ws else None) or "",
            "notebooks": self.graphs.notebooks(),
            "counts": {"waiting": len(waiting), "blocking": sum(1 for i in waiting if i.get("priority") == "blocking"),
                       "important": sum(1 for i in waiting if i.get("priority") == "important"),
                       "decided": sum(1 for i in snap.items.values() if i.get("status") not in ("open", "deferred"))},
        }

    def queue(self) -> dict[str, Any]:
        snap = self.knowledge.get()
        waiting = [i for i in snap.items.values() if i.get("status") in ("open", "deferred")]
        waiting.sort(key=lambda i: (i.get("status") == "deferred", PRIORITY_RANK.get(i.get("priority"), 9), i["name"]))
        return {"items": [cards.card(snap, i, self.records.get(i["name"]), self.ctx.lang) for i in waiting],
                "counts": self.state()["counts"]}

    def decide(self, item: Any, effect: Any, text: Any = None, reason: Any = None) -> dict[str, Any]:
        from lastro.decide import record

        if self.ctx.read_only:
            raise ApiError(403, "read only", "this app runs with --read-only: no decision is recorded")
        if not isinstance(item, str) or effect not in ANSWERS:
            raise ApiError(400, "bad decision", f"send the item (r-...) and an effect: {', '.join(ANSWERS)}")
        for value, limit, what in ((text, MAX_STATEMENT_CHARS, "text"), (reason, MAX_WHY_CHARS, "reason")):
            if value is not None and (not isinstance(value, str) or len(value) > limit):
                raise ApiError(400, "bad decision", f"{what} must be text of at most {limit} characters")
        try:
            result = record.decide(self.ctx.where, item, effect, text=text or None, reason=reason or None)
        except (DecideError, GuardError) as exc:
            raise ApiError(409 if "already" in str(exc) else 400, "not recorded", str(exc)) from None
        self.knowledge.drop()
        self.graphs.stale()
        return {"item": result["item"], "status": result["status"], "previous": result["previous"],
                "decided_by": result["decided_by"], "decided_on": result["decided_on"],
                "counts": self.state()["counts"]}

    # --- files --------------------------------------------------------------------------

    def tree(self) -> dict[str, Any]:
        return {"roots": self.files.tree(), "read_only": self.ctx.read_only}

    def read_file(self, path: Any) -> dict[str, Any]:
        try:
            note = self.files.read(path)
        except FileError as exc:
            raise ApiError(exc.status, exc.title, exc.detail) from None
        note["facts"] = self.facts(note["path"])
        return note

    def save_file(self, path: Any, text: Any, sha: Any) -> dict[str, Any]:
        try:
            saved = self.files.save(path, text, sha)
        except FileError as exc:
            raise ApiError(exc.status, exc.title, exc.detail) from None
        return saved

    def facts(self, path: str) -> dict[str, Any]:
        """What Lastro knows about a file: who reads it, and each claim on its lines with the items about it."""
        snap = self.knowledge.get()
        lines = []
        for mention in sorted(snap.by_path.get(path, []), key=lambda m: (m["line_start"] or 0, m["claim"])):
            props = snap.claims.get(mention["claim"], {})
            items = snap.items_about(mention["claim"])
            lines.append({
                "line": mention["line_start"], "line_end": mention["line_end"], "claim": mention["claim"],
                "category": (props.get("label") or "").lower(), "status": props.get("status"),
                "text": claim_text(props), "copy_state": mention.get("copy_state"), "weight": props.get("weight"),
                "notebooks": sorted(snap.notebooks_of_claim.get(mention["claim"], ())),
                "items": [{"id": i["name"], "priority": i.get("priority"), "kind": i.get("kind")} for i in items],
            })
        readers = [{"agent": agent, "mode": mode} for agent, mode in sorted(snap.loads.get(path, {}).items())]
        return {"readers": readers, "lines": lines}

    # --- the map ------------------------------------------------------------------------

    def graph(self) -> dict[str, Any]:
        names = self.graphs.notebooks()
        return {"notebooks": names, "default": names[0] if names else None}

    def graph_data(self, notebook: Any) -> dict[str, Any]:
        """The skeleton (graph-data contract v1) and the slice names of one notebook, for mountGraph."""
        if notebook not in self.graphs.vaults:
            raise ApiError(404, "unknown notebook", "give a notebook with a map")
        return self.graphs.data(notebook)

    def graph_detail(self, notebook: Any, group: Any) -> dict[str, Any]:
        """The detail of one group, when the graph asks for it."""
        if notebook not in self.graphs.vaults or not isinstance(group, str):
            raise ApiError(404, "unknown group", "give a notebook with a map and a group of it")
        found = self.graphs.detail(notebook, group)
        if found is None:
            raise ApiError(404, "unknown group", f"{group} is not a group of the map of {notebook}")
        return found

    def node(self, notebook: Any, node_id: Any) -> dict[str, Any]:
        if notebook not in self.graphs.vaults or not isinstance(node_id, str):
            raise ApiError(404, "unknown node", "give a notebook with a map and a node id")
        found = self.graphs.node(notebook, node_id)
        if found is None:
            raise ApiError(404, "unknown node", f"{node_id} is not on the map of {notebook}")
        return found
