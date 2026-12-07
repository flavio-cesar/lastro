"""B1: the deterministic inventory of a workspace. No model reads anything here.

    python -m lastro inventory --workspace workspace.yaml --out FOLDER

writes three files to FOLDER:

    inventory.jsonl          one `source` record per file, sorted by id
    boot-chain.json          what each agent reads when it starts, in order, and its tokens
    inventory-summary.json   files and tokens by root, layer and read mode; copies,
                             exclusions, links, the largest file and every problem

The notebooks are only read. Running it twice on unchanged files writes the
same bytes (the `mtime` of each record comes from the file itself).
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from lastro.guard import GuardError
from lastro.inventory import chain, links, scan
from lastro.schema.contracts import EXCLUSIONS, LAYERS, READ_MODES, validate
from lastro.schema.profile import Profile, ProfileError, Workspace, load_profile, load_workspace

FILES = ("inventory.jsonl", "boot-chain.json", "inventory-summary.json")
LIST_HOLDERS = scan.INSTRUCTION_NAMES + ("skill.md",)


def load(workspace_file: str | Path) -> tuple[Workspace, dict[str, Profile]]:
    ws = load_workspace(workspace_file)
    profiles = {}
    for entry in ws.all_notebooks():
        profile = load_profile(entry.profile)
        if profile.notebook != entry.name:
            raise ProfileError(f"{entry.profile}: notebook {profile.notebook!r} is listed in the workspace as {entry.name!r}")
        profiles[entry.name] = profile
    return ws, profiles


def build(ws: Workspace, profiles: dict[str, Profile]) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """The records (sorted by id), the boot chains and the summary of a workspace."""
    problems: list[dict[str, Any]] = []
    found = scan.discover(ws, profiles, problems)
    resolver = links.Resolver(found)
    encoding = scan.load_encoding()
    records: dict[str, dict[str, Any]] = {}
    lists: dict[str, list[str]] = {}
    counts: Counter[str] = Counter()
    for item in found:
        record, text = scan.describe(item, encoding, problems)
        if record is None:
            continue
        if text is not None:
            record["links"], unresolved, cross = links.links_of(item.id, text, resolver)
            counts["unresolved"] += unresolved
            counts["cross_root"] += cross
            if scan.file_name(item.relpath).casefold() in LIST_HOLDERS:
                lists[item.id] = links.read_list_items(text)
        records[item.id] = record
    for record in records.values():  # a file that vanished while the walk ran is not a target
        record["links"] = [key for key in record["links"] if key in records]
        counts["resolved"] += len(record["links"])
    scan.mark_duplicates(records)
    chains = chain.build_chains(ws, profiles, records, lists, resolver)
    chain.apply_read_modes(records, chains)
    ordered = [records[key] for key in sorted(records)]
    invalid = [(r["id"], problem) for r in ordered for problem in validate(r, "source")]
    if invalid:
        raise ValueError("the inventory made records that break the contract: " + "; ".join(f"{k}: {p}" for k, p in invalid[:10]))
    tokenizer = scan.ESTIMATE if encoding is None else scan.TOKENIZER
    return ordered, {"version": 1, "agents": chains}, summarize(ws, ordered, chains, counts, problems, tokenizer)


def summarize(ws: Workspace, records: list[dict[str, Any]], chains: dict[str, Any], counts: Counter[str],
              problems: list[dict[str, Any]], tokenizer: str) -> dict[str, Any]:
    def bucket() -> dict[str, int]:
        return {"files": 0, "tokens": 0, "words": 0, "bytes": 0}

    total = bucket()
    by_root: dict[str, dict[str, int]] = {}
    by_layer = {layer: bucket() for layer in LAYERS}
    by_mode = {mode: bucket() for mode in READ_MODES}
    by_kind: dict[str, dict[str, int]] = {}
    excluded = {reason: 0 for reason in EXCLUSIONS}
    copies = copy_tokens = 0
    groups = set()
    for r in records:
        for table in (total, by_root.setdefault(r["root"], bucket()), by_layer[r["layer"]],
                      by_mode[r["read_mode"]], by_kind.setdefault(r["file_kind"], bucket())):
            table["files"] += 1
            table["tokens"] += r["tokens"]
            table["words"] += r["words"]
            table["bytes"] += r["bytes"]
        if r["excluded"]:
            excluded[r["excluded"]] += 1
        if r["duplicate_of"]:
            copies += 1
            copy_tokens += r["tokens"]
            groups.add(r["duplicate_of"])
    largest = max(records, key=lambda r: (r["tokens"], r["id"])) if records else None
    return {
        "version": 1,
        "workspace": ws.source.as_posix(),
        "tokenizer": tokenizer,
        "tokens_estimated": tokenizer == scan.ESTIMATE,
        **total,
        "by_root": {name: by_root[name] for name in sorted(by_root)},
        "by_layer": by_layer,
        "by_read_mode": by_mode,
        "by_file_kind": {name: by_kind[name] for name in sorted(by_kind)},
        "duplicates": {"copies": copies, "groups": len(groups), "tokens_in_copies": copy_tokens},
        "excluded": excluded,
        "links": {"resolved": counts["resolved"], "cross_root": counts["cross_root"], "unresolved": counts["unresolved"]},
        "unresolved_links": counts["unresolved"],
        "largest": None if largest is None else {k: largest[k] for k in ("id", "root", "relpath", "tokens")},
        "boot_chain": {
            name: {k: c[k] for k in ("files", "files_always", "tokens_always", "tokens_on_task", "tokens")}
            for name, c in chains.items()
        },
        "problems": sorted(problems, key=lambda p: json.dumps(p, sort_keys=True, ensure_ascii=False)),
    }


def _check_out(out: Path, ws: Workspace, profiles: dict[str, Profile]) -> None:
    """Lastro never writes in a notebook or an agent memory."""
    target = out.resolve()
    roots = [(name, p.root) for name, p in profiles.items()] + [(m.name, m.path) for m in ws.agent_memory]
    for name, root in roots:
        root = root.resolve()
        if target == root or root in target.parents:
            raise GuardError(f"the output folder {target.as_posix()} is inside {name} ({root.as_posix()}); pick a folder outside every notebook")


def write(out: str | Path, records: list[dict[str, Any]], chains: dict[str, Any], summary: dict[str, Any]) -> list[Path]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    lines = "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in records)
    paths = [out / name for name in FILES]
    paths[0].write_bytes(lines.encode("utf-8"))
    paths[1].write_bytes((json.dumps(chains, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    paths[2].write_bytes((json.dumps(summary, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    return paths


def run(workspace_file: str | Path, out: str | Path) -> dict[str, Any]:
    """Build the inventory and write its three files. Returns the summary."""
    ws, profiles = load(workspace_file)
    _check_out(Path(out), ws, profiles)
    records, chains, summary = build(ws, profiles)
    write(out, records, chains, summary)
    return summary


def short_text(summary: dict[str, Any], out: str | Path, seconds: float) -> str:
    def n(value: int) -> str:
        return f"{value:,}"

    lines = [f"inventory: {n(summary['files'])} files, {n(summary['tokens'])} tokens ({summary['tokenizer']}) in {seconds:.1f} s"]
    lines.append("  by root:    " + "; ".join(f"{k} {n(v['files'])} files {n(v['tokens'])} tokens" for k, v in summary["by_root"].items()))
    lines.append("  by layer:   " + "; ".join(f"{k} {n(v['files'])} files {n(v['tokens'])} tokens" for k, v in summary["by_layer"].items()))
    lines.append("  read mode:  " + "; ".join(f"{k} {n(v['files'])} files {n(v['tokens'])} tokens" for k, v in summary["by_read_mode"].items()))
    lines.append("  excluded:   " + ", ".join(f"{k} {v}" for k, v in summary["excluded"].items() if v) if any(summary["excluded"].values()) else "  excluded:   none")
    d = summary["duplicates"]
    lines.append(f"  copies:     {n(d['copies'])} identical copies in {n(d['groups'])} groups ({n(d['tokens_in_copies'])} tokens)")
    lk = summary["links"]
    lines.append(f"  links:      {n(lk['resolved'])} resolved, {n(lk['cross_root'])} to another root, {n(lk['unresolved'])} unresolved")
    for name, c in summary["boot_chain"].items():
        lines.append(f"  boot chain: {name} {c['files']} files, {n(c['tokens_always'])} tokens always + {n(c['tokens_on_task'])} on task")
    if summary["problems"]:
        lines.append(f"  problems:   {len(summary['problems'])} (listed in inventory-summary.json)")
    lines.append(f"wrote {', '.join(FILES)} to {Path(out).as_posix()}")
    return "\n".join(lines)
