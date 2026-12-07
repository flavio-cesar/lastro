"""Read the files a load starts from, and refuse what breaks the contract.

    inventory.jsonl        `source` records (B1)
    boot-chain.json        {"version": 1, "agents": {name: {"chain": [entry, ...]}}} (B1)
    verified-claims.jsonl  {"claim": {...}, "claim_id", "line_fix", "platform", "pack"} (B2a)
    cards.jsonl            {"card": {...}, "platform", "pack"} (B2a)
    pairs.jsonl            `pair` records, optional (pair step)
    resolutions.jsonl      `resolution` records, optional (pair step)
    claims.jsonl           unified claims of `lastro pairs`, optional: readings of one statement by
                           several platforms already joined, with the ids each absorbed (`merged_ids`)
    truncated.jsonl        lines of an agent's memory index that sum up a note, optional (`lastro resolve`)

A record that breaks the contract is skipped, counted and explained in
`Inputs.skipped` (file, line, reason, detail); the load goes on with the rest.
A file that cannot be read at all, or an inventory with no valid record,
stops the load with LoadError: without it nothing can be placed.

When the same claim comes twice from one platform, the last one is kept (as
`lastro verify` does). A source with cards from several platforms keeps the
card of the first platform in `contracts.PLATFORMS` order.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from lastro.schema.contracts import PLATFORMS, validate

CLAIM_ID_RE = re.compile(r"^c-[0-9a-f]{12}$")
OUT_OF_FORCE = ("revoked", "superseded", "suspended")
CHAIN_MODES = ("always", "on_task", "on_demand")
AGENT_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,30}$")
SKIPPED_KEPT = 200  # explained one by one; beyond this only counted


class LoadError(RuntimeError):
    """The load cannot start. The message says which file and why."""


@dataclass
class Inputs:
    sources: dict[str, dict[str, Any]] = field(default_factory=dict)
    chains: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    claims: list[dict[str, Any]] = field(default_factory=list)
    cards: dict[str, dict[str, Any]] = field(default_factory=dict)
    pairs: list[dict[str, Any]] = field(default_factory=list)
    resolutions: list[dict[str, Any]] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)
    counts: dict[str, Counter[str]] = field(default_factory=dict)
    merged: dict[str, str] = field(default_factory=dict)  # claim id absorbed by a unified claim -> its id
    truncated: list[tuple[str, str | None]] = field(default_factory=list)  # (memory index claim, note claim)

    def skip(self, file: str, line: int | None, reason: str, detail: str) -> None:
        self.counts.setdefault(file, Counter())["skipped"] += 1
        self.counts[file]["skipped:" + reason] += 1
        if len(self.skipped) < SKIPPED_KEPT:
            self.skipped.append({"file": file, "line": line, "reason": reason, "detail": detail[:300]})

    def count(self, file: str, what: str, n: int = 1) -> None:
        self.counts.setdefault(file, Counter())[what] += n

    def summary(self) -> dict[str, Any]:
        return {
            "counts": {name: dict(sorted(c.items())) for name, c in sorted(self.counts.items())},
            "skipped_total": sum(c["skipped"] for c in self.counts.values()),
            "skipped": self.skipped,
        }


def _lines(path: Path) -> Iterator[tuple[int, Any, str | None]]:
    """(line number, record, problem) for every non-blank line of a JSON Lines file."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise LoadError(f"{path} cannot be read: {exc.strerror or exc}") from exc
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


def _read_inventory(path: Path, inputs: Inputs) -> None:
    name = path.name
    for number, record, problem in _lines(path):
        inputs.count(name, "lines")
        if problem:
            inputs.skip(name, number, "not_json", problem)
            continue
        problems = validate(record, "source")
        if problems:
            inputs.skip(name, number, "invalid_record", "; ".join(problems))
            continue
        if record["id"] in inputs.sources:
            inputs.skip(name, number, "repeated", f"source id {record['id']} repeats")
            continue
        inputs.sources[record["id"]] = record
        inputs.count(name, "kept")
    if not inputs.sources:
        raise LoadError(f"{path} holds no valid source record: nothing can be placed")


