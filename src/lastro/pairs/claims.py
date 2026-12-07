"""Unified claims: one record per statement of a source, linked to its source and routed.

Every platform run of `lastro verify` writes a `verified-claims.jsonl`
(`{"claim": {...}, "claim_id", "line_fix", "markdown_relaxed", "platform", "pack"}`).

Readings of one statement become one claim. The same quote read twice has the
same claim id. But platforms cut the same sentence differently, so readings of
one source are also joined when one quote holds the other (after
`normalize_text` and `strip_markdown`, case aside), or when their lines overlap
and the content words of one are mostly in the other (MERGE_OVERLAP_MIN of the
smaller set). Overlapping lines alone are not enough: a long paragraph line
often holds two different rules, and a reader that wrote them as two claims
meant two claims.

A joined claim keeps the longest quote (and its claim id, which is one of the
verified ids), the union of the lines (in `line_fix`), every platform that read
it, and `merged_ids` (the claim ids it absorbed, for the graph load to fuse).
Category, status, authority and notebook go by the majority of the readings;
a tie goes to the strongest reading: a dated revocation, then the owner's
words, then the newer date. Optional fields the longest reading left empty
come from the other readings.

    {"claim_id", "claim": {...}, "platforms": [...], "readings": n, "merged_ids": [...],
     "line_fix", "disagree": [fields the readings did not agree on], "route": "<notebook>" | "global",
     "level": "law|decision|state|memory|log|reference", "read_mode": "<the strongest of the
     file and its identical copies>", "memory_index": true | false, "source": {id, root, relpath,
     notebook, layer, file_kind, read_mode, weight_class, agent_origin, mtime}, "source_date", "copies": [...]}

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

`memory_index`: the claim was read in the index of an agent memory
(`MEMORY.md` at the root of the memory folder), where each line only sums up
a note. The queue treats such a line as a truncated mention of its note.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from lastro.pairs import PairsError
from lastro.pairs.text import content_words, overlap, quote_key
from lastro.schema.contracts import PLATFORMS, validate

READ_RANK = {"always": 3, "on_task": 2, "on_demand": 1, "unreached": 0}
LEVEL_RANK = {"law": 5, "decision": 4, "state": 3, "memory": 2, "log": 1, "reference": 0}
RULE_FILES = ("law", "instructions", "skill", "state", "index")
REFERENCE_FILES = ("research", "report")
OUT_OF_FORCE = ("superseded", "revoked", "suspended")
OWNER = ("owner_quote", "owner_approved")
COMPARED_FIELDS = ("category", "status", "authority", "notebook", "date")
VOTED_FIELDS = ("category", "status", "authority", "notebook")
FILLED_FIELDS = ("date", "date_raw", "decided_by", "subject", "scope", "supersedes_hint")
SOURCE_FIELDS = ("id", "root", "relpath", "notebook", "layer", "file_kind", "read_mode", "weight_class", "agent_origin", "mtime")
MEMORY_INDEX_NAMES = ("memory.md",)
MERGE_OVERLAP_MIN = 0.6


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


def is_memory_index(source: dict[str, Any]) -> bool:
    return source.get("file_kind") == "memory" and str(source.get("relpath", "")).casefold() in MEMORY_INDEX_NAMES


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


# --- joining the readings of one statement --------------------------------------------------


def _span(entry: dict[str, Any]) -> tuple[int, int]:
    fix = entry.get("line_fix")
    return (fix[0], fix[1]) if fix else (entry["claim"]["line_start"], entry["claim"]["line_end"])


def strength(entry: dict[str, Any]) -> tuple[bool, bool, str]:
    """A dated revocation, then the owner's words, then the newer date."""
    claim = entry["claim"]
    return (claim["status"] in OUT_OF_FORCE and bool(claim.get("date")), claim["authority"] in OWNER, claim.get("date") or "")


def _vote(readings: list[dict[str, Any]], field: str) -> Any:
    values = [e["claim"][field] for e in readings]
    if field == "notebook" and any(v != "ambiguous" for v in values):
        values = [v for v in values if v != "ambiguous"]
    votes = Counter(values)
    top = max(votes.values())
    tied = {value for value, n in votes.items() if n == top}
    if len(tied) == 1:
        return tied.pop()
    best = max((e for e in readings if e["claim"][field] in tied), key=lambda e: (strength(e), -PLATFORMS.index(e["platform"])))
    return best["claim"][field]


