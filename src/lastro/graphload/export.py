"""Export a notebook vault for the graph page: the graph-data contract, version 1.

    lastro export-graph --vault <vault> --out <folder>

writes to the folder:

    skeleton.json           what the page draws first: nodes (id, type, position, size, weight,
                            flags, the detail group) and edges, checked by `validate_graph`
    details/<group>.json    what a click shows, per node: the quote, every file and line that
                            mentions it, the date, who decided, why it weighs what it weighs,
                            and its timeline; `details/queue.json` also holds the decision queue

It opens small: claims, agents, the queue items and the files agents load.
Research and reports are one Group node ("N research notes", or in Portuguese
"N pesquisas", by `lang`) whose list is in
`details/references.json`, loaded on demand. Two exports of the same vault
write the same nodes in the same places.

`collect` builds the nodes with everything but their position; `place` puts
them on the canvas. The page's own layout (rings by hierarchy, sectors by
subject, order by weight) is `lastro.graphview.layout`, which replaces
`place` once it is merged.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from lastro.graphload.vault import ReadSession, open_read
from lastro.graphview.layout import layout
from lastro.schema.contracts import GRAPH_DATA_VERSION, validate_graph

CLAIM_LABELS = ("Rule", "Decision", "State", "Memory")
GROUP_SIZE = 250  # nodes per detail file
OPEN = ("open", "deferred")

_CLAIMS = (
    "MATCH (c) WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory'] "
    "RETURN labels(c)[0] AS label, properties(c) AS props"
)
_MENTIONS = (
    "MATCH (c)-[m:MENTIONED_IN]->(s:Source) WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory'] "
    "RETURN labels(c)[0] AS label, c.name AS name, s.name AS source, s.path AS path, s.read_mode AS read_mode, "
    "s.mtime AS mtime, m.line_start AS line_start, m.line_end AS line_end, m.quote AS quote, m.copy_state AS copy_state"
)
_LOADS = "MATCH (a:Agent)-[l:LOADS]->(s:Source) RETURN a.name AS agent, s.name AS source, l.order AS order, l.mode AS mode"
_AGENTS = "MATCH (a:Agent) RETURN properties(a) AS props"
_SOURCES = "MATCH (s:Source) RETURN properties(s) AS props"
_LINKS = (
    "MATCH (a)-[x]->(b) WHERE type(x) IN ['SUPERSEDES', 'CONFLICTS_WITH'] "
    "RETURN type(x) AS type, labels(a)[0] AS a_label, a.name AS a, labels(b)[0] AS b_label, b.name AS b"
)
_RESOLUTIONS = (
    "MATCH (q:Resolution) OPTIONAL MATCH (q)-[:ABOUT]->(x) "
    "RETURN properties(q) AS props, collect(labels(x)[0] + '/' + x.name) AS about"
)
_REFERENCES = (
    "MATCH (r:Reference) OPTIONAL MATCH (r)-[:FROM_SOURCE]->(s:Source) "
    "RETURN properties(r) AS props, collect(s.path) AS paths"
)


def _nid(label: str, name: str) -> str:
    return f"{label}/{name}"


def _date_of(props: dict[str, Any]) -> str | None:
    return props.get("date_on") or props.get("decided_on") or props.get("as_of")


@dataclass
class GraphData:
    notebook: str
    nodes: list[dict[str, Any]] = field(default_factory=list)
    edges: list[dict[str, Any]] = field(default_factory=list)
    details: dict[str, dict[str, Any]] = field(default_factory=lambda: defaultdict(dict))
    queue: list[dict[str, Any]] = field(default_factory=list)
    references: list[dict[str, Any]] = field(default_factory=list)


RESEARCH_GROUP = {"en": "{n} research notes", "pt": "{n} pesquisas"}


def collect(session: ReadSession, lang: str = "en") -> GraphData:
    """Every node and edge of the skeleton, and the details, without positions."""
    data = GraphData(session.notebook)
    claims = session.read(_CLAIMS)
    mentions = session.read(_MENTIONS)
    loads = session.read(_LOADS)
    agents = sorted((row["props"] for row in session.read(_AGENTS)), key=lambda p: p["name"])
    sources = {row["props"]["name"]: row["props"] for row in session.read(_SOURCES)}
    links = session.read(_LINKS)
    resolutions = sorted(session.read(_RESOLUTIONS), key=lambda r: r["props"]["name"])
    references = sorted(session.read(_REFERENCES), key=lambda r: r["props"]["name"])

    loaders: dict[str, set[str]] = defaultdict(set)  # source -> agents
    for row in loads:
        loaders[row["source"]].add(row["agent"])
    by_claim: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in mentions:
        by_claim[_nid(row["label"], row["name"])].append(row)
    newer: dict[str, list[str]] = defaultdict(list)
    older: dict[str, list[str]] = defaultdict(list)
    conflicted: set[str] = set()
    for row in links:
        a, b = _nid(row["a_label"], row["a"]), _nid(row["b_label"], row["b"])
        if row["type"] == "SUPERSEDES":
            newer[b].append(a)
            older[a].append(b)
        else:
            conflicted.update((a, b))
    queue_about: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in resolutions:
        for target in row["about"]:
            queue_about[target].append(row["props"])
    claim_props = {_nid(row["label"], row["props"]["name"]): row["props"] for row in claims}
    claim_label = {_nid(row["label"], row["props"]["name"]): row["label"] for row in claims}

    # claims
    order = {label: i for i, label in enumerate(CLAIM_LABELS)}
    ordered = sorted(claim_props, key=lambda n: (order[claim_label[n]], -(claim_props[n].get("weight") or 0), n))
    counters: dict[str, int] = defaultdict(int)
    shown_sources = set(loaders)
    for nid in ordered:
        props, label = claim_props[nid], claim_label[nid]
        category = label.lower()
        index = counters[category]
        counters[category] += 1
        group = f"{category}-{index // GROUP_SIZE + 1:02d}"
        rows = sorted(by_claim.get(nid, []), key=lambda r: (r["path"] or "", r["line_start"] or 0))
        agents_reading = sorted({a for r in rows for a in loaders.get(r["source"], ())})
        items = queue_about.get(nid, [])
        flags = []
        if props.get("read_mode") == "always":
            flags.append("always_read")
        # "Where do notes disagree?" on the page: a conflict link, or an open queue item that is a
        # conflict or that matters (blocking or important: a replaced rule still cited, a seal, a stale copy).
        if nid in conflicted or any(q.get("status") in OPEN and (q.get("kind") == "conflict" or q.get("priority") in ("blocking", "important"))
                                    for q in items):
            flags.append("conflict")
        if props.get("stale") == "yes" or any(r["copy_state"] in ("stale", "divergent") for r in rows):
            flags.append("stale")
        if props.get("status") in ("superseded", "archived"):
            flags.append("out_of_force")
        if any(q.get("status") in OPEN for q in items):
            flags.append("pending")
        if props.get("notebook") == "global":
            flags.append("global")
        if props.get("read_mode") in ("on_demand", "unreached"):
            flags.append("heavy")
        data.nodes.append({
            "id": nid, "type": label, "label": (props.get("title") or props["name"])[:160],
            "size": round(6 + 2 * (props.get("weight") or 0), 2), "category": category,
            "read_mode": props.get("read_mode"), "status": props.get("status"), "weight": props.get("weight"),
            "agents": agents_reading, "flags": flags, "group": group, "sector": topic(props, rows),
        })
        timeline = [{"date": _date_of(props), "event": "stated", "other": props["name"], "detail": props.get("status")}]
        timeline += [{"date": (r["mtime"] or "")[:10] or None, "event": "mentioned", "other": r["path"],
                      "detail": r["copy_state"], "line": r["line_start"]} for r in rows]
        timeline += [{"date": _date_of(claim_props.get(n, {})), "event": "superseded_by", "other": n.split("/", 1)[1],
                      "detail": claim_props.get(n, {}).get("status")} for n in sorted(newer.get(nid, []))]
        timeline += [{"date": _date_of(claim_props.get(n, {})), "event": "supersedes", "other": n.split("/", 1)[1],
                      "detail": claim_props.get(n, {}).get("status")} for n in sorted(older.get(nid, []))]
        timeline += [{"date": q.get("decided_on"), "event": "queue", "other": q["name"],
                      "detail": f"{q.get('status')} · {q.get('rule_applied')}"} for q in items]
        timeline.sort(key=lambda e: (e["date"] is None, e["date"] or "", e["event"], str(e["other"])))
        data.details[group][nid] = {
            "name": props["name"], "label": label, "title": props.get("title"),
            "text": props.get("rule") or props.get("statement"), "quote": props.get("quote"),
            "status": props.get("status"), "date": _date_of(props), "decided_by": props.get("decided_by"),
            "authority": props.get("authority"), "notebook": props.get("notebook"), "subject": props.get("subject"),
            "weight": props.get("weight"), "weight_why": props.get("weight_why"),
            "review_reason": props.get("review_reason"), "extracted_by": props.get("extracted_by"),
            "mentions": [{"path": r["path"], "line_start": r["line_start"], "line_end": r["line_end"],
                          "quote": r["quote"], "copy_state": r["copy_state"], "read_mode": r["read_mode"]} for r in rows],
            "superseded_by": sorted(n.split("/", 1)[1] for n in newer.get(nid, [])),
            "supersedes": sorted(n.split("/", 1)[1] for n in older.get(nid, [])),
            "queue": [q["name"] for q in items], "timeline": timeline,
        }
        for r in rows:
            if r["source"] in shown_sources:
                state = "suspect" if r["copy_state"] in ("stale", "divergent") else "normal"
                data.edges.append({"id": f"MENTIONED_IN:{nid}->Source/{r['source']}:{r['line_start']}",
                                   "source": nid, "target": _nid("Source", r["source"]), "type": "MENTIONED_IN", "state": state})

    # agents and the files they load
    for props in agents:
        nid = _nid("Agent", props["name"])
        data.nodes.append({"id": nid, "type": "Agent", "label": props.get("title") or props["name"], "size": 14,
                           "category": "agent", "agents": [props["name"]], "flags": [], "group": "agents"})
        data.details["agents"][nid] = {"name": props["name"], "title": props.get("title"),
                                        "entry_points": (props.get("entry_points") or "").split(",") if props.get("entry_points") else [],
                                        "loads": [{"order": r["order"], "mode": r["mode"], "path": sources.get(r["source"], {}).get("path"),
                                                   "tokens": sources.get(r["source"], {}).get("tokens")}
                                                  for r in sorted(loads, key=lambda r: r["order"]) if r["agent"] == props["name"]]}
    for sid in sorted(shown_sources):
        props = sources.get(sid)
        if props is None:
            continue
        nid = _nid("Source", sid)
        flags = []
        if props.get("read_mode") == "always":
            flags.append("always_read")
        if props.get("notebook") == "global":
            flags.append("global")
        if props.get("weight_class") == "heavy":
            flags.append("heavy")
        tokens = props.get("tokens") or 0
        data.nodes.append({"id": nid, "type": "Source", "label": (props.get("path") or sid)[:160],
                           "size": round(4 + min(10.0, math.log2(tokens + 1)), 2), "category": "source",
                           "read_mode": props.get("read_mode"), "agents": sorted(loaders[sid]), "flags": flags,
                           "group": "sources"})
        data.details["sources"][nid] = {key: props.get(key) for key in
                                         ("path", "layer", "kind", "tokens", "read_mode", "weight_class", "notebook", "mtime", "agent_origin")}
    for row in sorted(loads, key=lambda r: (r["agent"], r["order"])):
        data.edges.append({"id": f"LOADS:Agent/{row['agent']}->Source/{row['source']}", "source": _nid("Agent", row["agent"]),
                           "target": _nid("Source", row["source"]), "type": "LOADS", "state": "normal"})

    # supersessions and conflicts
    for row in sorted(links, key=lambda r: (r["type"], r["a_label"], r["a"], r["b_label"], r["b"])):
        a, b = _nid(row["a_label"], row["a"]), _nid(row["b_label"], row["b"])
        if a in claim_props and b in claim_props:
            state = "superseded" if row["type"] == "SUPERSEDES" else "conflict"
            data.edges.append({"id": f"{row['type']}:{a}->{b}", "source": a, "target": b, "type": row["type"], "state": state})

    # the decision queue
    rank = {"blocking": 0, "important": 1, "can_wait": 2}
    for row in sorted(resolutions, key=lambda r: (rank.get(r["props"].get("priority"), 3), r["props"]["name"])):
        props = row["props"]
        nid = _nid("Resolution", props["name"])
        is_open = props.get("status") in OPEN
        flags = (["pending"] if is_open else []) + (["conflict"] if props.get("kind") == "conflict" else [])
        size = {"blocking": 12, "important": 9}.get(props.get("priority"), 6)
        data.nodes.append({"id": nid, "type": "Resolution", "label": (props.get("proposal") or props["name"])[:160],
                           "size": size, "category": "queue", "status": props.get("status"), "flags": flags, "group": "queue"})
        title = props.get("title") or ""
        item = {key: props.get(key) for key in ("name", "kind", "priority", "status", "proposal", "rule_applied",
                                                  "decided_by", "decided_on", "reason", "notebook")}
        item["winner"] = title.split(" over ")[0] if " over " in title else None
        item["about"] = sorted(row["about"])
        item["command"] = f"lastro decide {props['name']} --approve"
        data.details["queue"][nid] = item
        data.queue.append(item)
        for target in sorted(row["about"]):
            if target in claim_props:
                state = ("conflict" if props.get("kind") == "conflict" else "suspect") if is_open else "normal"
                data.edges.append({"id": f"ABOUT:{nid}->{target}", "source": nid, "target": target, "type": "ABOUT", "state": state})

    # research and reports: one group, opened on demand
    for row in references:
        props = row["props"]
        data.references.append({"name": props["name"], "title": props.get("title"), "date": props.get("date_on"),
                                "summary": props.get("summary"), "path": props.get("source_path"),
                                "tokens": props.get("tokens"), "has_decision": props.get("has_decision")})
    if data.references:
        nid = "Group/references"
        data.nodes.append({"id": nid, "type": "Group", "label": RESEARCH_GROUP[lang].format(n=len(data.references)),
                           "size": round(10 + min(20.0, math.log2(len(data.references) + 1) * 2), 2),
                           # weight: how many notes the closed group stands for, so the page counts them (graph-data contract)
                           "category": "reference", "weight": len(data.references), "flags": ["heavy"], "group": "references"})
        data.details["references"][nid] = {"count": len(data.references)}
    return data


CLAIM_TYPES = ("Rule", "Decision", "State", "Memory")
MAX_SECTORS = 12  # slices of the circle: the biggest subjects, "global", and "other"


def family(path: str | None) -> str:
    """The family of a source file, from its path: the folder, the skill, or the kind of memory note.

    Readers write subjects freely, so they scatter; where a note came from is
    stable and says something (law, guide, state, a skill, the agent's memory).
    """
    if not path:
        return "other"
    root, _, path = path.replace("\\", "/").partition("/")  # paths come as "<root>/<relpath>"
    if not path:
        root, path = "", root
    if path.startswith("@extra/"):
        return "skills"
    if root.startswith(("claude-", "codex-", "agy-")):
        name = path.rsplit("/", 1)[-1].removesuffix(".md")
        for prefix in ("feedback", "project", "reference", "user"):
            if name.startswith(prefix):
                return f"memory-{prefix}"
        return "memory-index" if name.lower() == "memory" else f"memory-{root.split('-')[0]}"
    parts = path.split("/")
    if len(parts) > 1:
        if parts[0] == "documentos" and len(parts) > 2:
            return parts[1].removesuffix("-senior")[:24] or "documentos"
        return parts[0][:24]
    name = parts[0].removesuffix(".md")
    for prefix in ("feedback", "project", "reference", "user"):
        if name.startswith(prefix):
            return f"memory-{prefix}"
    if name.lower() == "memory":
        return "memory-index"
    if name[:1].isdigit():
        return name[:24]
    return name.split("-")[0][:24] or "other"


def topic(props: dict[str, Any], mentions: list[dict[str, Any]] | None = None) -> str:
    """The slice a claim sits in: "global" for rules of every project, else the family of its first source."""
    if props.get("notebook") == "global":
        return "global"
    for row in mentions or []:
        if row.get("path"):
            return family(row["path"])
    subject = (props.get("subject") or "").strip()
    return subject.split("-")[0] if subject else "other"


def place(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> None:
    """Sectors and positions, through the graph page's deterministic layout.

    Claims keep the topic `collect` gave them when it is among the biggest;
    the rest go to "other". A source or a queue item sits in the slice most of
    its claims sit in; agents and research have slices of their own.
    """
    counts: dict[str, int] = defaultdict(int)
    for node in nodes:
        if node["type"] in CLAIM_TYPES:
            counts[node["sector"]] += 1
    biggest = sorted((s for s in counts if s not in ("global", "other")), key=lambda s: (-counts[s], s))
    keep = set(biggest[: MAX_SECTORS - 2]) | {"global"}
    for node in nodes:
        if node["type"] in CLAIM_TYPES and node["sector"] not in keep:
            node["sector"] = "other"
    by_id = {node["id"]: node for node in nodes}
    votes: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for edge in edges:
        ends = (by_id.get(edge["source"]), by_id.get(edge["target"]))
        for one, other in (ends, ends[::-1]):
            if one and other and one["type"] in CLAIM_TYPES and other["type"] in ("Source", "Resolution"):
                votes[other["id"]][one["sector"]] += 1
    for node in nodes:
        if node["type"] in ("Source", "Resolution"):
            tally = votes.get(node["id"])
            if tally:
                node["sector"] = min(tally, key=lambda s: (-tally[s], s))
            else:  # a file only an agent loads: its own family, if that slice exists
                own = family(node["label"]) if node["type"] == "Source" else "other"
                node["sector"] = own if own in keep else "other"
        elif node["type"] == "Agent":
            node["sector"] = "agents"
        elif node["type"] == "Group":
            node["sector"] = "research"
    for node, placed in zip(nodes, layout(nodes)):
        node.update(x=placed["x"], y=placed["y"], ring=placed["ring"], size=placed["size"])


EVENTS = {
    "en": {"stated": "written down", "mentioned": "cited in {other}, line {line}", "superseded_by": "replaced by {other}",
           "supersedes": "replaces {other}", "queue": "in the queue: {detail}"},
    "pt": {"stated": "registrada", "mentioned": "citada em {other}, linha {line}", "superseded_by": "substituída por {other}",
           "supersedes": "substitui {other}", "queue": "na fila: {detail}"},
}


def _page_node(raw: dict[str, Any], lang: str) -> dict[str, Any]:
    """One node detail in the shape the graph page reads (graphview.export, docstring)."""
    if "mentions" in raw:  # a claim
        first = raw["mentions"][0] if raw["mentions"] else {}
        steps = []
        for step in raw.get("timeline", []):
            text = EVENTS[lang].get(step["event"], step["event"]).format(
                other=step.get("other"), line=step.get("line"), detail=step.get("detail"))
            if step["event"] == "mentioned" and step.get("detail") and step["detail"] != "current":
                text += f" ({step['detail']})"
            steps.append({"date": step.get("date"), "event": text, "by": None})
        return {"statement": raw.get("text") or raw.get("title"), "quote": raw.get("quote"),
                "source": first.get("path"), "line": first.get("line_start"), "date": raw.get("date"),
                "decided_by": raw.get("decided_by"), "weight_why": raw.get("weight_why"), "timeline": steps}
    if "loads" in raw:  # an agent
        word = "Lê ao começar" if lang == "pt" else "Reads at start"
        listed = "; ".join(f"{l['order']}. {l['path']} ({l['tokens'] or 0} tokens)" for l in raw["loads"][:40])
        more = f" … +{len(raw['loads']) - 40}" if len(raw["loads"]) > 40 else ""
        return {"statement": f"{word}: {listed}{more}" if raw["loads"] else word + ": —"}
    if "path" in raw and "layer" in raw:  # a source
        parts = [raw.get("layer"), raw.get("kind"), f"{raw.get('tokens') or 0} tokens", raw.get("read_mode")]
        return {"statement": " · ".join(str(p) for p in parts if p), "source": raw.get("path"),
                "date": (raw.get("mtime") or "")[:10] or None}
    if "proposal" in raw:  # a queue item
        return {"statement": raw.get("proposal"), "date": raw.get("decided_on"), "decided_by": raw.get("decided_by")}
    return {"statement": ", ".join(f"{k}: {v}" for k, v in raw.items() if v not in (None, "", []))[:400] or None}


def _page_queue(item: dict[str, Any], nid: str) -> dict[str, Any]:
    return {"id": nid, "priority": item.get("priority") or "can_wait", "kind": item.get("kind") or "conflict",
            "proposal": item.get("proposal") or "", "about": item.get("about", []), "command": item["command"],
            "say": item.get("proposal") or ""}


def _reference_members(references: list[dict[str, Any]], main: list[dict[str, Any]]) -> dict[str, Any]:
    """The research group's notes, laid out together with the main graph so nothing overlaps."""
    extra = [{"id": f"Reference/{r['name']}", "type": "Reference", "label": (r.get("title") or r["name"])[:160],
              "size": 4, "ring": 7, "sector": "research", "category": "reference", "weight": 0,
              "flags": ["heavy"], "group": "references"} for r in references]
    placed = layout([dict(n) for n in main] + extra)[len(main):]
    for node, p in zip(extra, placed):
        node.update(x=p["x"], y=p["y"], ring=p["ring"], size=p["size"])
    return {"nodes": extra, "edges": []}


def export(vault: str | Path, out: str | Path, generated_at: str | None = None, lang: str = "en") -> dict[str, Any]:
    """Write skeleton.json and details/*.json for one vault. Returns counts."""
    if lang not in RESEARCH_GROUP:
        raise ValueError(f"lang must be one of {', '.join(RESEARCH_GROUP)}")
    with open_read(vault) as session:
        data = collect(session, lang)
    place(data.nodes, data.edges)
    skeleton = {
        "version": GRAPH_DATA_VERSION, "notebook": data.notebook,
        "generated_at": generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "nodes": data.nodes, "edges": data.edges,
    }
    problems = validate_graph(skeleton)
    if problems:
        raise ValueError("the skeleton breaks the graph-data contract: " + "; ".join(problems[:10]))
    out = Path(out)
    (out / "details").mkdir(parents=True, exist_ok=True)
    _write(out / "skeleton.json", skeleton)
    groups = {group: nodes for group, nodes in data.details.items() if nodes}  # every file needs its group in the skeleton
    queue_ids = {item["name"]: nid for nid, item in groups.get("queue", {}).items()}
    for group, nodes in sorted(groups.items()):
        body: dict[str, Any] = {"version": GRAPH_DATA_VERSION, "group": group,
                                "nodes": {nid: _page_node(raw, lang) for nid, raw in nodes.items()}}
        if group == "queue":
            body["queue"] = [_page_queue(item, queue_ids[item["name"]]) for item in data.queue]
        if group == "references":
            body["members"] = _reference_members(data.references, data.nodes)
        _write(out / "details" / f"{group}.json", body)
    return {"nodes": len(data.nodes), "edges": len(data.edges), "groups": sorted(groups), "references": len(data.references),
            "queue": len(data.queue), "out": out.as_posix()}


def _write(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=False) + "\n", encoding="utf-8", newline="\n")
