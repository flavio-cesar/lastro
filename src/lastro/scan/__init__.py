"""`lastro scan [PATH]`: what the coding agents of a project read, asked through Relate. No model, no key, no network.

Nothing is written inside PATH. Everything goes to a temporary folder (or
`--out DIR`, which must be outside PATH):

    workspace.json, profile.json   a notebook made of the agents' files (as `lastro init` maps one)
    inventory/                     `lastro inventory`: hashes, tokens, links, and each agent's reading chain
    verified/                      the rules, one per list item or sentence line, read with no model
    load/, vault/                  `lastro load-graph` into a Relate store in directory mode
    pairs/                         `lastro pairs`: rule pairs that may disagree (suspected, never judged)

Then four questions go to the store in Cypher: who reads what in which order
(`boot-chain`), which files are copies of each other and how far they drifted,
which rules one agent reads and another never does (`visibility-gap`), and
the suspected conflicts.
"""

from __future__ import annotations

import json
import re
import tempfile
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from lastro import guard
from lastro.inventory.links import FENCE, Resolver, item_refs, links_of, read_list_items
from lastro.inventory.scan import Found
from lastro.scan import agents as agent_table
from lastro.schema.contracts import NOTEBOOK_RE, claim_id, normalize_text, source_id, strip_markdown

READER = {"claude": "none (lastro scan: one rule per line, no model)"}
MAX_INSTRUCTION = 120            # instruction files read, the nearest the top first
MAX_LINKED = 80                  # notes followed one hop from them
MAX_LINKED_BYTES = 256_000
LINKED_SUFFIXES = agent_table.LINKED_SUFFIXES
MAX_RULES = 500                  # rule lines loaded into the store (the load writes one note per rule: 2 000 took 30 s)
LIST_LINE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?(.*)$")
MIN_RULE_WORDS = 3
INDEX_LINE = re.compile(r"^[\w\[\]]*[-./_][\w\-./\[\]]*\s*:\s")  # "file-name: what it holds", a line of an index

Q_CHAIN = "boot-chain"
Q_GAP = "visibility-gap"
Q_COPIES = (
    "MATCH (a:Source)<-[:MENTIONED_IN]-(c)-[:MENTIONED_IN]->(b:Source) WHERE a.path < b.path "
    "WITH a, b, count(DISTINCT c) AS shared "
    "RETURN a.path AS a, b.path AS b, a.sha256 = b.sha256 AS identical, shared, "
    "size([(a)<-[:MENTIONED_IN]-(x) | x]) AS a_rules, size([(b)<-[:MENTIONED_IN]-(y) | y]) AS b_rules ORDER BY a, b"
)
Q_WHERE = "MATCH (c)-[m:MENTIONED_IN]->(s:Source) RETURN c.name AS claim, s.path AS path, m.line_start AS line ORDER BY path, line"
Q_RULES = "MATCH (r:Rule) RETURN count(r) AS rules"
SHOW = {
    "agents": "lastro query --vault <store> boot-chain   (queries/v2/boot-chain.cypher)",
    "gap": "lastro query --vault <store> visibility-gap   (queries/v2/visibility-gap.cypher)",
}


class ScanError(ValueError):
    """The scan cannot run. The message says why."""


# --- the rules of a file, with no model ---------------------------------------------------------


def rule_lines(text: str) -> list[tuple[int, int, str, str]]:
    """(first line, last line, quote, statement) of every list item and paragraph of at least three words.

    A line that goes on from the line above (no blank line, not a new item) belongs to the same rule, so a
    sentence wrapped over two lines stays one rule. Headings, tables, code blocks, HTML and the front
    matter are not rules.
    """
    lines = text.split("\n")
    start = 0
    if lines and lines[0].strip() == "---":
        for n in range(1, len(lines)):
            if lines[n].strip() == "---":
                start = n + 1
                break
    found: list[tuple[int, int, str, str]] = []
    block: list[tuple[int, str, str]] = []  # (line, stripped text, body without the list mark)
    fence = ""

    def flush() -> None:
        if block:
            statement = " ".join(strip_markdown(" ".join(body for _, _, body in block)).split())
            if len(statement.split()) >= MIN_RULE_WORDS:
                found.append((block[0][0], block[-1][0], " ".join(text for _, text, _ in block), statement[:400]))
            block.clear()

    for n in range(start, len(lines)):
        line = lines[n]
        mark = FENCE.match(line)
        if fence:
            if mark and mark.group(1)[0] == fence[0] and line.strip() == mark.group(1):
                fence = ""
            continue
        if mark:
            flush()
            fence = mark.group(1)
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "|", "<", "---", "***", "___")):
            flush()
            continue
        item = LIST_LINE.match(line)
        if item:
            flush()
            block.append((n + 1, stripped, item.group(1)))
        else:
            block.append((n + 1, stripped, stripped.lstrip("> ").strip()))
    flush()
    return found


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="replace").lstrip("﻿").replace("\r\n", "\n")


