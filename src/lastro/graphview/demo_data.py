"""Invented graph data for the graph page: a demo notebook and a synthetic giant.

Nothing here is real. The subjects, files and sentences are made up, and the
same seed always gives the same data, so tests and screenshots can rely on it.

    demo_notebook()  about 400 nodes, like one notebook: 40 laws, 80 decisions,
                     150 memories, 60 states, source files, 3 agents, open
                     questions, one closed group of research notes, with
                     conflicts and replaced notes. Returns (skeleton, details).
    synthetic()      10 000 nodes and 30 000 edges, to measure the page.

Both pass `lastro.schema.contracts.validate_graph`. The weights follow the
plan's sum (hierarchy, reach, citations, a recent confirmation) and each node's
detail says why, so the page can show the reason next to the number.
"""

from __future__ import annotations

import math
import random
from typing import Any

from lastro.graphview.layout import layout

NOTEBOOK = "demo"
GENERATED_AT = "2026-12-06T12:00:00Z"
AGENTS = ("Claude Code", "Codex", "Antigravity")
SECTORS = ("global", "billing", "deploys", "docs", "mobile-app", "search", "security", "support")
OBJECTS = {
    "global": ("commit messages", "the main branch", "public folders", "release notes"),
    "billing": ("invoices", "refunds", "the tax report", "payment retries"),
    "deploys": ("the staging server", "database migrations", "the release script", "rollbacks"),
    "docs": ("the README", "the API guide", "screenshots in the docs", "the changelog"),
    "mobile-app": ("the login screen", "push notifications", "the offline cache", "app store builds"),
    "search": ("the search index", "ranking weights", "typo tolerance", "search filters"),
    "security": ("API keys", "the audit log", "access tokens", "backup copies"),
    "support": ("ticket replies", "the help center", "refund requests", "the on-call rota"),
}
CHOICES = ("a nightly job", "a weekly review", "the managed queue", "plain files", "a feature flag", "a second server")
HIERARCHY = {"Rule": 5, "Decision": 4, "State": 3, "Memory": 2, "Reference": 0}
KIND_WORD = {"Rule": "law", "Decision": "decision", "State": "state", "Memory": "memory", "Reference": "research"}
GROUP_OF = {"Rule": "rules", "Decision": "decisions", "State": "states", "Memory": "memories",
            "Source": "sources", "Agent": "agents", "Resolution": "queue", "Reference": "research"}
CATEGORY_OF = {"Rule": "rule", "Decision": "decision", "State": "state", "Memory": "memory",
               "Source": "source", "Agent": "agent", "Resolution": "resolution", "Reference": "reference", "Group": "reference"}

RULES = (
    "Never change {o} without a second review",
    "Always run the checks before touching {o}",
    "Keep {o} out of anything public",
    "Write down why {o} changed, in one line",
    "Ask the owner before deleting anything in {o}",
    "Test {o} on the staging copy first",
)
DECISIONS = (
    "{o} move to {c}",
    "Chose {c} for {o}",
    "Paused new work on {o} until the next review",
    "{o} ship on Thursdays only",
    "Dropped the old process for {o}",
)
STATES = (
    "{o}: waiting for a review",
    "{o}: half done, the hard part is left",
    "{o}: blocked by a missing key",
    "{o}: live since last week",
    "{o}: being rewritten",
)
MEMORIES = (
    "The owner prefers short notes about {o}",
    "{o} break when the cache is cold",
    "Last time {o} failed, a restart fixed it",
    "The owner reads {o} on the phone",
    "{o} need the long timeout",
    "Nobody remembers who set up {o}",
)
RESEARCH = ("Notes on options for {o}", "How other teams handle {o}", "Comparing {c} for {o}", "Reading list about {o}")
WHY = (
    "We lost a morning on this once.",
    "The owner said it twice in the same week.",
    "It broke a release in the spring.",
    "It keeps coming back in reviews.",
)
QUEUE_TEXT = {
    "conflict": "Keep the newer one, \"{a}\", and mark the other as replaced",
    "stale_copy": "Update the old copy of \"{a}\" in {f}",
}


def _date(rng: random.Random, month_from: int = 6) -> str:
    return f"2026-{rng.randint(month_from, 11):02d}-{rng.randint(1, 28):02d}"


def _text(template: str, rng: random.Random, sector: str) -> str:
    text = template.format(o=rng.choice(OBJECTS[sector]), c=rng.choice(CHOICES))
    return text[0].upper() + text[1:]


