"""The JSON API of `lastro app`, with no HTTP in it: each method takes plain values and returns a dict.

    state()                         who, which notebooks, the language, read-only or not, the counts (of cards)
    queue()                         the open and deferred items as cards (see cards.py), most urgent first;
                                    items about the same places with the same title are one card (twins)
    decide(item, effect, ...)       one answer, written by `lastro decide`'s own code: the Resolution node
                                    and the decisions log beside each vault, for the item and its twins.
                                    Nothing else records it.
    tree()                          every note of the workspace, by notebook and memory
    read_file(path)                 one note, its sha256, and what Lastro knows about each of its lines
    save_file(path, text, sha256)   write one note, only from the sha256 it was read at (files.py)
    capture(notebook, text, near)   a new rule as a draft, by the protocol's own capture (QA-2026-12-10 F-16)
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
from lastro.app.knowledge import PRIORITY_RANK, Knowledge, Snapshot, claim_text
from lastro.decide import ANSWERS, DecideError, Where, item_name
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
    source: str = ""                  # "scan": opened by `lastro scan --app`, which never builds a decision queue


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


def _shows(card: tuple[set[str], set[tuple]] | None, claim: str, places: list[tuple]) -> bool:
    """Whether a card (the claims of its sides, their places) shows `claim`: one of its sides is the claim, or is
    written at one of the claim's places. A card not found (none waiting) is kept as it was."""
    if card is None:
        return True
    claims, at = card
    return claim in claims or any(p in at for p in places)