# --- the files ------------------------------------------------------------------------------------


def _notebook_name(root: Path) -> str:
    name = guard.slugify(root.name)[:31].strip("-")
    return name if name and name != "global" and NOTEBOOK_RE.match(name) else "project"


def _found(nb: str, root: Path, relpath: str) -> Found:
    return Found(id=source_id(nb, relpath), root=nb, notebook=nb, relpath=relpath, path=root / relpath,
                 layer="T1", file_kind="law", agent_origin=None, excluded=None)


def _hops(nb: str, root: Path, files: list[str], instruction: list[str]) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """For each instruction file: the notes its reading lists name, and the other notes it links to (relpaths)."""
    pool = sorted(set(f for f in files if f.casefold().endswith(LINKED_SUFFIXES)) | set(instruction))
    found = [_found(nb, root, rel) for rel in pool]
    resolver = Resolver(found)
    rel_of = {item.id: item.relpath for item in found}
    lists: dict[str, list[str]] = {}
    linked: dict[str, list[str]] = {}
    for rel in instruction:
        key = source_id(nb, rel)
        try:
            text = _text(root / rel)
        except OSError:
            continue
        named = []
        for item in read_list_items(text):
            for kind, raw in item_refs(item):
                hit, _ = resolver.ref(key, kind, raw)
                if hit and hit in rel_of and rel_of[hit] != rel and rel_of[hit] not in named:
                    named.append(rel_of[hit])
        lists[rel] = named
        linked[rel] = [rel_of[k] for k in links_of(key, text, resolver)[0] if k in rel_of and rel_of[k] not in named]
    return lists, linked


def _chains(nb: str, root: Path, found: dict[str, dict[str, tuple[str, bool]]], names: list[str],
            lists: dict[str, list[str]], linked: dict[str, list[str]], ids: dict[str, str],
            meta: dict[str, tuple[bool, str]] | None = None) -> dict[str, Any]:
    chains: dict[str, Any] = {}
    for name in names:
        agent = agent_table.by_name(name)
        own = found[name]

        def sort_key(rel: str) -> tuple[int, int, int, int, str]:
            mode = own[rel][0]
            if meta and rel in meta:
                is_global, raw_rel = meta[rel]
                if is_global:
                    rank, depth_rank, spot_i, _ = agent_table.global_order_key(name, raw_rel, mode)
                    return (rank, 0, depth_rank, spot_i, rel)
                rank, depth_rank, spot_i, _ = agent_table.order_key(agent, raw_rel, mode)
                return (rank, 1, depth_rank, spot_i, rel)
            rank, depth_rank, spot_i, _ = agent_table.order_key(agent, rel, mode)
            return (rank, 1, depth_rank, spot_i, rel)

        base = sorted(own, key=sort_key)
        entries: list[dict[str, Any]] = []
        seen: set[str] = set()

        def add(rel: str, mode: str) -> None:
            if rel in seen or rel not in ids:
                return
            seen.add(rel)
            entries.append({"order": len(entries) + 1, "source_id": ids[rel], "relpath": rel, "root": nb, "mode": mode})

        for rel in base:
            add(rel, own[rel][0])
            for target in lists.get(rel, ()):
                add(target, own[rel][0])
        for rel in base:
            for target in linked.get(rel, ()):
                add(target, "on_demand")
        chains[name] = {"chain": entries}
    return chains


