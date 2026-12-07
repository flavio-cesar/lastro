"""Unified claims: one record per claim id, linked to its source and routed.

Every platform run of `lastro verify` writes a `verified-claims.jsonl`
(`{"claim": {...}, "claim_id", "line_fix", "markdown_relaxed", "platform", "pack"}`).
The same sentence read by two platforms has the same claim id (the id is the
source and the normalized quote), so it becomes one unified claim that keeps
the list of platforms that found it:

    {"claim_id", "claim": {...}, "platforms": [...], "readings": n, "line_fix",
     "disagree": [fields the readings did not agree on], "route": "<notebook>" | "global",
     "level": "law|decision|state|memory|log|reference", "read_mode": "<the strongest of the
     file and its identical copies>", "source": {id, root, relpath, notebook, layer, file_kind,
     read_mode, weight_class, agent_origin, mtime}, "source_date", "copies": [...]}

The representative reading is the category most readers gave, then a high
confidence, then the platform order of `contracts.PLATFORMS` (as the graph
loader picks it).

Routing is the graph loader's: a claim goes to the notebook its reader gave;
`global` stays global (compared with every notebook); `ambiguous` goes to the
notebook of its source (a source of the global notebook makes it global). An
ambiguous claim read in an agent's own memory has no notebook yet and is held
apart (`claims-held.jsonl`, reason `agent_memory`), and so is a claim of a
notebook the workspace does not list (`no_notebook`) or of a source that is
not in the inventory or is excluded.

`level` is the hierarchy of the plan (4.3): law > decision > state > memory >
log > reference. A rule written in a law, instructions, skill, state or index
file is law; a rule written in an agenda, a plan or a loose note is log; a
claim of an agent memory (or of category memory) is memory; anything read in
research is reference.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from lastro.pairs import PairsError
from lastro.schema.contracts import PLATFORMS, validate

READ_RANK = {"always": 3, "on_task": 2, "on_demand": 1, "unreached": 0}
LEVEL_RANK = {"law": 5, "decision": 4, "state": 3, "memory": 2, "log": 1, "reference": 0}
RULE_FILES = ("law", "instructions", "skill", "state", "index")
REFERENCE_FILES = ("research", "report")
OUT_OF_FORCE = ("superseded", "revoked", "suspended")
COMPARED_FIELDS = ("category", "status", "authority", "notebook", "date")
SOURCE_FIELDS = ("id", "root", "relpath", "notebook", "layer", "file_kind", "read_mode", "weight_class", "agent_origin", "mtime")


def read_jsonl(path: Path) -> Iterable[tuple[int, Any, str | None]]:
    """(line number, record, problem) for every non-blank line."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise PairsError(f"{path} cannot be read: {exc.strerror or exc}") from exc
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    for number, raw in enumerate(data.split(b"\n"), 1):
        raw = raw.rstrip(b"\r")
        if not raw.strip():
            continue
        try:
            yield number, json.loads(raw.decode("utf-8")), None
        except (UnicodeDecodeError, ValueError) as exc:
            yield number, None, f"not a JSON line: {exc}"


def write_jsonl(path: Path, items: Iterable[dict[str, Any]]) -> int:
    count = 0
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
            count += 1
    return count


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def verified_files(paths: Iterable[str | Path]) -> list[Path]:
    """Every verified-claims file named, a folder standing for the ones below it."""
    found: list[Path] = []
    for item in paths:
        path = Path(item)
        if path.is_dir():
            below = sorted(path.rglob("verified-claims*.jsonl"))
            if not below:
                raise PairsError(f"{path}: no verified-claims.jsonl below this folder")
            found += below
        elif path.is_file():
            found.append(path)
        else:
            raise PairsError(f"{path} does not exist")
    unique: dict[str, Path] = {}
    for path in found:
        unique.setdefault(str(path.resolve()), path)
    return list(unique.values())