def _read_chains(path: Path, inputs: Inputs) -> None:
    name = path.name
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise LoadError(f"{path} cannot be read: {exc.strerror or exc}") from exc
    except ValueError as exc:
        raise LoadError(f"{path} is not JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("version") != 1:
        raise LoadError(f"{path}: version must be 1")
    agents = data.get("agents")
    if not isinstance(agents, dict):
        raise LoadError(f"{path}: agents must map each agent to its chain")
    for agent in sorted(agents):
        chain = agents[agent].get("chain") if isinstance(agents[agent], dict) else None
        if not AGENT_NAME_RE.match(str(agent)) or not isinstance(chain, list):
            inputs.skip(name, None, "invalid_agent", f"agent {agent!r} has no chain list or a name that is not a slug")
            continue
        kept: list[dict[str, Any]] = []
        seen = set()
        for index, entry in enumerate(chain):
            inputs.count(name, "entries")
            where = f"{agent}[{index}]"
            if not isinstance(entry, dict):
                inputs.skip(name, None, "invalid_entry", f"{where} is not an object")
                continue
            order, sid, mode = entry.get("order"), entry.get("source_id"), entry.get("mode")
            if isinstance(order, bool) or not isinstance(order, int) or order < 1:
                inputs.skip(name, None, "invalid_entry", f"{where}: order must be a whole number from 1")
                continue
            if mode not in CHAIN_MODES:
                inputs.skip(name, None, "invalid_entry", f"{where}: mode must be one of {', '.join(CHAIN_MODES)}")
                continue
            if sid not in inputs.sources:
                inputs.skip(name, None, "source_unknown", f"{where}: {sid} is not in the inventory")
                continue
            if sid in seen:
                inputs.skip(name, None, "repeated", f"{where}: {sid} is already in the chain of {agent}")
                continue
            seen.add(sid)
            kept.append({"order": order, "source_id": sid, "mode": mode})
            inputs.count(name, "kept")
        inputs.chains[agent] = sorted(kept, key=lambda e: e["order"])


def _check_line_fix(value: Any) -> str | None:
    if value is None:
        return None
    ok = (
        isinstance(value, list) and len(value) == 2
        and all(isinstance(v, int) and not isinstance(v, bool) and v >= 1 for v in value)
        and value[0] <= value[1]
    )
    return None if ok else "line_fix must be null or [first line, last line]"


def _read_claims(path: Path, inputs: Inputs) -> None:
    name = path.name
    kept: dict[tuple[str, str], dict[str, Any]] = {}
    for number, entry, problem in _lines(path):
        inputs.count(name, "lines")
        if problem:
            inputs.skip(name, number, "not_json", problem)
            continue
        if not isinstance(entry, dict) or not isinstance(entry.get("claim"), dict):
            inputs.skip(name, number, "invalid_entry", "a verified claim is {\"claim\": {...}, \"claim_id\", \"line_fix\", \"platform\", \"pack\"}")
            continue
        problems = validate(entry["claim"], "claim")
        if not isinstance(entry.get("claim_id"), str) or not CLAIM_ID_RE.match(entry["claim_id"]):
            problems.append("claim_id must be c- followed by 12 hex digits")
        if entry.get("platform") not in PLATFORMS:
            problems.append(f"platform must be one of {', '.join(PLATFORMS)}")
        fix = _check_line_fix(entry.get("line_fix"))
        if fix:
            problems.append(fix)
        if problems:
            inputs.skip(name, number, "invalid_record", "; ".join(problems))
            continue
        source = inputs.sources.get(entry["claim"]["source"])
        if source is None:
            inputs.skip(name, number, "source_unknown", f"{entry['claim']['source']} is not in the inventory")
            continue
        if source.get("excluded"):
            inputs.skip(name, number, "source_excluded", f"{entry['claim']['source']} is excluded ({source['excluded']})")
            continue
        key = (entry["claim_id"], entry["platform"])
        if key in kept:
            inputs.count(name, "repeated")
        kept[key] = {
            "claim": entry["claim"], "claim_id": entry["claim_id"], "line_fix": entry.get("line_fix"),
            "platform": entry["platform"], "pack": entry.get("pack"),
        }
    inputs.claims = [kept[key] for key in sorted(kept)]
    inputs.count(name, "kept", len(inputs.claims))


def _read_unified(path: Path, inputs: Inputs) -> None:
    """claims.jsonl of `lastro pairs`: one entry per unified claim and platform, in place of the readings.

    Each entry carries `merged_ids` (the claim ids it absorbed) and `mentions`:
    the source and lines of every reading it absorbed, taken from the verified
    readings already read (or its own source and lines when none is there).
    """
    name = path.name
    readings: dict[str, list[dict[str, Any]]] = {}
    for entry in inputs.claims:
        readings.setdefault(entry["claim_id"], []).append(entry)
    owner: dict[str, str] = {}
    entries: list[dict[str, Any]] = []
    for number, item, problem in _lines(path):
        inputs.count(name, "lines")
        if problem:
            inputs.skip(name, number, "not_json", problem)
            continue
        if not isinstance(item, dict) or not isinstance(item.get("claim"), dict):
            inputs.skip(name, number, "invalid_entry", "a unified claim is {\"claim_id\", \"claim\": {...}, \"platforms\", \"merged_ids\", ...}")
            continue
        problems = validate(item["claim"], "claim")
        cid = item.get("claim_id")
        if not isinstance(cid, str) or not CLAIM_ID_RE.match(cid):
            problems.append("claim_id must be c- followed by 12 hex digits")
        platforms = item.get("platforms")
        if not isinstance(platforms, list) or not platforms or any(p not in PLATFORMS for p in platforms):
            problems.append(f"platforms must be a non-empty list of {', '.join(PLATFORMS)}")
        merged = item.get("merged_ids", [])
        if not isinstance(merged, list) or any(not isinstance(m, str) or not CLAIM_ID_RE.match(m) for m in merged):
            problems.append("merged_ids must be a list of claim ids")
        fix = _check_line_fix(item.get("line_fix"))
        if fix:
            problems.append(fix)
        if problems:
            inputs.skip(name, number, "invalid_record", "; ".join(problems))
            continue
        claim = item["claim"]
        source = inputs.sources.get(claim["source"])
        if source is None or source.get("excluded"):
            reason = "source_unknown" if source is None else "source_excluded"
            inputs.skip(name, number, reason, f"{claim['source']} is {'not in the inventory' if source is None else 'excluded'}")
            continue
        ids = [cid] + [m for m in merged if m != cid]
        taken = [i for i in ids if i in owner]
        if taken:
            inputs.skip(name, number, "repeated", f"{', '.join(taken)} already belongs to {owner[taken[0]]}")
            continue
        found: dict[tuple[str, int], dict[str, Any]] = {}
        for rid in ids:
            for reading in readings.get(rid, []):
                rc = reading["claim"]
                first, last = reading["line_fix"] or (rc["line_start"], rc["line_end"])
                spot = found.setdefault((rc["source"], first), {"source": rc["source"], "line_start": first, "line_end": last,
                                                                "quote": rc["quote"], "marked": False})
                spot["marked"] = spot["marked"] or rc["status"] in OUT_OF_FORCE
        if not found:
            first, last = item.get("line_fix") or (claim["line_start"], claim["line_end"])
            found[(claim["source"], first)] = {"source": claim["source"], "line_start": first, "line_end": last,
                                               "quote": claim["quote"], "marked": claim["status"] in OUT_OF_FORCE}
        mentions = [found[key] for key in sorted(found)]
        for i in ids:
            owner[i] = cid
        for m in ids[1:]:
            inputs.merged[m] = cid
        for platform in sorted(set(platforms), key=PLATFORMS.index):
            entries.append({"claim": claim, "claim_id": cid, "line_fix": item.get("line_fix"), "platform": platform,
                            "pack": None, "merged_ids": ids[1:], "mentions": mentions})
    inputs.claims = sorted(entries, key=lambda e: (e["claim_id"], PLATFORMS.index(e["platform"])))
    inputs.count(name, "kept", len({e["claim_id"] for e in entries}))
    inputs.count(name, "absorbed_ids", len(inputs.merged))


def _read_truncated(path: Path, inputs: Inputs) -> None:
    """truncated.jsonl of `lastro resolve`: a line of an agent's memory index that sums up a note."""
    name = path.name
    known = {entry["claim_id"] for entry in inputs.claims}
    for number, record, problem in _lines(path):
        inputs.count(name, "lines")
        if problem:
            inputs.skip(name, number, "not_json", problem)
            continue
        if not isinstance(record, dict) or record.get("kind") != "truncated_mention" or not isinstance(record.get("index_claim"), str):
            inputs.skip(name, number, "invalid_record", "a truncated mention is {\"kind\": \"truncated_mention\", \"index_claim\", \"note_claim\", ...}")
            continue
        index = inputs.merged.get(record["index_claim"], record["index_claim"])
        note = record.get("note_claim")
        note = inputs.merged.get(note, note) if isinstance(note, str) else None
        if index not in known:
            inputs.skip(name, number, "claim_unknown", f"{record['index_claim']} is not a claim of this load")
            continue
        inputs.truncated.append((index, note if note in known else None))
        inputs.count(name, "kept")


def _read_cards(path: Path, inputs: Inputs) -> None:
    name = path.name
    found: dict[str, dict[str, Any]] = {}
    for number, entry, problem in _lines(path):
        inputs.count(name, "lines")
        if problem:
            inputs.skip(name, number, "not_json", problem)
            continue
        if not isinstance(entry, dict) or not isinstance(entry.get("card"), dict):
            inputs.skip(name, number, "invalid_entry", "a card line is {\"card\": {...}, \"platform\", \"pack\"}")
            continue
        problems = validate(entry["card"], "card")
        if entry.get("platform") not in PLATFORMS:
            problems.append(f"platform must be one of {', '.join(PLATFORMS)}")
        if problems:
            inputs.skip(name, number, "invalid_record", "; ".join(problems))
            continue
        sid = entry["card"]["source"]
        if sid not in inputs.sources:
            inputs.skip(name, number, "source_unknown", f"{sid} is not in the inventory")
            continue
        other = found.get(sid)
        if other is None or PLATFORMS.index(entry["platform"]) <= PLATFORMS.index(other["platform"]):
            found[sid] = {"card": entry["card"], "platform": entry["platform"], "pack": entry.get("pack")}
    inputs.cards = dict(sorted(found.items()))
    inputs.count(name, "kept", len(inputs.cards))


def _read_records(path: Path, kind: str, inputs: Inputs) -> list[dict[str, Any]]:
    name = path.name
    known = {entry["claim_id"] for entry in inputs.claims} | set(inputs.merged)  # an absorbed id still names its claim
    found: dict[str, dict[str, Any]] = {}
    for number, record, problem in _lines(path):
        inputs.count(name, "lines")
        if problem:
            inputs.skip(name, number, "not_json", problem)
            continue
        problems = validate(record, kind)
        if problems:
            inputs.skip(name, number, "invalid_record", "; ".join(problems))
            continue
        unknown = [record[end] for end in ("a", "b") if record[end] not in known]
        if unknown:
            inputs.skip(name, number, "claim_unknown", f"{', '.join(unknown)} is not a verified claim")
            continue
        if record["id"] in found:
            inputs.count(name, "repeated")
        found[record["id"]] = record
    inputs.count(name, "kept", len(found))
    return [found[key] for key in sorted(found)]


def read(
    inventory: str | Path,
    boot_chain: str | Path,
    claims: str | Path,
    cards: str | Path,
    pairs: str | Path | None = None,
    resolutions: str | Path | None = None,
    unified: str | Path | None = None,
    truncated: str | Path | None = None,
) -> Inputs:
    """Read and check every input file of a load.

    With `unified` (claims.jsonl of `lastro pairs`) the load places the unified
    claims, and the verified readings only give the lines of what each absorbed.
    """
    inputs = Inputs()
    _read_inventory(Path(inventory), inputs)
    _read_chains(Path(boot_chain), inputs)
    _read_claims(Path(claims), inputs)
    if unified is not None:
        _read_unified(Path(unified), inputs)
    _read_cards(Path(cards), inputs)
    if truncated is not None:
        _read_truncated(Path(truncated), inputs)
    if pairs is not None:
        inputs.pairs = _read_records(Path(pairs), "pair", inputs)
    if resolutions is not None:
        inputs.resolutions = _read_records(Path(resolutions), "resolution", inputs)
    return inputs