# --- the run --------------------------------------------------------------------------------------


def _jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8"))


def _check_out(roots: list[Path], out: Path, home_agent_dirs: list[Path] = ()) -> None:
    for root in roots:
        if out == root or root in out.parents:
            raise ScanError(f"--out {out.as_posix()} is inside {root.as_posix()}; the scan never writes in the project, pick a folder outside it")
    for agent_dir in home_agent_dirs:
        if out == agent_dir or agent_dir in out.parents:
            raise ScanError(f"--out {out.as_posix()} is inside {agent_dir.as_posix()}; pick a folder outside agent directories")
    if out.exists() and any(out.iterdir()):
        raise ScanError(f"--out {out.as_posix()} is not empty; give an empty or new folder")


def _quiet(_: str) -> None:
    pass


def _normalize_paths(path: str | Path | Sequence[str | Path] | None, include_global: bool) -> list[Path]:
    if path is None:
        raw: list[str | Path] = [] if include_global else ["."]
    elif isinstance(path, (str, Path)):
        raw = [path]
    else:
        raw = list(path)
        if not raw and not include_global:
            raw = ["."]
    roots: list[Path] = []
    seen: set[Path] = set()
    for item in raw:
        resolved = Path(item).resolve()
        if not resolved.is_dir():
            raise ScanError(f"{resolved.as_posix()} is not a folder")
        if resolved not in seen:
            seen.add(resolved)
            roots.append(resolved)
    return roots


def _unique_labels(roots: list[Path]) -> list[str]:
    used: dict[str, int] = {}
    labels: list[str] = []
    for root in roots:
        base = guard.slugify(root.name)[:31].strip("-") or "project"
        count = used.get(base, 0) + 1
        used[base] = count
        labels.append(base if count == 1 else f"{base}-{count}")
    return labels


def _linked_files(real_of: dict[str, Path], instruction: list[str], lists: dict[str, list[str]], linked: dict[str, list[str]],
                  warnings: list[str]) -> list[str]:
    """The notes one hop away, in the order they are named: LINKED_SUFFIXES, at most MAX_LINKED_BYTES each, MAX_LINKED in all."""
    wanted: list[str] = []
    for rel in instruction:
        for target in lists.get(rel, []) + linked.get(rel, []):
            if target not in wanted and target not in instruction:
                wanted.append(target)
    kept, big, other = [], 0, 0
    for target in wanted:
        if not target.casefold().endswith(LINKED_SUFFIXES):
            other += 1
            continue
        real = real_of.get(target)
        if real is None:
            continue
        try:
            size = real.stat().st_size
        except OSError:
            continue
        if size > MAX_LINKED_BYTES:
            big += 1
            continue
        kept.append(target)
    if big:
        warnings.append(f"{big} linked file(s) over {MAX_LINKED_BYTES:,} bytes left out")
    if other:
        warnings.append(f"{other} linked file(s) that are not text notes left out")
    if len(kept) > MAX_LINKED:
        warnings.append(f"only the first {MAX_LINKED} of {len(kept)} linked files followed")
        kept = kept[:MAX_LINKED]
    for rel in instruction:  # a note that was cut is not in any chain
        lists[rel] = [t for t in lists.get(rel, []) if t in kept or t in instruction]
        linked[rel] = [t for t in linked.get(rel, []) if t in kept or t in instruction]
    return sorted(kept)