def same_statement(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Two readings of one source that are one statement (see the module text)."""
    ka, kb = quote_key(a["claim"]["quote"]), quote_key(b["claim"]["quote"])
    if ka and kb and (ka in kb or kb in ka):
        return True
    (a1, a2), (b1, b2) = _span(a), _span(b)
    if a1 > b2 or b1 > a2:
        return False
    return overlap(content_words(a["claim"]["quote"]), content_words(b["claim"]["quote"])) >= MERGE_OVERLAP_MIN


def join_readings(entries: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Groups of readings, one per statement: same claim id, or same source and `same_statement`."""
    by_id: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        by_id.setdefault(entry["claim_id"], []).append(entry)
    ids = sorted(by_id)
    parent = {cid: cid for cid in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_source: dict[str, list[str]] = {}
    for cid in ids:
        by_source.setdefault(by_id[cid][0]["claim"]["source"], []).append(cid)
    for group in by_source.values():
        for i, x in enumerate(group):
            for y in group[i + 1:]:
                if find(x) != find(y) and same_statement(by_id[x][0], by_id[y][0]):
                    parent[find(x)] = find(y)
    clusters: dict[str, list[dict[str, Any]]] = {}
    for cid in ids:
        clusters.setdefault(find(cid), []).extend(by_id[cid])
    return [clusters[key] for key in sorted(clusters)]


def merge(readings: list[dict[str, Any]]) -> dict[str, Any]:
    """One statement from its readings: the longest quote, the union of the lines, the votes."""
    rep = max(readings, key=lambda e: (len(quote_key(e["claim"]["quote"])), -PLATFORMS.index(e["platform"]), e["claim_id"]))
    claim = dict(rep["claim"])
    for field in VOTED_FIELDS:
        claim[field] = _vote(readings, field)
    for field in FILLED_FIELDS:
        if claim.get(field) in (None, "", {}):
            for entry in sorted(readings, key=strength, reverse=True):
                if entry["claim"].get(field) not in (None, "", {}):
                    claim[field] = entry["claim"][field]
                    break
    spans = [_span(e) for e in readings]
    first, last = min(s[0] for s in spans), max(s[1] for s in spans)
    ids = sorted({e["claim_id"] for e in readings} - {rep["claim_id"]})
    disagree = [f for f in COMPARED_FIELDS if len({json.dumps(e["claim"].get(f)) for e in readings}) > 1]
    return {
        "claim_id": rep["claim_id"], "claim": claim,
        "platforms": sorted({e["platform"] for e in readings}, key=PLATFORMS.index),
        "readings": len(readings), "merged_ids": ids,
        "line_fix": None if (first, last) == (claim["line_start"], claim["line_end"]) else [first, last],
        "disagree": disagree,
    }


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

    unified: list[dict[str, Any]] = []
    held: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    distinct_ids = len({e["claim_id"] for e in entries})
    groups = join_readings(entries)
    for readings in groups:
        base = merge(readings)
        claim = base["claim"]
        source = sources.get(claim["source"])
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
            "read_mode": max(modes, key=READ_RANK.__getitem__), "memory_index": is_memory_index(source),
            "source": view, "source_date": (source.get("mtime") or "")[:10] or None, "copies": reach[1:],
        })
        counts[f"route:{route}"] += 1
        counts["multi_platform"] += len(base["platforms"]) > 1
    unified.sort(key=lambda item: item["claim_id"])
    held.sort(key=lambda item: item["claim_id"])
    stats = {
        "readings": len(entries), "claim_ids": distinct_ids, "statements": len(groups),
        "joined_ids": distinct_ids - len(groups), "unified": len(unified), "held": len(held),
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
        "memory_index": bool(item.get("memory_index")),
    }


def load_unified(path: str | Path) -> dict[str, dict[str, Any]]:
    """claims.jsonl, as `lastro pairs` wrote it, by claim id."""
    found: dict[str, dict[str, Any]] = {}
    for number, item, problem in read_jsonl(Path(path)):
        if problem or not isinstance(item, dict) or "claim_id" not in item or "route" not in item:
            raise PairsError(f"{path}, line {number}: not a unified claim ({problem or 'claim_id or route missing'})")
        found[item["claim_id"]] = item
    return found