def _weight(kind: str, read_mode: str | None, cites: int, confirmed: bool) -> tuple[int, str]:
    """The plan's weight: hierarchy, reach, citations (up to +2), a recent confirmation."""
    reach = {"always": 2, "on_task": 1}.get(read_mode or "", 0)
    cited = min(2, int(math.log2(1 + cites)))
    weight = HIERARCHY.get(kind, 0) + reach + cited + (1 if confirmed else 0)
    parts = [f"{KIND_WORD.get(kind, kind.lower())} {HIERARCHY.get(kind, 0)}"]
    if reach:
        parts.append(("always read" if reach == 2 else "read for a task") + f" +{reach}")
    if cites:
        parts.append(f"cited in {cites} place{'s' if cites > 1 else ''}" + (f" +{cited}" if cited else ""))
    if confirmed:
        parts.append("confirmed by the owner in the last 90 days +1")
    return weight, " · ".join(parts)


def _agents_for(rng: random.Random, read_mode: str | None) -> list[str]:
    if read_mode in (None, "unreached"):
        return []
    picked = [a for a, chance in zip(AGENTS, (0.85, 0.6, 0.45)) if rng.random() < chance]
    return picked or [AGENTS[0]]


class _Builder:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.nodes: list[dict[str, Any]] = []
        self.edges: list[dict[str, Any]] = []
        self.details: dict[str, dict[str, Any]] = {}
        self.by_id: dict[str, dict[str, Any]] = {}

    def node(self, node_id: str, kind: str, label: str, sector: str, **extra: Any) -> dict[str, Any]:
        node = {
            "id": node_id, "type": kind, "label": label[:160], "x": 0, "y": 0, "size": 0, "ring": 0,
            "sector": sector, "category": CATEGORY_OF[kind], "read_mode": extra.pop("read_mode", None),
            "status": extra.pop("status", None), "weight": extra.pop("weight", 0),
            "agents": extra.pop("agents", []), "flags": extra.pop("flags", []), "group": extra.pop("group", GROUP_OF.get(kind, "other")),
        }
        self.nodes.append(node)
        self.by_id[node_id] = node
        return node

    def edge(self, source: str, target: str, kind: str, state: str = "normal") -> None:
        self.edges.append({"id": f"e-{len(self.edges) + 1:05d}", "source": source, "target": target, "type": kind, "state": state})

    def flag(self, node_id: str, flag: str) -> None:
        flags = self.by_id[node_id]["flags"]
        if flag not in flags:
            flags.append(flag)