def read_verified(paths: Iterable[str | Path]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The valid entries of every file, and what was refused (counted and explained)."""
    entries: list[dict[str, Any]] = []
    refused: list[dict[str, Any]] = []
    lines = 0
    files = verified_files(paths)
    for path in files:
        for number, entry, problem in read_jsonl(path):
            lines += 1
            if problem is None:
                if not isinstance(entry, dict) or not isinstance(entry.get("claim"), dict):
                    problem = "a verified claim is {\"claim\": {...}, \"claim_id\", \"platform\", ...}"
                else:
                    issues = validate(entry["claim"], "claim")
                    if not isinstance(entry.get("claim_id"), str) or not entry["claim_id"].startswith("c-"):
                        issues.append("claim_id must be c- followed by a hash")
                    if entry.get("platform") not in PLATFORMS:
                        issues.append(f"platform must be one of {', '.join(PLATFORMS)}")
                    problem = "; ".join(issues) or None
            if problem:
                refused.append({"file": path.as_posix(), "line": number, "detail": problem[:300]})
                continue
            entries.append(entry)
    return entries, {"files": [p.as_posix() for p in files], "lines": lines, "valid": len(entries),
                     "refused": len(refused), "refused_detail": refused[:100]}


def level_of(category: str, file_kind: str) -> str:
    if file_kind == "memory" or category == "memory":
        return "memory"
    if file_kind in REFERENCE_FILES:
        return "reference"
    if category in ("decision", "state"):
        return category
    return "law" if file_kind in RULE_FILES else "log"


def _representative(readings: list[dict[str, Any]]) -> dict[str, Any]:
    votes = Counter(entry["claim"]["category"] for entry in readings)
    top = max(votes.values())
    category = min((c for c, n in votes.items() if n == top), key=lambda c: ("rule", "decision", "state", "memory").index(c))
    chosen = [entry for entry in readings if entry["claim"]["category"] == category]
    return min(chosen, key=lambda e: (e["claim"]["confidence"] != "high", PLATFORMS.index(e["platform"]), e.get("pack") or ""))


def route_of(claim: dict[str, Any], source: dict[str, Any], notebooks: set[str]) -> tuple[str | None, str | None]:
    """(route, None) or (None, reason it is held)."""
    notebook = claim["notebook"]
    if notebook == "ambiguous":
        if source["notebook"] == "ambiguous":
            return None, "agent_memory"
        notebook = source["notebook"]
    if notebook == "global":
        return "global", None
    if notebook not in notebooks:
        return None, "no_notebook"
    return notebook, None


def unify(
    entries: list[dict[str, Any]], inventory: list[dict[str, Any]], notebooks: Iterable[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Unified claims (sorted by id), held claims and the counts."""
    sources = {record["id"]: record for record in inventory}
    copies: dict[str, list[str]] = {}
    for record in inventory:
        if record.get("duplicate_of"):
            copies.setdefault(record["duplicate_of"], []).append(record["id"])
    names = set(notebooks) - {"global", "ambiguous"}
    by_id: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        by_id.setdefault(entry["claim_id"], []).append(entry)

    unified: list[dict[str, Any]] = []
    held: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    for cid in sorted(by_id):
        readings = by_id[cid]
        rep = _representative(readings)
        claim = rep["claim"]
        platforms = sorted({e["platform"] for e in readings}, key=PLATFORMS.index)
        disagree = [f for f in COMPARED_FIELDS if len({json.dumps(e["claim"].get(f)) for e in readings}) > 1]
        source = sources.get(claim["source"])
        base = {"claim_id": cid, "claim": claim, "platforms": platforms, "readings": len(readings),
                "line_fix": rep.get("line_fix"), "disagree": disagree}
        if source is None:
            held.append({**base, "reason": "source_unknown", "source": {"id": claim["source"]}})
            counts["held:source_unknown"] += 1
            continue
        view = {key: source.get(key) for key in SOURCE_FIELDS}
        if source.get("excluded"):
            held.append({**base, "reason": "source_excluded", "source": view})
            counts["held:source_excluded"] += 1
            continue
        route, reason = route_of(claim, source, names)
        if route is None:
            held.append({**base, "reason": reason, "source": view})
            counts[f"held:{reason}"] += 1
            continue
        reach = [source["id"]] + sorted(copies.get(source["id"], []))
        modes = [sources[s]["read_mode"] for s in reach if s in sources]
        unified.append({
            **base, "route": route, "level": level_of(claim["category"], source["file_kind"]),
            "read_mode": max(modes, key=READ_RANK.__getitem__), "source": view,
            "source_date": (source.get("mtime") or "")[:10] or None, "copies": reach[1:],
        })
        counts[f"route:{route}"] += 1
        counts["multi_platform"] += len(platforms) > 1
    stats = {
        "readings": len(entries), "unified": len(unified), "held": len(held),
        "by_route": {k[6:]: v for k, v in sorted(counts.items()) if k.startswith("route:")},
        "held_by_reason": {k[5:]: v for k, v in sorted(counts.items()) if k.startswith("held:")},
        "found_by_more_than_one_platform": counts["multi_platform"],
    }
    return unified, held, stats


def claim_view(item: dict[str, Any]) -> dict[str, Any]:
    """What a candidate, a judge request and the queue need to know about one unified claim."""
    claim = item["claim"]
    source = item["source"]
    first, last = item.get("line_fix") or (claim["line_start"], claim["line_end"])
    return {
        "id": item["claim_id"], "notebook": item["route"], "category": claim["category"], "status": claim["status"],
        "authority": claim["authority"], "date": claim.get("date"), "source_date": item.get("source_date"),
        "read_mode": item["read_mode"], "level": item["level"], "file_kind": source.get("file_kind"),
        "statement": claim["statement"], "quote": claim["quote"], "subject": claim.get("subject"),
        "scope": claim.get("scope") or {}, "supersedes_hint": claim.get("supersedes_hint"),
        "decided_by": claim.get("decided_by"), "confidence": claim["confidence"], "platforms": item["platforms"],
        "source": source.get("id"), "path": f"{source.get('root')}/{source.get('relpath')}", "lines": [first, last],
    }


def load_unified(path: str | Path) -> dict[str, dict[str, Any]]:
    """claims.jsonl, as `lastro pairs` wrote it, by claim id."""
    found: dict[str, dict[str, Any]] = {}
    for number, item, problem in read_jsonl(Path(path)):
        if problem or not isinstance(item, dict) or "claim_id" not in item or "route" not in item:
            raise PairsError(f"{path}, line {number}: not a unified claim ({problem or 'claim_id or route missing'})")
        found[item["claim_id"]] = item
    return found
