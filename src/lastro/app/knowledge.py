"""What the vaults know, read once and kept until a decision changes it.

One `Snapshot` holds, for every vault of the app: the claims, every mention
of a claim (file, lines, quote, copy state), which agent loads which file,
and the queue items with the claims they are about. The queue, the reader's
side panel and the map's drawer all read from it, so the three screens agree.

A decision changes the vaults; the app drops the snapshot and the next
request reads them again. Reading takes each vault's lock (`open_read`), so
a write under way is never read half done.
"""

from __future__ import annotations

import threading
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from lastro.decide import Vault
from lastro.graphload.vault import open_read
from lastro.schema.contracts import normalize_text

CLAIM_LABELS = ("Rule", "Decision", "State", "Memory")
_CLAIMS = "MATCH (c) WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory'] RETURN labels(c)[0] AS label, properties(c) AS props"
_MENTIONS = (
    "MATCH (c)-[m:MENTIONED_IN]->(s:Source) WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory'] "
    "RETURN labels(c)[0] AS label, c.name AS name, s.path AS path, s.read_mode AS read_mode, "
    "m.line_start AS line_start, m.line_end AS line_end, m.quote AS quote, m.copy_state AS copy_state"
)
_LOADS = "MATCH (a:Agent)-[l:LOADS]->(s:Source) RETURN a.name AS agent, s.path AS path, l.mode AS mode, l.order AS order"
_RESOLUTIONS = (
    "MATCH (q:Resolution) OPTIONAL MATCH (q)-[:ABOUT]->(x) "
    "RETURN properties(q) AS props, collect(labels(x)[0] + '/' + x.name) AS about"
)
PRIORITY_RANK = {"blocking": 0, "important": 1, "can_wait": 2}


def claim_text(props: dict[str, Any]) -> str:
    return props.get("rule") or props.get("statement") or props.get("quote") or props.get("title") or props.get("name", "")


def claim_date(props: dict[str, Any]) -> str | None:
    return props.get("date_on") or props.get("decided_on") or props.get("as_of") or props.get("first_seen")


@dataclass
class Snapshot:
    claims: dict[str, dict[str, Any]] = field(default_factory=dict)            # "Rule/x" -> props (+label)
    mentions: dict[str, list[dict[str, Any]]] = field(default_factory=lambda: defaultdict(list))   # claim id -> rows
    by_path: dict[str, list[dict[str, Any]]] = field(default_factory=lambda: defaultdict(list))    # path -> rows
    loads: dict[str, dict[str, str]] = field(default_factory=lambda: defaultdict(dict))            # path -> agent -> mode
    items: dict[str, dict[str, Any]] = field(default_factory=dict)             # r-... -> props + about + vaults
    notebooks_of_claim: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))

    def mention_for(self, claim_id: str) -> dict[str, Any] | None:
        """The mention whose quote is the claim's own quote, else the first current one, else any."""
        rows = self.mentions.get(claim_id) or []
        if not rows:
            return None
        quote = normalize_text(self.claims.get(claim_id, {}).get("quote") or "")
        exact = [r for r in rows if quote and normalize_text(r.get("quote") or "") == quote]
        current = [r for r in rows if r.get("copy_state") in (None, "current")]
        return (exact or current or rows)[0]

    def items_about(self, claim_id: str, open_only: bool = True) -> list[dict[str, Any]]:
        found = [i for i in self.items.values() if claim_id in i["about"]
                 and (not open_only or i.get("status") in ("open", "deferred"))]
        return sorted(found, key=lambda i: (PRIORITY_RANK.get(i.get("priority"), 9), i["name"]))


class Knowledge:
    """The snapshot of a set of vaults, read lazily and dropped on demand."""

    def __init__(self, vaults: list[Vault]):
        self.vaults = vaults
        self._lock = threading.Lock()
        self._snapshot: Snapshot | None = None

    def drop(self) -> None:
        with self._lock:
            self._snapshot = None

    def get(self) -> Snapshot:
        with self._lock:
            if self._snapshot is None:
                self._snapshot = self._read()
            return self._snapshot

    def _read(self) -> Snapshot:
        snap = Snapshot()
        seen_mentions: set[tuple] = set()
        for vault in self.vaults:
            with open_read(vault.path) as session:
                claims = session.read(_CLAIMS)
                mentions = session.read(_MENTIONS)
                loads = session.read(_LOADS)
                resolutions = session.read(_RESOLUTIONS)
            for row in claims:
                cid = f"{row['label']}/{row['props']['name']}"
                snap.claims.setdefault(cid, {**row["props"], "label": row["label"]})
                snap.notebooks_of_claim[cid].add(vault.notebook)
            for row in mentions:
                key = (row["label"], row["name"], row["path"], row["line_start"])
                if key in seen_mentions:
                    continue
                seen_mentions.add(key)
                cid = f"{row['label']}/{row['name']}"
                mention = {**row, "claim": cid}
                snap.mentions[cid].append(mention)
                snap.by_path[row["path"]].append(mention)
            for row in loads:
                current = snap.loads[row["path"]].get(row["agent"])
                if current != "always":
                    snap.loads[row["path"]][row["agent"]] = row["mode"]
            for row in resolutions:
                name = row["props"]["name"]
                item = snap.items.setdefault(name, {**row["props"], "about": [a for a in row["about"] if a], "vaults": []})
                item["vaults"].append(vault.notebook)
        for rows in snap.mentions.values():
            rows.sort(key=lambda r: (r["path"] or "", r["line_start"] or 0))
        return snap