def demo_notebook(seed: int = 7) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """The demo notebook: a skeleton and the detail of every group."""
    b = _Builder(seed)
    rng = b.rng
    detail: dict[str, dict[str, Any]] = {}

    # agents and the files they open first
    for name in AGENTS:
        b.node("a-" + name.split()[0].lower(), "Agent", name, "global", agents=[name])
        detail["a-" + name.split()[0].lower()] = {"statement": f"{name} reads the files linked to it when a session starts."}
    entry = {
        "CLAUDE.md": [AGENTS[0]],
        "AGENTS.md": [AGENTS[1], AGENTS[2]],
        "memory/MEMORY.md": [AGENTS[0]],
    }
    sources: dict[str, list[str]] = {sector: [] for sector in SECTORS}
    cites: dict[str, int] = {}
    for path, readers in entry.items():
        sid = "src-" + path.split("/")[-1].split(".")[0].lower()
        b.node(sid, "Source", path, "global", read_mode="always", agents=list(readers), flags=["always_read"])
        for reader in readers:
            b.edge("a-" + reader.split()[0].lower(), sid, "LOADS")
        sources["global"].append(sid)
    for sector in SECTORS:
        for name, mode in (("rules", "always" if sector == "global" else "on_task"), ("decisions", "on_demand"),
                           ("state", "on_task"), ("notes", "on_demand")):
            path = f"notes/{sector}/{name}.md" if name != "notes" else f"memory/{sector}-notes.md"
            sid = f"src-{sector}-{name}"
            readers = list(AGENTS) if mode == "always" else _agents_for(rng, mode)
            flags = ["always_read"] if mode == "always" else []
            b.node(sid, "Source", path, sector, read_mode=mode, agents=readers, flags=flags)
            sources[sector].append(sid)
            if mode == "always":
                for reader in AGENTS:
                    b.edge("a-" + reader.split()[0].lower(), sid, "LOADS")
            elif name in ("rules", "state"):
                b.edge(sources["global"][0 if name == "rules" else 1], sid, "CITES")
    b.edge("src-claude", "src-memory", "CITES")

    # the notes: laws, decisions, states, memories
    plan = (("Rule", 40, RULES, "r"), ("Decision", 80, DECISIONS, "d"), ("State", 60, STATES, "st"), ("Memory", 150, MEMORIES, "m"))
    modes = {
        "Rule": (("always", 0.7), ("on_task", 0.2), ("unreached", 0.1)),
        "Decision": (("always", 0.1), ("on_task", 0.4), ("on_demand", 0.4), ("unreached", 0.1)),
        "State": (("on_task", 0.5), ("on_demand", 0.4), ("unreached", 0.1)),
        "Memory": (("always", 0.2), ("on_demand", 0.6), ("unreached", 0.2)),
    }
    claims: dict[str, list[str]] = {}
    for kind, count, templates, prefix in plan:
        claims[kind] = []
        for index in range(count):
            sector = SECTORS[index % len(SECTORS)] if kind != "Rule" else rng.choice(SECTORS[:1] * 3 + SECTORS[1:])
            pick = rng.random()
            mode = "on_demand"
            for name, chance in modes[kind]:
                if pick < chance:
                    mode = name
                    break
                pick -= chance
            node_id = f"{prefix}-{index + 1:03d}"
            label = _text(rng.choice(templates), rng, sector)
            flags = ["always_read"] if mode == "always" else []
            if sector == "global" and kind == "Rule":
                flags.append("global")
            b.node(node_id, kind, label, sector, read_mode=mode, status="in_force", agents=_agents_for(rng, mode), flags=flags)
            claims[kind].append(node_id)
            home = {"Rule": 0, "Decision": 1, "State": 2, "Memory": 3}[kind]
            target = sources[sector][home] if sector != "global" or kind != "Memory" else "src-memory"
            if sector == "global" and kind != "Memory":
                target = sources["global"][3 + home] if len(sources["global"]) > 3 + home else sources["global"][0]
            b.edge(node_id, target, "MENTIONED_IN")
            cites[node_id] = 1
            if mode == "always" and kind == "Memory":
                b.edge(node_id, "src-memory", "MENTIONED_IN")
                cites[node_id] += 1
            if rng.random() < 0.3:
                extra = rng.choice(sources[rng.choice(SECTORS)])
                if extra != target:
                    b.edge(node_id, extra, "MENTIONED_IN")
                    cites[node_id] += 1
            detail[node_id] = {
                "statement": label + ".",
                "quote": f"{label}. {rng.choice(WHY)}",
                "source": b.by_id[target]["label"],
                "line": rng.randint(3, 180),
                "date": _date(rng),
                "decided_by": rng.choice(("owner", "owner", "owner (approved)", "agent note")),
                "timeline": [],
            }

    # replaced, revoked and stale notes
    def replace(kind: str, pairs: int) -> None:
        pool = list(claims[kind])
        rng.shuffle(pool)
        for _ in range(pairs):
            new, old = pool.pop(), pool.pop()
            b.edge(new, old, "SUPERSEDES", "superseded")
            b.by_id[old]["status"] = "superseded"
            b.flag(old, "out_of_force")
            when = detail[new]["date"]
            detail[old]["timeline"].append({"date": when, "event": f"replaced by \"{b.by_id[new]['label']}\"", "by": "owner"})
            detail[new]["timeline"].append({"date": when, "event": f"replaces \"{b.by_id[old]['label']}\"", "by": "owner"})

    replace("Rule", 3)
    replace("Decision", 5)
    replace("Memory", 4)
    for node_id in rng.sample(claims["Rule"], 2):
        if b.by_id[node_id]["status"] == "in_force":
            b.by_id[node_id]["status"] = "revoked"
            b.flag(node_id, "out_of_force")
            detail[node_id]["timeline"].append({"date": "2026-11-20", "event": "revoked", "by": "owner"})
    for node_id in rng.sample(claims["State"], 12):
        b.flag(node_id, "stale")
        detail[node_id]["timeline"].append({"date": "2026-12-01", "event": "a newer state of the same subject arrived", "by": "lastro"})

    # conflicts, suspects and the open questions about them
    in_force = {kind: [i for i in ids if b.by_id[i]["status"] == "in_force"] for kind, ids in claims.items()}
    queue: list[dict[str, Any]] = []
    pairs = [("Rule", "Rule"), ("Rule", "Memory"), ("Decision", "Decision"), ("Rule", "Decision"), ("Decision", "Memory"), ("State", "Decision")]
    used: set[str] = set()
    for number, (kind_a, kind_b) in enumerate(pairs, start=1):
        a = next(i for i in in_force[kind_a] if i not in used)
        used.add(a)
        same = [i for i in in_force[kind_b] if i not in used and b.by_id[i]["sector"] == b.by_id[a]["sector"]]
        other = same[0] if same else next(i for i in in_force[kind_b] if i not in used)
        used.add(other)
        b.edge(a, other, "CONFLICTS_WITH", "conflict")
        for end in (a, other):
            b.flag(end, "conflict")
            b.flag(end, "pending")
        qid = f"q-{number:02d}"
        priority = "blocking" if kind_a == kind_b == "Rule" or number == 4 else ("important" if number < 5 else "can_wait")
        newer = a if detail[a]["date"] >= detail[other]["date"] else other
        proposal = QUEUE_TEXT["conflict"].format(a=b.by_id[newer]["label"])
        b.node(qid, "Resolution", f"Conflict: {b.by_id[a]['label']}", b.by_id[a]["sector"], status="open", flags=["pending"])
        b.edge(qid, a, "ABOUT")
        b.edge(qid, other, "ABOUT")
        queue.append({"id": qid, "priority": priority, "kind": "conflict", "proposal": proposal, "about": [a, other],
                      "command": f"lastro decide {qid} --approve",
                      "say": f"Lastro proposes for {qid}: {proposal}. Approve it, or tell me which one to keep."})
        for end, partner in ((a, other), (other, a)):
            detail[end]["timeline"].append({"date": "2026-12-05", "event": f"found in conflict with \"{b.by_id[partner]['label']}\"", "by": "lastro"})
        detail[qid] = {"statement": proposal + ".", "date": "2026-12-05", "decided_by": None,
                       "timeline": [{"date": "2026-12-05", "event": "opened", "by": "lastro"}]}
    for _ in range(4):
        a, c = rng.sample([i for i in in_force["Memory"] if i not in used], 2)
        b.edge(a, c, "CONFLICTS_WITH", "suspect")
        used.update((a, c))
    stale_rule = next(i for i in claims["Rule"] if b.by_id[i]["status"] == "superseded")
    for number, holder in ((7, "src-claude"), (8, "src-agents")):
        qid = f"q-{number:02d}"
        file = b.by_id[holder]["label"]
        proposal = QUEUE_TEXT["stale_copy"].format(a=b.by_id[stale_rule]["label"], f=file)
        b.node(qid, "Resolution", f"Old copy in {file}", b.by_id[stale_rule]["sector"], status="open", flags=["pending"])
        b.edge(qid, stale_rule, "ABOUT")
        b.edge(qid, holder, "ABOUT")
        b.edge(stale_rule, holder, "MENTIONED_IN", "superseded")
        queue.append({"id": qid, "priority": "important", "kind": "stale_copy", "proposal": proposal, "about": [stale_rule, holder],
                      "command": f"lastro decide {qid} --approve",
                      "say": f"Lastro proposes for {qid}: {proposal}. Approve it, or tell me to leave it."})
        detail[qid] = {"statement": proposal + ".", "date": "2026-12-05", "decided_by": None,
                       "timeline": [{"date": "2026-12-05", "event": "opened", "by": "lastro"}]}
        b.flag(stale_rule, "pending")

    # weights, now that citations and confirmations are known
    for kind, ids in claims.items():
        for node_id in ids:
            node = b.by_id[node_id]
            confirmed = node["status"] == "in_force" and detail[node_id]["decided_by"] != "agent note" and detail[node_id]["date"] >= "2026-09-07"
            node["weight"], detail[node_id]["weight_why"] = _weight(kind, node["read_mode"], cites[node_id], confirmed)
            detail[node_id]["timeline"].insert(0, {"date": detail[node_id]["date"], "event": "written down", "by": detail[node_id]["decided_by"]})
    mentions: dict[str, int] = {}
    for edge in b.edges:
        if edge["type"] in ("MENTIONED_IN", "LOADS", "CITES"):
            mentions[edge["target"]] = mentions.get(edge["target"], 0) + 1
    for node in b.nodes:
        if node["type"] == "Source":
            node["weight"] = min(10, mentions.get(node["id"], 0))
            detail[node["id"]] = {"statement": f"The file {node['label']}.", "source": node["label"],
                                  "weight_why": f"{mentions.get(node['id'], 0)} notes and agents point to this file"}

    # research: one closed group, its notes come in on a click
    research = []
    for index in range(120):
        sector = SECTORS[1 + index % (len(SECTORS) - 1)]
        node_id = f"ref-{index + 1:03d}"
        label = _text(rng.choice(RESEARCH), rng, sector)
        research.append({"id": node_id, "type": "Reference", "label": label, "x": 0, "y": 0, "size": 0, "ring": 0,
                         "sector": sector, "category": "reference", "read_mode": "on_demand", "status": None,
                         "weight": rng.choice((0, 0, 1)), "agents": [], "flags": ["heavy"], "group": "research"})
        detail[node_id] = {"statement": label + ".", "source": f"research/{sector}/{index + 1:03d}.md", "date": _date(rng, 3),
                           "weight_why": "research 0 · read only when asked"}
    b.node("g-research", "Group", f"{len(research)} research notes", "global", read_mode="on_demand",
                   weight=len(research), flags=["heavy"], group="research")
    detail["g-research"] = {"statement": f"{len(research)} research notes, kept closed so the map opens small. Click to open them."}

    placed = layout(b.nodes + research)
    skeleton_nodes, member_nodes = placed[: len(b.nodes)], placed[len(b.nodes):]
    member_edges = []
    for index, node in enumerate(member_nodes):
        target = sources[node["sector"]][index % 2]
        member_edges.append({"id": f"e-r{index + 1:04d}", "source": node["id"], "target": target, "type": "SUMMARIZED_IN", "state": "normal"})

    skeleton = {"version": 1, "notebook": NOTEBOOK, "generated_at": GENERATED_AT, "nodes": skeleton_nodes, "edges": b.edges}
    details: dict[str, dict[str, Any]] = {}
    for node in skeleton_nodes + member_nodes:
        entry = details.setdefault(node["group"], {"version": 1, "group": node["group"], "nodes": {}})
        if node["id"] in detail:
            entry["nodes"][node["id"]] = detail[node["id"]]
    details["queue"]["queue"] = queue
    details["research"]["members"] = {"nodes": member_nodes, "edges": member_edges}
    return skeleton, details


