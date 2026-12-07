"""From checked records to what one vault must hold: nodes and links, in memory.

Pure: nothing here reads or writes a vault. `load.py` reads the inputs, asks
for one plan per vault and writes it in one transaction.

Routing (`route`)
    a claim of notebook N goes to the vault of N; `global` goes to every vault
    and keeps `notebook: global`; `ambiguous` goes to the notebook of its
    source when the source belongs to a notebook (a source of the global
    notebook routes it as global). An ambiguous claim read in an agent's own
    memory goes to the routing queue (consolidation decides later), and so
    does a claim of a notebook that has no vault.

One claim, one node
    The same quote (`contracts.normalize_text`) read in several sources or by
    several platforms is one node with one MENTIONED_IN per source. A pair
    judged `copy` fuses the two nodes: the node of the winner (or of the newer
    date) stays. A mention in a file reaches the identical copies of that
    file (same bytes) loaded in the same vault.
    The label comes from the category most readers gave; the text from one
    representative reading (that category, high confidence, platform order,
    smallest claim id). A node already in the vault with the same quote keeps
    its label and name, so a second load never duplicates it.

Status, then precedence
    in_force -> active, superseded -> superseded, revoked -> archived
    ("revoked"), suspended -> archived ("suspended"), proposed -> draft,
    unknown -> under_review. When the readings of one claim disagree, the
    status (and its date) comes from the reading precedence picks: a dated
    revocation or replacement, then the owner's words, then the newer date.
    A newer State of the same subject wins alone: the older gets `stale: yes`,
    `superseded` and a SUPERSEDES from the newer. A `supersedes` pair links
    winner -> loser and the loser becomes `superseded` (an archived loser
    stays archived). A `conflicts` pair becomes CONFLICTS_WITH. Every
    resolution becomes a Resolution node, ABOUT both claims; its title names
    the winner: "<winner> over <loser>", "<a> or <b>" when the person decides,
    or the one name when both readings landed in the same node.

Copy state of a mention
    `stale` when it is the older wording of a copy pair, or when it still
    reads as in force while the claim is out of force (revoked or replaced
    elsewhere, or by a pair): that copy did not get the change. `current`
    otherwise, including the line that records the revocation itself. A
    State keeps its mentions current: an older state is history.
    `truncated` for a line of an agent's memory index (`truncated.jsonl`):
    it only sums up a note, and joins that note's node.

Unified claims (`load-graph --claims`)
    With the claims.jsonl of `lastro pairs`, each unified claim is one
    entry per platform that read it, with one MENTIONED_IN per source and
    first line of every reading it absorbed, and every id in its
    `merged_ids` resolves to its node: in pairs, in copies and in the queue.
    A queue item about one claim (a stale seal, `a == b`) gets one ABOUT.

Sources and the rest
    A vault holds every source of its notebook that is not excluded, every
    source a claim of the vault cites, and every source of an agent's boot
    chain that belongs to this notebook, to the global notebook or to an
    agent memory. Agents get LOADS (order, mode); CITES joins two loaded
    sources; a card becomes a Reference (FROM_SOURCE) when the source is
    research (T3, or T2 typed research or report) or when none of the
    source's claims landed in this vault, so every source of the notebook
    that was read shows it in the graph (see the `coverage` query).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any, Iterable

from lastro import guard
from lastro.graphload import weights
from lastro.schema import LinkRefused, check_link
from lastro.schema.contracts import CATEGORY_LABEL, CLAIM_CATEGORIES, PLATFORMS, normalize_text

STATUS_MAP = {
    "in_force": ("active", None),
    "superseded": ("superseded", None),
    "revoked": ("archived", "revoked"),
    "suspended": ("archived", "suspended"),
    "proposed": ("draft", None),
    "unknown": ("under_review", None),
}
LABEL_CATEGORY = {"Rule": "rule", "Decision": "decision", "State": "state", "Memory": "memory"}
DATE_FIELD = {"Rule": "date_on", "Decision": "decided_on", "State": "as_of", "Memory": "date_on"}
BODY_FIELD = {"Rule": "rule", "Decision": "statement", "State": "statement", "Memory": "statement"}
AGENT_NODES = {"claude": ("claude-code", "Claude Code"), "codex": ("codex", "Codex"), "antigravity": ("antigravity", "Antigravity")}
READ_RANK = {"always": 0, "on_task": 1, "on_demand": 2, "unreached": 3}
OUT_OF_FORCE = ("revoked", "superseded", "suspended")
AUTHORITY_RANK = {"owner_quote": 2, "owner_approved": 1, "agent_note": 0}
RESEARCH_CARDS = ("research", "report")

# Properties a load owns, per label. A value the plan leaves out is cleared,
# so a second load converges on the same notes.
MANAGED = {
    "Rule": ("title", "rule", "status", "quote", "authority", "subject", "notebook", "date_on", "date_raw",
             "weight", "weight_why", "read_mode", "confidence", "extracted_by", "review_reason"),
    "Decision": ("title", "statement", "status", "decided_on", "decided_by", "quote", "authority", "subject",
                 "notebook", "date_raw", "weight", "weight_why", "read_mode", "confidence", "extracted_by"),
    "Memory": ("title", "statement", "status", "about", "agent_origin", "quote", "authority", "subject", "notebook",
               "date_on", "date_raw", "weight", "weight_why", "read_mode", "confidence", "extracted_by"),
    "State": ("title", "statement", "status", "subject", "as_of", "stale", "quote", "authority", "notebook",
              "date_raw", "weight", "weight_why", "read_mode", "confidence", "extracted_by"),
}
DECISION_FIELDS = ("status", "decided_by", "decided_on", "reason")

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


# --- small text helpers ------------------------------------------------------------


def one_line(text: str) -> str:
    """A body or a title on one line, with no heading Relate could split on."""
    return " ".join(_CONTROL.sub(" ", text).split()).lstrip("#").strip()


def title_of(text: str, limit: int = 100) -> str:
    line = one_line(text)
    if len(line) <= limit:
        return line
    cut = line[:limit]
    space = cut.rfind(" ")
    return (cut[:space] if space >= limit // 2 else cut).rstrip(" ,;:-")


def clean_quote(text: str) -> str:
    return _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n")).strip()


def loose(text: str) -> str:
    """What two copies share when they differ only in case, accents or punctuation."""
    plain = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch))
    return " ".join(re.sub(r"[^\w]+", " ", plain).split())


def slug(text: str, limit: int = 40) -> str:
    value = guard.slugify(text or "")[:limit].strip("-")
    return value if len(value) >= 2 else ""


def node_name(base: str, ident: str, fallback: str, size: int = 6) -> str:
    """Short slug of the subject or of the first words, then `size` characters of the id."""
    words = " ".join(base.split()[:6])
    return f"{slug(words) or fallback}-{ident[2:2 + size]}"


def resolution_name(ident: str) -> str:
    value = guard.slugify(ident)[:80].strip("-")
    return value if len(value) >= 2 else "resolution-" + re.sub(r"[^0-9a-f]", "", ident.casefold())[:12]


# --- routing ---------------------------------------------------------------------------


@dataclass
class Routed:
    entry: dict[str, Any]
    route: str  # the vault's notebook, or "global"


def route(claims: list[dict[str, Any]], sources: dict[str, dict[str, Any]], vaults: Iterable[str]
          ) -> tuple[dict[str, list[Routed]], list[dict[str, Any]]]:
    """The claims of each vault, and the routing queue (one item per claim id)."""
    per: dict[str, list[Routed]] = {name: [] for name in sorted(vaults)}
    waiting: dict[str, dict[str, Any]] = {}

    def hold(entry: dict[str, Any], source: dict[str, Any], reason: str) -> None:
        item = waiting.setdefault(entry["claim_id"], {
            "claim_id": entry["claim_id"], "reason": reason, "claim": entry["claim"], "platforms": [],
            "source": {"id": source["id"], "root": source["root"], "relpath": source["relpath"],
                       "agent_origin": source.get("agent_origin")},
        })
        if entry["platform"] not in item["platforms"]:
            item["platforms"].append(entry["platform"])

    for entry in claims:
        claim = entry["claim"]
        source = sources[claim["source"]]
        notebook = claim["notebook"]
        if notebook == "ambiguous":
            if source["notebook"] == "ambiguous":
                hold(entry, source, "agent_memory")
                continue
            notebook = source["notebook"]
        if notebook == "global":
            if not per:
                hold(entry, source, "no_vault")
            for name in per:
                per[name].append(Routed(entry, "global"))
            continue
        if notebook not in per:
            hold(entry, source, "no_vault")
            continue
        per[notebook].append(Routed(entry, notebook))
    queue = [waiting[key] for key in sorted(waiting)]
    for item in queue:
        item["platforms"].sort(key=PLATFORMS.index)
    return per, queue


# --- the plan of one vault ------------------------------------------------------------


LinkKey = tuple[str, str, str, tuple[str, ...]]  # type, from label, to label, key properties


@dataclass
class Plan:
    notebook: str
    nodes: dict[str, dict[str, dict[str, Any]]] = field(default_factory=lambda: defaultdict(dict))
    links: dict[LinkKey, dict[tuple[Any, ...], dict[str, Any]]] = field(default_factory=lambda: defaultdict(dict))
    claim_node: dict[str, tuple[str, str]] = field(default_factory=dict)  # claim id -> (label, name)
    notes: Counter[str] = field(default_factory=Counter)
    refused: list[dict[str, str]] = field(default_factory=list)

    def node(self, label: str, name: str, props: dict[str, Any]) -> None:
        self.nodes[label].setdefault(name, {}).update(props)

    def link(self, rel_type: str, from_label: str, a: str, to_label: str, b: str,
             props: dict[str, Any] | None = None, key: tuple[str, ...] = ()) -> bool:
        """Record a link if the ontology declares it; otherwise note why it was left out."""
        try:
            check_link(rel_type, from_label, to_label)
        except LinkRefused as exc:
            self.refused.append({"type": rel_type, "from": f"{from_label}/{a}", "to": f"{to_label}/{b}", "why": str(exc)})
            self.notes["links_refused"] += 1
            return False
        props = props or {}
        ident = (a, b) + tuple(props.get(k) for k in key)
        self.links[(rel_type, from_label, to_label, key)].setdefault(ident, props)
        return True

    def count_links(self) -> dict[str, int]:
        totals: Counter[str] = Counter()
        for (rel_type, _, _, _), rows in self.links.items():
            totals[rel_type] += len(rows)
        return dict(sorted(totals.items()))

    def count_nodes(self) -> dict[str, int]:
        return {label: len(rows) for label, rows in sorted(self.nodes.items()) if rows}


@dataclass
class _Group:
    """The readings of one normalized quote in this vault."""

    key: str
    items: list[Routed]
    entries: list[dict[str, Any]] = field(default_factory=list)
    category: str = ""
    rep: dict[str, Any] = field(default_factory=dict)
    date: str | None = None
    winner: bool = False
    index: bool = False  # read in an agent's memory index: its mentions are truncated

    @property
    def min_id(self) -> str:
        return min(e["claim_id"] for e in self.entries)


def _representative(entries: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    counts = Counter(e["claim"]["category"] for e in entries)
    category = max(CLAIM_CATEGORIES, key=lambda c: (counts[c], -CLAIM_CATEGORIES.index(c)))
    candidates = [e for e in entries if e["claim"]["category"] == category]
    rep = min(candidates, key=lambda e: (e["claim"]["confidence"] != "high", PLATFORMS.index(e["platform"]), e["claim_id"]))
    return category, rep


def status_reading(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """The reading that sets the status of a claim read in several places.

    Precedence, as in the plan (4.3): a dated revocation or replacement wins;
    then the owner's words over an agent's note; then the newer date; then a
    reading in force over a proposal. Ties go to the smallest claim id.
    """
    ordered = sorted(entries, key=lambda e: (e["claim_id"], PLATFORMS.index(e["platform"])))
    return max(ordered, key=lambda e: (
        e["claim"]["status"] in OUT_OF_FORCE and bool(e["claim"].get("date")),
        AUTHORITY_RANK[e["claim"]["authority"]],
        e["claim"].get("date") or "",
        e["claim"]["status"] == "in_force",
    ))


def _group_date(rep: dict[str, Any], entries: list[dict[str, Any]]) -> str | None:
    if rep["claim"].get("date"):
        return rep["claim"]["date"]
    dates = sorted(e["claim"]["date"] for e in entries if e["claim"].get("date"))
    return dates[0] if dates else None


class _Union:
    def __init__(self, keys: Iterable[str]) -> None:
        self.parent = {k: k for k in keys}

    def find(self, key: str) -> str:
        while self.parent[key] != key:
            self.parent[key] = self.parent[self.parent[key]]
            key = self.parent[key]
        return key

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def loaded_sources(notebook: str, routed: list[Routed], sources: dict[str, dict[str, Any]],
                   chains: dict[str, list[dict[str, Any]]]) -> set[str]:
    own = {sid for sid, r in sources.items() if r["notebook"] == notebook and not r.get("excluded")}
    cited = {item.entry["claim"]["source"] for item in routed}
    chain = {
        e["source_id"] for entries in chains.values() for e in entries
        if sources[e["source_id"]]["notebook"] in (notebook, "global", "ambiguous") and not sources[e["source_id"]].get("excluded")
    }
    return own | cited | chain


def plan_vault(
    notebook: str,
    routed: list[Routed],
    inputs: Any,
    today: str,
    models: dict[str, str],
    existing: list[dict[str, Any]] | None = None,
    existing_resolutions: dict[str, str | None] | None = None,
    lang: str = "en",
) -> Plan:
    """Everything one vault must hold after this load. `lang` is the language of `weight_why` (en or pt).

    `existing` lists the claim nodes already in the vault ({label, name, quote}),
    so a node keeps its name across loads. `existing_resolutions` maps the
    Resolution nodes already there to their status: a decision a person took
    in the vault is never reset by a load that still says `open`.
    """
    sources: dict[str, dict[str, Any]] = inputs.sources
    plan = Plan(notebook)
    loaded = loaded_sources(notebook, routed, sources, inputs.chains)

    copies: dict[str, list[str]] = defaultdict(list)
    for sid in sorted(loaded):
        copies[sources[sid].get("duplicate_of") or sid].append(sid)

    def reach(sid: str) -> list[str]:
        """The source and its identical copies loaded in this vault."""
        root = sources[sid].get("duplicate_of") or sid
        return sorted(set(copies.get(root, [])) | {sid})

    # 1. one group per normalized quote
    by_key: dict[str, list[Routed]] = defaultdict(list)
    for item in routed:
        by_key[normalize_text(item.entry["claim"]["quote"])].append(item)
    groups: dict[str, _Group] = {}
    for key in sorted(by_key):
        items = sorted(by_key[key], key=lambda r: (r.entry["claim_id"], PLATFORMS.index(r.entry["platform"])))
        group = _Group(key, items, [r.entry for r in items])
        group.category, group.rep = _representative(group.entries)
        group.date = _group_date(group.rep, group.entries)
        groups[key] = group
    group_of: dict[str, str] = {}  # claim id (or an id a unified claim absorbed) -> group
    for key, g in groups.items():
        for e in g.entries:
            group_of[e["claim_id"]] = key
            for absorbed in e.get("merged_ids", ()):
                group_of[absorbed] = key
    plan.notes["claims_routed"] = len(routed)
    plan.notes["quotes"] = len(groups)

    # 2. copies judged by a pair fuse their groups; a line of a memory index joins the note it sums up
    union = _Union(groups)
    for pair in inputs.pairs:
        if pair["verdict"] != "copy" or pair["a"] not in group_of or pair["b"] not in group_of:
            continue
        ka, kb = group_of[pair["a"]], group_of[pair["b"]]
        if ka != kb:
            union.union(ka, kb)
            plan.notes["copies_fused"] += 1
        if pair["winner"]:
            groups[group_of[pair[pair["winner"]]]].winner = True
    for index, note in inputs.truncated:
        if index not in group_of:
            continue
        groups[group_of[index]].index = True
        plan.notes["truncated_mentions"] += 1
        if note in group_of and group_of[note] != group_of[index]:
            union.union(group_of[index], group_of[note])
    components: dict[str, list[_Group]] = defaultdict(list)
    for key in sorted(groups):
        components[union.find(key)].append(groups[key])

    existing_by_quote: dict[str, tuple[str, str]] = {}
    for row in sorted(existing or [], key=lambda r: (r["name"], r["label"])):
        if row.get("quote"):
            existing_by_quote.setdefault(normalize_text(row["quote"]), (row["label"], row["name"]))

    taken = {(row["label"], row["name"]) for row in existing or []}  # a new name never lands on another claim's node
    used: set[tuple[str, str]] = set()
    nodes: list[dict[str, Any]] = []  # one per component: label, name, canonical, groups, props
    for root in sorted(components):
        comp = components[root]
        best = max((not g.index, g.winner, g.date or "", len(g.entries)) for g in comp)
        canonical = min((g for g in comp if (not g.index, g.winner, g.date or "", len(g.entries)) == best), key=lambda g: g.min_id)
        rep = canonical.rep
        label, name = existing_by_quote.get(canonical.key, (None, None))
        if label is None:
            label = CATEGORY_LABEL[canonical.category]
            claim = rep["claim"]
            size = 6
            name = node_name(claim.get("subject") or claim["statement"], canonical.min_id, LABEL_CATEGORY[label])
            while ((label, name) in used or (label, name) in taken) and size < 12:
                size += 2
                name = node_name(claim.get("subject") or claim["statement"], canonical.min_id, LABEL_CATEGORY[label], size)
        else:
            plan.notes["names_kept"] += 1
        used.add((label, name))
        node = {"label": label, "name": name, "canonical": canonical, "groups": comp}
        nodes.append(node)
        for group in comp:
            for entry in group.entries:
                plan.claim_node[entry["claim_id"]] = (label, name)
                for absorbed in entry.get("merged_ids", ()):
                    plan.claim_node[absorbed] = (label, name)
            if group is not canonical and group.key in existing_by_quote and existing_by_quote[group.key] != (label, name):
                # an earlier load made a node of this copy: it stops holding, and stays
                old_label, old_name = existing_by_quote[group.key]
                plan.node(old_label, old_name, {"status": "superseded"})
                plan.link("SUPERSEDES", label, name, old_label, old_name)
                plan.notes["earlier_copies_superseded"] += 1

    # 3. node properties: the text of the representative reading, the status of the reading precedence picks
    for node in nodes:
        label, name, canonical = node["label"], node["name"], node["canonical"]
        claim = canonical.rep["claim"]
        every = [e for g in node["groups"] for e in g.entries]
        decisive = status_reading(every)["claim"]
        status, reason = STATUS_MAP[decisive["status"]]
        routes = {item.route for item in canonical.items}  # a local copy of a global rule stays global
        props: dict[str, Any] = {key: None for key in MANAGED[label]}
        props.update({
            "title": title_of(claim["statement"]),
            BODY_FIELD[label]: one_line(claim["statement"]),
            "status": status,
            "quote": clean_quote(claim["quote"]),
            "authority": decisive["authority"],
            "notebook": "global" if routes == {"global"} else notebook,
            "confidence": claim["confidence"],
            "extracted_by": ",".join(sorted({f"{e['platform']}:{models.get(e['platform'], e['platform'])}" for e in every})),
            DATE_FIELD[label]: decisive.get("date") or canonical.date,
            "date_raw": decisive.get("date_raw") or claim.get("date_raw"),
        })
        if "subject" in props:
            props["subject"] = claim.get("subject") or next((e["claim"]["subject"] for e in every if e["claim"].get("subject")), None)
        if label == "Rule":
            props["review_reason"] = reason
        if label == "Decision":
            props["decided_by"] = decisive.get("decided_by") or claim.get("decided_by")
        if label == "State":
            props["stale"] = "no"
        if label == "Memory":
            props["about"] = props["subject"]
            props["agent_origin"] = sources[claim["source"]].get("agent_origin")
        node["props"] = props

    # 4. a newer State of the same subject wins alone
    by_subject: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for node in nodes:
        if node["label"] == "State" and node["props"].get("subject"):
            by_subject[node["props"]["subject"]].append(node)
    for subject in sorted(by_subject):
        states = by_subject[subject]
        dated = [n for n in states if n["props"]["as_of"]]
        if len(states) < 2 or not dated:
            continue
        newest_date = max(n["props"]["as_of"] for n in dated)
        newest = min((n for n in dated if n["props"]["as_of"] == newest_date), key=lambda n: n["name"])
        for old in states:
            if old["props"]["as_of"] and old["props"]["as_of"] >= newest_date:
                continue
            old["props"].update({"stale": "yes", "status": "superseded"})
            plan.link("SUPERSEDES", "State", newest["name"], "State", old["name"])
            plan.notes["states_made_stale"] += 1

    # 5. pairs: supersedes and conflicts
    by_name = {(n["label"], n["name"]): n for n in nodes}
    for pair in inputs.pairs:
        if pair["verdict"] not in ("supersedes", "conflicts"):
            continue
        a, b = plan.claim_node.get(pair["a"]), plan.claim_node.get(pair["b"])
        if a is None or b is None:
            plan.notes["pairs_outside_vault"] += 1
            continue
        if a == b:
            plan.notes["pairs_same_node"] += 1
            continue
        if pair["verdict"] == "supersedes":
            winner, loser = (a, b) if pair["winner"] == "a" else (b, a)
            plan.link("SUPERSEDES", winner[0], winner[1], loser[0], loser[1])
            target = by_name[loser]["props"]
            if target["status"] != "archived":
                target["status"] = "superseded"
            if loser[0] == "State":
                target["stale"] = "yes"
            plan.notes["pairs_supersedes"] += 1
        else:
            try:
                check_link("CONFLICTS_WITH", a[0], b[0])
                plan.link("CONFLICTS_WITH", a[0], a[1], b[0], b[1])
            except LinkRefused:
                plan.link("CONFLICTS_WITH", b[0], b[1], a[0], a[1])
            plan.notes["pairs_conflicts"] += 1

    # 6. mentions. A copy is stale when it is an older wording (copy pair), or when it still
    #    reads as in force while the claim is out of force (revoked, replaced) elsewhere. A
    #    unified claim (`lastro pairs`) brings the source and lines of every reading it absorbed.
    #    A line of an agent's memory index only sums up a note: its mention is truncated.
    mentions: dict[tuple[str, str], list[str]] = defaultdict(list)  # node -> sources mentioned
    for node in nodes:
        canonical, label, name = node["canonical"], node["label"], node["name"]
        out_of_force = label != "State" and node["props"]["status"] in ("superseded", "archived")
        rows = plan.links[("MENTIONED_IN", label, "Source", ("line_start",))]
        for group in [canonical] + [g for g in node["groups"] if g is not canonical]:
            older = (
                group is not canonical and loose(group.key) != loose(canonical.key)
                and bool(group.date and canonical.date and group.date < canonical.date)
            )
            readings: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for entry in group.entries:
                readings[entry["claim_id"]].append(entry)
            for cid in sorted(readings):
                entry = readings[cid][0]
                claim = entry["claim"]
                spots = entry.get("mentions")
                if not spots:
                    first, last = entry["line_fix"] or (claim["line_start"], claim["line_end"])
                    spots = [{"source": claim["source"], "line_start": first, "line_end": last, "quote": claim["quote"],
                              "marked": any(e["claim"]["status"] in OUT_OF_FORCE for e in readings[cid])}]
                for spot in spots:
                    if group.index:
                        state = "truncated"
                    else:
                        state = "stale" if older or (out_of_force and not spot["marked"]) else "current"
                    first = spot["line_start"]
                    for target in reach(spot["source"]):
                        if (name, target, first) in rows:
                            continue
                        plan.link(
                            "MENTIONED_IN", label, name, "Source", target,
                            {"line_start": first, "line_end": spot["line_end"], "quote": clean_quote(spot["quote"]),
                             "copy_state": state},
                            key=("line_start",),
                        )
                        if target not in mentions[(label, name)]:
                            mentions[(label, name)].append(target)
                        plan.notes[f"mentions_{state}"] += 1

    # 7. weight, read mode, scope, and the nodes themselves (citations count the files that mention it)
    for node in nodes:
        label, name, props = node["label"], node["name"], node["props"]
        mentioned = mentions[(label, name)]
        modes = [sources[s]["read_mode"] for s in mentioned]
        weight = weights.compute(
            LABEL_CATEGORY[label], [sources[s]["file_kind"] for s in mentioned], modes, len(mentioned),
            props["authority"], props[DATE_FIELD[label]], today, lang,
        )
        props["weight"], props["weight_why"] = weight.value, weight.why
        props["read_mode"] = min(modes, key=READ_RANK.__getitem__) if modes else None
        plan.node(label, name, props)
        scope: dict[str, set[str]] = {}
        for group in node["groups"]:
            for entry in group.entries:
                for axis, values in (entry["claim"].get("scope") or {}).items():
                    scope.setdefault(axis, set()).update(values)
        for axis, target_label in (("projects", "Project"), ("tools", "Tool"), ("task_kinds", "TaskKind")):
            for value in sorted(scope.get(axis, ())):
                target = slug(value, 80)
                if not target:
                    continue
                if plan.link("APPLIES_TO", label, name, target_label, target):
                    plan.node(target_label, target, {"title": value.strip()[:100]})

    # 8. sources, agents, citations
    for sid in sorted(loaded):
        record = sources[sid]
        props = {
            "path": f"{record['root']}/{record['relpath']}", "sha256": record["sha256"], "layer": record["layer"],
            "kind": record["file_kind"], "tokens": record["tokens"], "read_mode": record["read_mode"],
            "weight_class": record["weight_class"], "agent_origin": record.get("agent_origin"),
            "notebook": record["notebook"], "mtime": record["mtime"],
        }
        plan.node("Source", sid, props)
        for target in record.get("links") or ():
            if target in loaded and target != sid:
                plan.link("CITES", "Source", sid, "Source", target)
    for agent in sorted(inputs.chains):
        agent_name, agent_title = AGENT_NODES.get(agent, (agent, agent))
        entries = [e for e in inputs.chains[agent] if e["source_id"] in loaded]
        always = [sources[e["source_id"]]["relpath"] for e in entries if e["mode"] == "always"]
        plan.node("Agent", agent_name, {"title": agent_title, "entry_points": ",".join(always) or None})
        for entry in entries:
            plan.link("LOADS", "Agent", agent_name, "Source", entry["source_id"], {"order": entry["order"], "mode": entry["mode"]})

    # 9. cards become references
    landed = {s for targets in mentions.values() for s in targets}
    for sid in sorted(loaded):
        record = sources[sid]
        if record["notebook"] != notebook:
            continue
        found = inputs.cards.get(sid) or inputs.cards.get(record.get("duplicate_of") or "")
        if found is None:
            continue
        card = found["card"]
        research = record["layer"] == "T3" or (record["layer"] == "T2" and card["type"] in RESEARCH_CARDS)
        if not research and sid in landed:
            continue
        stem = PurePosixPath(record["relpath"]).stem.replace("-", " ").replace("_", " ")
        ref, size = node_name(stem, sid, "reference"), 6
        while ref in plan.nodes["Reference"] and size < 12:  # two files with the same name and id prefix
            size += 2
            ref = node_name(stem, sid, "reference", size)
        plan.node("Reference", ref, {
            "title": title_of(card["summary"]), "summary": one_line(card["summary"]), "date_on": card["date"],
            "tokens": record["tokens"], "has_decision": "yes" if card["has_decision"] else "no",
            "notebook": record["notebook"], "source_path": f"{record['root']}/{record['relpath']}",
            "extracted_by": f"{found['platform']}:{models.get(found['platform'], found['platform'])}",
        })
        plan.link("FROM_SOURCE", "Reference", ref, "Source", sid)
        plan.notes["references"] += 1

    # 10. the decision queue
    previous = existing_resolutions or {}
    for record in inputs.resolutions:
        a, b = plan.claim_node.get(record["a"]), plan.claim_node.get(record["b"])
        if a is None or b is None:
            plan.notes["resolutions_outside_vault"] += 1
            continue
        name = resolution_name(record["id"])
        if a == b:  # two readings of one claim (a stale copy): the item is about that claim alone
            title = a[1]
        elif record["winner"]:
            winner, loser = (a, b) if record["winner"] == "a" else (b, a)
            title = f"{winner[1]} over {loser[1]}"
        else:
            title = f"{a[1]} or {b[1]}"
        props = {
            "title": title, "kind": record["resolution_kind"], "priority": record["priority"],
            "proposal": one_line(record["proposal"]), "rule_applied": record["rule_applied"],
            "status": record["status"], "decided_by": record.get("decided_by"), "decided_on": record.get("decided_on"),
            "reason": one_line(record["reason"]) if record.get("reason") else None, "notebook": record["notebook"],
        }
        if previous.get(name) not in (None, "open") and record["status"] == "open":
            for key in DECISION_FIELDS:
                props.pop(key)
            plan.notes["decisions_kept"] += 1
        plan.node("Resolution", name, props)
        plan.link("ABOUT", "Resolution", name, a[0], a[1])
        if b != a:
            plan.link("ABOUT", "Resolution", name, b[0], b[1])
        plan.notes["resolutions"] += 1
    return plan