def prepare(
    path: str | Path | Sequence[str | Path] | None = ".",
    out: str | Path | None = None,
    say: Any = _quiet,
    include_global: bool = False,
    home: str | Path | None = None,
) -> dict[str, Any]:
    """Find the agents' files (in one or more folders, and optionally in the user's home folder), map them, read their rules and load the store."""
    from lastro import inventory
    from lastro.graphload import load
    from lastro.inventory import chain as chain_mod
    from lastro.protocol.init import CATALOG_WORDS, EXCLUDE_WORDS, _folders_with

    roots = _normalize_paths(path, include_global)
    home_dir = Path(home).resolve() if home else Path.home().resolve()
    if include_global and not home_dir.is_dir():
        raise ScanError(f"{home_dir.as_posix()} is not a folder")
    home_agent_dirs = [home_dir / name for name in agent_table.AGENT_DIRS] if include_global else []
    folder = Path(out).resolve() if out else Path(tempfile.mkdtemp(prefix="lastro-scan-")).resolve()
    _check_out(roots, folder, home_agent_dirs)
    folder.mkdir(parents=True, exist_ok=True)

    single_project = len(roots) == 1
    nb = _notebook_name(roots[0]) if single_project else ("global-agents" if not roots else "workspace-scan")
    warnings: list[str] = []
    found: dict[str, dict[str, tuple[str, bool]]] = {}
    meta: dict[str, tuple[bool, str]] = {}  # key -> (is_global, raw_rel_in_its_root)
    real_of: dict[str, Path] = {}
    lists: dict[str, list[str]] = {}
    linked: dict[str, list[str]] = {}
    labels = _unique_labels(roots)

    for root, label in zip(roots, labels):
        say(f"scanning {root.as_posix()} …")
        walked = agent_table.walk(root)
        if walked.cut:
            warnings.append(f"the walk of {root.name} stopped after {agent_table.MAX_ENTRIES:,} files and folders; some agent files may be missing")
        proj_found = agent_table.instruction_files(root, walked.candidates)
        proj_instr = sorted({rel for items in proj_found.values() for rel in items})
        prefix = "" if single_project else f"@extra/{label}/"
        for agent_name, items in proj_found.items():
            for raw_rel, pair in items.items():
                key = prefix + raw_rel
                found.setdefault(agent_name, {})[key] = pair
                meta[key] = (False, raw_rel)
                real_of[key] = root / raw_rel
        if proj_instr:
            p_lists, p_linked = _hops(nb, root, walked.notes, proj_instr)
            for raw_rel, targets in p_lists.items():
                key = prefix + raw_rel
                lists[key] = [prefix + t for t in targets]
                for t in targets:
                    real_of.setdefault(prefix + t, root / t)
            for raw_rel, targets in p_linked.items():
                key = prefix + raw_rel
                linked[key] = [prefix + t for t in targets]
                for t in targets:
                    real_of.setdefault(prefix + t, root / t)

    if include_global:
        say("scanning global agent files (~/) …")
        g_walked = agent_table.walk_global(home_dir)
        if g_walked.cut:
            warnings.append(f"the walk of global agent files stopped after {agent_table.MAX_ENTRIES:,} entries")
        g_found = agent_table.global_instruction_files(home_dir, g_walked.candidates)
        for agent_name, items in g_found.items():
            for raw_rel, pair in items.items():
                key = f"@extra/~/{raw_rel}"
                found.setdefault(agent_name, {})[key] = pair
                meta[key] = (True, raw_rel)
                real_of[key] = home_dir / raw_rel

    names = agent_table.detected(found)
    found = {name: found[name] for name in names}
    instruction = sorted(
        {rel for name in names for rel in found[name]},
        key=lambda rel: (0 if meta.get(rel, (False, ""))[0] else 1, meta.get(rel, (False, rel))[1].count("/"), rel),
    )
    if len(instruction) > MAX_INSTRUCTION:
        warnings.append(f"only the {MAX_INSTRUCTION} instruction files nearest the top of {len(instruction)} read")
        instruction = instruction[:MAX_INSTRUCTION]
        found = {name: {rel: v for rel, v in found[name].items() if rel in instruction} for name in names}
    instruction.sort()

    scanned_paths = [r.as_posix() for r in roots]
    display_path = scanned_paths[0] if (len(scanned_paths) == 1 and not include_global) else ", ".join(
        scanned_paths + (["~ (global agent files)"] if include_global else [])
    )
    result: dict[str, Any] = {
        "path": display_path, "paths": scanned_paths, "global": include_global,
        "out": folder.as_posix(), "notebook": nb, "agents": names,
        "instruction": instruction, "linked": [], "store": None, "warnings": warnings,
    }
    if not instruction:
        return result
    extra_linked = _linked_files(real_of, instruction, lists, linked, warnings)
    say(f"found {len(instruction)} instruction files for {len(names)} agents and {len(extra_linked)} linked notes; reading them …")
    chosen = instruction + extra_linked

    if single_project:
        profile_root = roots[0]
        local_chosen = [rel for rel in chosen if not rel.startswith("@extra/")]
        extra_entries = [
            {"path": real_of[rel].as_posix(), "layer": "law" if rel in instruction else "research", "relpath": rel}
            for rel in chosen if rel.startswith("@extra/")
        ]
    else:
        profile_root = folder / "_scan_root"
        profile_root.mkdir(exist_ok=True)
        local_chosen = []
        extra_entries = [
            {"path": real_of[rel].as_posix(), "layer": "law" if rel in instruction else "research", "relpath": rel}
            for rel in chosen
        ]

    profile = {
        "lastro_profile": 1, "notebook": nb, "title": roots[0].name if single_project else nb,
        "root": profile_root.as_posix(), "language": "en",
        "layers": {"law": instruction, **({"research": extra_linked} if extra_linked else {})}, "read_order": [],
        "include": local_chosen, "extra": extra_entries,
        "exclude": _folders_with(chosen, EXCLUDE_WORDS), "catalog_only": _folders_with(chosen, CATALOG_WORDS),
    }
    (folder / "profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    workspace = folder / "workspace.json"
    workspace.write_text(json.dumps({"lastro_workspace": 1, "notebooks": [
        {"name": nb, "profile": "profile.json", "vault": "vault"}]}, indent=1) + "\n", encoding="utf-8")

    ws, profiles = inventory.load(workspace)
    records, _, summary = inventory.build(ws, profiles)
    by_rel = {r["relpath"]: r for r in records}
    ids = {rel: r["id"] for rel, r in by_rel.items()}
    chains = _chains(nb, profile_root, found, names, lists, linked, ids, meta=meta)
    for item in chains.values():
        for entry in item["chain"]:
            entry["tokens"] = by_rel[entry["relpath"]]["tokens"]
    chain_mod.apply_read_modes({r["id"]: r for r in records}, chains)
    summary["boot_chain"] = {name: {"files": len(c["chain"])} for name, c in chains.items()}
    inventory.write(folder / "inventory", records, {"version": 1, "agents": chains}, summary)

    claims = []
    rank = {"always": 0, "on_task": 1, "on_demand": 2}
    best: dict[str, int] = {}
    for item in chains.values():
        for entry in item["chain"]:
            best[entry["relpath"]] = min(best.get(entry["relpath"], 3), rank[entry["mode"]])
    # files read at every start first, then on task, then linked; the top of the project first
    ordered = sorted(records, key=lambda r: (best.get(r["relpath"], 3), r["relpath"].count("/"), r["relpath"]))
    total = 0
    for record in ordered:
        if record["excluded"]:
            continue
        lines = rule_lines(_text(Path(record["path"])))
        total += len(lines)
        room = max(0, MAX_RULES - len(claims))
        for first, last, quote, statement in lines[:room]:
            claim = {"kind": "claim", "pack": "scan", "source": record["id"], "line_start": first, "line_end": last,
                     "quote": quote, "statement": statement, "category": "rule", "authority": "owner_quote",
                     "status": "in_force", "notebook": nb, "confidence": "high"}
            claims.append({"claim": claim, "claim_id": claim_id(record["id"], quote), "line_fix": None,
                           "platform": "claude", "pack": "scan"})
    if total > len(claims):
        warnings.append(f"only the first {len(claims):,} of {total:,} rules loaded (files read at every start first)")
    _jsonl(folder / "verified" / "verified-claims.jsonl", claims)
    _jsonl(folder / "verified" / "cards.jsonl", [])
    say(f"loading {len(claims)} rules into Relate …")
    report = load.run(workspace, folder / "inventory", folder / "verified", folder / "load", models=READER, lang="en")
    if not report["ok"]:
        failed = next(v for v in report["vaults"].values() if not v["ok"])
        raise ScanError(f"the store could not be loaded: {failed['error']}")
    result.update(linked=extra_linked, store=(folder / "vault").as_posix(), workspace=workspace.as_posix(),
                  readings=len(claims), excluded=[r["relpath"] for r in records if r["excluded"]])
    return result


def _suspected(folder: Path, notebook: str) -> list[dict[str, Any]]:
    """Rule pairs the candidate finder of `lastro pairs` finds with no model, minus word-for-word copies. Never a verdict.

    Each line read here is already one rule, so the claims go to `pairs.candidates.find` as they are: the
    step of `run_pairs` that joins several readings of one statement compares every line of a file with
    every other, which took minutes on a large project and has nothing to join here.
    """
    from lastro.pairs.candidates import find
    from lastro.pairs.claims import SOURCE_FIELDS, write_jsonl

    sources = {}
    for line in (folder / "inventory" / "inventory.jsonl").read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        sources[record["id"]] = record
    unified = []
    for line in (folder / "verified" / "verified-claims.jsonl").read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        source = sources[entry["claim"]["source"]]
        unified.append({
            "claim_id": entry["claim_id"], "claim": entry["claim"], "platforms": [entry["platform"]], "readings": 1,
            "merged_ids": [], "line_fix": None, "disagree": [], "route": notebook, "level": "law",
            "read_mode": source["read_mode"], "memory_index": False, "source": {k: source.get(k) for k in SOURCE_FIELDS},
            "source_date": None, "copies": [],
        })
    candidates, _ = find(sorted(unified, key=lambda item: item["claim_id"]))
    (folder / "pairs").mkdir(parents=True, exist_ok=True)
    write_jsonl(folder / "pairs" / "candidates.jsonl", candidates)
    # a file with the same bytes as another stands for it: the same pair seen through a copy is one pair
    canon: dict[str, str] = {}
    first_of: dict[str, str] = {}
    for record in sorted(sources.values(), key=lambda r: r["relpath"]):
        clean = _strip(notebook, record["relpath"])
        same = first_of.setdefault(record["sha256"], clean) if record["sha256"] != "0" * 64 else clean
        canon[clean] = same
    found = []
    for item in candidates:
        if item.get("verdict") == "copy" or normalize_text(item["a"]["statement"]) == normalize_text(item["b"]["statement"]):
            continue  # the same words: one rule in the store, shown under copies, not a conflict
        if INDEX_LINE.match(item["a"]["statement"]) or INDEX_LINE.match(item["b"]["statement"]):
            continue  # "focus-and-pending: where things stand" names a file, it is not a rule
        found.append({
            "a": {"path": _strip(notebook, item["a"]["path"]), "line": item["a"]["lines"][0], "rule": item["a"]["statement"]},
            "b": {"path": _strip(notebook, item["b"]["path"]), "line": item["b"]["lines"][0], "rule": item["b"]["statement"]},
            "reasons": item["reasons"], "jaccard": item["jaccard"], "status": "suspected",
        })
    found.sort(key=lambda s: (-s["jaccard"], s["a"]["path"], s["a"]["line"], s["b"]["path"], s["b"]["line"]))
    kept, seen = [], set()
    for pair in found:
        spots = frozenset((canon.get(side["path"], side["path"]), side["line"]) for side in (pair["a"], pair["b"]))
        if len(spots) < 2 or spots in seen:
            continue
        seen.add(spots)
        kept.append(pair)
    return kept


def _strip(nb: str, path: str) -> str:
    stripped = path[len(nb) + 1:] if path.startswith(nb + "/") else path
    return stripped[len("@extra/"):] if stripped.startswith("@extra/") else stripped


def ask(prepared: dict[str, Any]) -> dict[str, Any]:
    """The four questions, asked to the store in Cypher (the conflicts come from `lastro pairs`)."""
    from lastro.graphload import queries as named
    from lastro.graphload.vault import open_read

    nb, store = prepared["notebook"], prepared["store"]
    with open_read(store) as session:
        chain_rows = session.read(named.load(Q_CHAIN), {"agent": None})
        gap_rows = session.read(named.load(Q_GAP), {"mode": None})
        copy_rows = session.read(Q_COPIES)
        where_rows = session.read(Q_WHERE)
        rules = session.read(Q_RULES)[0]["rules"]

    agents: dict[str, list[dict[str, Any]]] = {}
    for row in chain_rows:
        files = agents.setdefault(row["agent"], [])
        if row["path"]:
            files.append({"order": row["order"], "mode": row["mode"], "path": _strip(nb, row["path"]), "tokens": row["tokens"]})
    order = [("claude-code" if n == "claude" else n) for n in prepared["agents"]]
    agent_list = [{"name": n, "title": agent_table.TITLES.get(n, n), "files": agents.get(n, [])} for n in order]

    copies = []
    for row in copy_rows:
        smaller = min(row["a_rules"], row["b_rules"])
        if not row["identical"] and (smaller == 0 or row["shared"] * 2 < smaller):
            continue
        copies.append({"a": _strip(nb, row["a"]), "b": _strip(nb, row["b"]), "identical": bool(row["identical"]),
                       "shared": row["shared"], "a_rules": row["a_rules"], "b_rules": row["b_rules"],
                       "differ": row["a_rules"] + row["b_rules"] - 2 * row["shared"]})

    where: dict[str, list[str]] = defaultdict(list)
    for row in where_rows:
        spot = f"{_strip(nb, row['path'])}:{row['line']}"
        if spot not in where[row["claim"]]:
            where[row["claim"]].append(spot)
    groups: dict[tuple[tuple[str, ...], tuple[str, ...]], list[dict[str, Any]]] = {}
    gap_rules = []
    for row in gap_rows:
        rule = {"rule": row["title"], "where": where.get(row["claim"], []), "read_by": sorted(row["read_by"]),
                "not_read_by": sorted(row["not_read_by"])}
        gap_rules.append(rule)
        groups.setdefault((tuple(rule["read_by"]), tuple(rule["not_read_by"])), []).append(rule)
    gap = [{"read_by": list(k[0]), "not_read_by": list(k[1]), "rules": len(v),
            "files": sorted({w.rsplit(":", 1)[0] for r in v for w in r["where"]}), "examples": [r["rule"] for r in v[:3]]}
           for k, v in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    return {"agents": agent_list, "rules": rules, "copies": copies, "gap": gap, "gap_rules": gap_rules}


def run(
    path: str | Path | Sequence[str | Path] | None = ".",
    out: str | Path | None = None,
    say: Any = _quiet,
    include_global: bool = False,
    home: str | Path | None = None,
) -> dict[str, Any]:
    """The whole scan. Returns the report (see `text`)."""
    prepared = prepare(path, out, say, include_global=include_global, home=home)
    report: dict[str, Any] = {
        "path": prepared["path"], "paths": prepared["paths"], "global": prepared["global"],
        "out": prepared["out"], "store": prepared["store"],
        "workspace": prepared.get("workspace"), "warnings": prepared["warnings"],
        "instruction_files": prepared["instruction"],
        "linked_files": prepared["linked"],
    }
    if not prepared["store"]:
        report.update(summary={"agents": 0, "instruction_files": 0, "rules": 0, "copies": 0, "drift": 0, "gap": 0,
                               "suspected": 0}, agents=[], copies=[], gap=[], gap_rules=[], suspected=[], queries={})
        return report
    say("asking Relate …")
    answers = ask(prepared)
    say("looking for suspected conflicts …")
    suspected = _suspected(Path(prepared["out"]), prepared["notebook"])
    store = prepared["store"]
    report.update(
        summary={
            "agents": len(answers["agents"]), "instruction_files": len(prepared["instruction"]), "rules": answers["rules"],
            "copies": len(answers["copies"]), "drift": sum(1 for c in answers["copies"] if not c["identical"]),
            "gap": len(answers["gap_rules"]), "suspected": len(suspected),
        },
        **answers, suspected=suspected, excluded=prepared["excluded"],
        queries={
            "agents": SHOW["agents"], "copies": Q_COPIES, "gap": SHOW["gap"],
            "suspected": "the candidate finder of lastro pairs (no model): candidates.jsonl in " + (Path(prepared["out"]) / "pairs").as_posix(),
        },
        open_with=f'lastro query --vault "{Path(store).as_posix()}" boot-chain',
    )
    return report


def app_context(report: dict[str, Any]) -> Any:
    """The `lastro app` context on the scan's store, read only: the map and the reader of the project."""
    from lastro.app.api import Context
    from lastro.decide import where

    found = where(report["workspace"])
    return Context(where=found, lang="en", read_only=True, workdir=Path(tempfile.mkdtemp(prefix="lastro-app-")),
                   backups=None, resolutions=[], source="scan")


# --- the text -------------------------------------------------------------------------------------


def _plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word if n == 1 else (many or word + 's')}"


def _cut(text: str, size: int = 90) -> str:
    return text if len(text) <= size else text[: size - 1].rstrip() + "…"


def headline(report: dict[str, Any]) -> str:
    s = report["summary"]
    return " · ".join([
        _plural(s["agents"], "agent"), _plural(s["instruction_files"], "instruction file"),
        f"{_plural(s['copies'], 'copy', 'copies')} ({s['drift']} drifted)",
        f"{_plural(s['gap'], 'rule')} one agent never reads", _plural(s["suspected"], "suspected conflict"),
    ])


def text(report: dict[str, Any], limit: int = 8) -> str:
    """The report a person reads in the terminal, in English, the summary on top."""
    lines = [f"lastro scan {report['path']}", headline(report)]
    lines += [f"  note: {warning}" for warning in report.get("warnings", [])] + [""]
    if not report["store"]:
        lines.append("No agent instruction file here (CLAUDE.md, AGENTS.md, GEMINI.md, .claude/, .agents/, .cursor/rules,")
        lines.append(".cursorrules, .github/copilot-instructions.md, .windsurfrules...). Nothing to compare.")
        return "\n".join(lines)
    lines.append("Agents and what each reads, in order")
    for agent in report["agents"]:
        lines.append(f"  {agent['title']}")
        for item in agent["files"][: limit * 2]:
            lines.append(f"    {item['order']:>2}. {item['path']}  ({item['mode']}, {item['tokens']:,} tokens)")
        if len(agent["files"]) > limit * 2:
            lines.append(f"    ... {len(agent['files']) - limit * 2} more (--json lists every file)")
    lines += ["", "Copies of one file in different places"]
    if not report["copies"]:
        lines.append("  none")
    for copy in report["copies"][:limit]:
        state = "identical" if copy["identical"] else f"drifted: {_plural(copy['differ'], 'rule')} differ, {copy['shared']} shared"
        lines.append(f"  {copy['a']}  ~  {copy['b']}  ({state})")
    lines += ["", "Rules one agent reads and another never does"]
    if not report["gap"]:
        lines.append("  none: every rule reaches every agent")
    titles = agent_table.TITLES
    for group in report["gap"][:limit]:
        readers = ", ".join(titles.get(n, n) for n in group["read_by"])
        others = ", ".join(titles.get(n, n) for n in group["not_read_by"])
        lines.append(f"  {_plural(group['rules'], 'rule')} read by {readers}, never by {others}  ({', '.join(group['files'][:3])})")
        for example in group["examples"][:2]:
            lines.append(f"    - {_cut(example)}")
    lines += ["", "Suspected conflicts (similar rules with different words; found with no model, not judged)"]
    if not report["suspected"]:
        lines.append("  none")
    for item in report["suspected"][:limit]:
        lines.append(f"  suspected: {item['a']['path']}:{item['a']['line']}  vs  {item['b']['path']}:{item['b']['line']}")
        lines.append(f"    - {_cut(item['a']['rule'])}")
        lines.append(f"    - {_cut(item['b']['rule'])}")
    if len(report["suspected"]) > limit:
        lines.append(f"  ... {len(report['suspected']) - limit} more (--json lists them all)")
    lines += ["", "How each section was asked"]
    for name, query in report["queries"].items():
        lines.append(f"  {name + ':':10} {query}")
    if len(report.get("paths", [])) == 1 and not report.get("global"):
        untouched = f"Nothing was written in {report['path']}."
    else:
        untouched = "Nothing was written in any scanned folder."
    lines += ["", f"Store (Relate, directory mode): {report['store']}",
              f"Ask it again:  {report['open_with']}",
              untouched]
    return "\n".join(lines)