def synthetic(nodes: int = 10_000, edges: int = 30_000, seed: int = 11) -> dict[str, Any]:
    """A skeleton far bigger than a notebook today, to measure the page."""
    rng = random.Random(seed)
    sectors = [f"area-{i:02d}" for i in range(1, 13)]
    mix = (("Rule", 0.08), ("Decision", 0.18), ("State", 0.14), ("Memory", 0.40), ("Reference", 0.10), ("Resolution", 0.003))
    made: list[dict[str, Any]] = []
    for name in AGENTS:
        made.append({"id": "a-" + name.split()[0].lower(), "type": "Agent", "label": name, "sector": "area-01", "agents": [name], "flags": []})
    counts = {kind: int(nodes * share) for kind, share in mix}
    counts["Source"] = nodes - len(made) - sum(counts.values())
    for kind, count in counts.items():
        for index in range(count):
            mode = rng.choice(("always", "on_task", "on_demand", "on_demand", "unreached"))
            flags = ["always_read"] if mode == "always" else []
            status = "in_force"
            if kind in HIERARCHY and rng.random() < 0.06:
                status = "superseded"
                flags.append("out_of_force")
            made.append({"id": f"{kind[:3].lower()}-{index:05d}", "type": kind, "label": f"{kind} {index + 1} about {sectors[index % 12]}",
                         "sector": sectors[index % 12], "read_mode": mode, "status": status, "weight": rng.randint(0, 10),
                         "agents": _agents_for(rng, mode), "flags": flags})
    for node in made:
        node.update({"x": 0, "y": 0, "size": 0, "ring": 0, "category": CATEGORY_OF[node["type"]], "group": GROUP_OF[node["type"]]})
        node.setdefault("read_mode", None)
        node.setdefault("status", None)
        node.setdefault("weight", 0)
    placed = layout(made)
    by_sector: dict[str, list[str]] = {}
    for node in placed:
        by_sector.setdefault(node["sector"], []).append(node["id"])
    links = []
    seen: set[tuple[str, str]] = set()
    while len(links) < edges:
        node = rng.choice(placed)
        a = node["id"]
        roll = rng.random()
        # most links stay inside one subject, as in a real notebook
        c = rng.choice(by_sector[node["sector"]]) if rng.random() < 0.75 else rng.choice(placed)["id"]
        if a == c or (a, c) in seen:
            continue
        seen.add((a, c))
        state = "conflict" if roll < 0.015 else "superseded" if roll < 0.045 else "suspect" if roll < 0.055 else "normal"
        kind = {"conflict": "CONFLICTS_WITH", "superseded": "SUPERSEDES", "suspect": "CONFLICTS_WITH"}.get(state, "MENTIONED_IN")
        links.append({"id": f"e{len(links)}", "source": a, "target": c, "type": kind, "state": state})
    return {"version": 1, "notebook": "synthetic", "generated_at": GENERATED_AT, "nodes": placed, "edges": links}