class Api:
    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.files = Files(ctx.where, ctx.read_only, ctx.backups)
        if ctx.demo and ctx.where.workspace is not None:  # the invented notebook: its place in the repository
            self.files.demo_copy = Path(ctx.where.workspace.source).parent
        self.knowledge = Knowledge(ctx.where.vaults)
        self.graphs = Graphs(ctx.where.vaults, ctx.workdir / "graph", ctx.lang)
        self.records = _records(ctx.resolutions)

    # --- state and queue --------------------------------------------------------------

    def _cases(self, snap: Snapshot) -> list[list[dict[str, Any]]]:
        """The waiting items as cases, most urgent first: twins (cards.twins) are one case, led by the
        most urgent of them. The queue, the counts and a decision all read this, so they agree."""
        waiting = [i for i in snap.items.values() if i.get("status") in ("open", "deferred")]
        waiting.sort(key=lambda i: (i.get("status") == "deferred", PRIORITY_RANK.get(i.get("priority"), 9), i["name"]))
        return cards.twins(snap, waiting)

    def counts(self, snap: Snapshot | None = None) -> dict[str, int]:
        """Cards, not items: a case left by three detectors counts once."""
        snap = snap or self.knowledge.get()
        cases = self._cases(snap)
        decided = [i for i in snap.items.values() if i.get("status") not in ("open", "deferred")]
        return {"waiting": len(cases), "blocking": sum(1 for c in cases if c[0].get("priority") == "blocking"),
                "important": sum(1 for c in cases if c[0].get("priority") == "important"),
                "decided": len(cards.twins(snap, decided))}

    def state(self) -> dict[str, Any]:
        ws = self.ctx.where.workspace
        return {
            "lang": self.ctx.lang, "read_only": self.ctx.read_only, "demo": self.ctx.demo, "source": self.ctx.source or None,
            "owner": (ws.reader_context.get("owner") if ws else None) or "",
            "notebooks": self.graphs.notebooks(),
            "counts": self.counts(),
        }

    def queue(self) -> dict[str, Any]:
        snap = self.knowledge.get()
        items = [cards.card(snap, case[0], self.records.get(case[0]["name"]), self.ctx.lang, case[1:])
                 for case in self._cases(snap)]
        # each side names the real place of its file, so two copies in different folders read apart
        for item in items:
            for side in item.get("sides") or []:
                if side.get("path"):
                    origin = self.files.origin(side["path"])
                    if origin:
                        side["origin"] = origin
        return {"items": items, "counts": self.counts(snap)}

    def decide(self, item: Any, effect: Any, text: Any = None, reason: Any = None) -> dict[str, Any]:
        """One answer on a card: the item and each of its twins the answer is valid for, one `record.decide`
        per item (each with its own Resolution node and log line). A twin that refuses is left as it is
        and named in `skipped`; the card's own item must take the answer."""
        from lastro.decide import record

        if self.ctx.read_only:
            raise ApiError(403, "read only", "this app runs with --read-only: no decision is recorded")
        if not isinstance(item, str) or effect not in ANSWERS:
            raise ApiError(400, "bad decision", f"send the item (r-...) and an effect: {', '.join(ANSWERS)}")
        for value, limit, what in ((text, MAX_STATEMENT_CHARS, "text"), (reason, MAX_WHY_CHARS, "reason")):
            if value is not None and (not isinstance(value, str) or len(value) > limit):
                raise ApiError(400, "bad decision", f"{what} must be text of at most {limit} characters")
        try:
            name = item_name(item)
        except DecideError as exc:
            raise ApiError(400, "bad decision", str(exc)) from None
        snap = self.knowledge.get()
        case = next((c for c in self._cases(snap) if any(i["name"] == name for i in c)), [])
        others = [i for i in case if i["name"] != name]
        try:
            result = record.decide(self.ctx.where, item, effect, text=text or None, reason=reason or None)
        except (DecideError, GuardError) as exc:
            raise ApiError(409 if "already" in str(exc) else 400, "not recorded", str(exc)) from None
        decided, skipped = [result["item"]], []
        for twin in others:
            if not cards.allowed(twin, effect):
                skipped.append(twin["name"])
                continue
            try:
                record.decide(self.ctx.where, twin["name"], effect, text=text or None, reason=reason or None)
                decided.append(twin["name"])
            except (DecideError, GuardError):
                skipped.append(twin["name"])
        self.knowledge.drop()
        self.graphs.stale()
        return {"item": result["item"], "items": decided, "skipped": skipped, "status": result["status"],
                "previous": result["previous"], "decided_by": result["decided_by"], "decided_on": result["decided_on"],
                "counts": self.counts()}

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
        cases = self._cases(snap)
        # each waiting item names the card it is shown on, so a note counts cases as the Decisions do
        case_of = {i["name"]: case[0]["name"] for case in cases for i in case}
        # what each card shows: the claims of its sides and where they are written
        shown = {}
        for case in cases:
            found = cards.sides(snap, case[0])
            shown[case[0]["name"]] = ({s["claim"] for s in found}, {(s["path"], s["line"]) for s in found if s.get("path")})
        lines = []
        for mention in sorted(snap.by_path.get(path, []), key=lambda m: (m["line_start"] or 0, m["claim"])):
            claim = mention["claim"]
            props = snap.claims.get(claim, {})
            # every place the claim is written: a card may show it at another of them (QA-2026-12-09-206)
            places = sorted({(m["path"], m["line_start"]) for m in snap.mentions.get(claim) or [] if m.get("path")},
                            key=lambda p: (p[0], p[1] or 0))
            # an item counts on this claim only when its card shows the claim, or a side written where the claim is
            # (a twin about another claim on the same line): the card is then seen to be about this note
            items = [i for i in snap.items_about(claim) if _shows(shown.get(case_of.get(i["name"], i["name"])), claim, places)]
            lines.append({
                "line": mention["line_start"], "line_end": mention["line_end"], "claim": claim,
                "category": (props.get("label") or "").lower(), "status": props.get("status"),
                "text": claim_text(props), "copy_state": mention.get("copy_state"), "weight": props.get("weight"),
                "places": [f"{p}:{n}" if n else p for p, n in places],
                "notebooks": sorted(snap.notebooks_of_claim.get(claim, ())),
                "items": [{"id": i["name"], "card": case_of.get(i["name"], i["name"]), "priority": i.get("priority"),
                           "kind": i.get("kind")} for i in items],
            })
        readers = [{"agent": agent, "mode": mode} for agent, mode in sorted(snap.loads.get(path, {}).items())]
        return {"readers": readers, "lines": lines}

    # --- a new rule (QA-2026-12-10 F-16) --------------------------------------------------

    def capture(self, notebook: Any, text: Any, near: Any = None) -> dict[str, Any]:
        """A rule written in the app, kept as a draft by the protocol's own `capture` (status draft, never in
        force until a person approves it). `near` is the node it was written beside: the draft takes that
        claim's subject, so the two come back together as related."""
        from lastro.protocol.capture import capture
        from lastro.protocol.context import ProtocolError, Target

        if self.ctx.read_only:
            raise ApiError(403, "read only", "this app runs with --read-only: no rule is written")
        vault = next((v for v in self.ctx.where.vaults if v.notebook == notebook), None) if isinstance(notebook, str) else None
        if vault is None:
            raise ApiError(404, "unknown notebook", "give one of the app's notebooks")
        if not isinstance(text, str) or not text.strip():
            raise ApiError(400, "no text", "write the rule")
        if len(text) > MAX_STATEMENT_CHARS:
            raise ApiError(400, "too long", f"a rule has at most {MAX_STATEMENT_CHARS} characters")
        if near is not None and not isinstance(near, str):
            raise ApiError(400, "bad note", "near is a node id or null")
        subject = (self.knowledge.get().claims.get(near) or {}).get("subject") if near else None
        ws = self.ctx.where.workspace
        entry = next((e for e in ws.all_notebooks() if e.name == notebook), None) if ws else None
        target = Target(notebook=notebook, vault=vault.path, profile=entry.profile if entry else None,
                        workspace=ws.source if ws else None)
        try:
            result = capture(target, text, category="rule", agent="lastro-app", subject=subject)
        except (ProtocolError, GuardError) as exc:
            raise ApiError(400, "not written", str(exc)) from None
        self.knowledge.drop()
        self.graphs.stale()
        return result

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
