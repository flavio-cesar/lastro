"""The reading ledger: every file of the inventory, and what became of it.

Inputs
------
The inventory: JSON Lines of `source` records (`contracts.SOURCE_SPEC`). A
relative `path` is read from the folder that holds the inventory file.

Pack manifests: one JSON file per pack, `<id>.json`, anywhere under the packs
folder. Every `*.json` file there must be a manifest:

    {"id": "T1-claude-01", "platform": "claude", "layer": "T1",
     "sources": ["s-0123456789ab", "s-ba9876543210"], "retry": false}

- `id`: the pack name (letters, digits, `.`, `_`, `-`). The reader writes one
  file per batch, `<outputs>/<platform>/<id>/out-001.jsonl`, `out-002.jsonl`,
  ... (or the older single file `<outputs>/<platform>/<id>.jsonl`; see
  `outputs.py`), and every record in it carries this id as `pack`.
- `platform`: claude, codex or antigravity. `layer`: T1, T2 or T3.
- `sources`: the source ids in the pack, each once, in the order of the pack.
- `retry` (optional, default false): a retry pack, built from `retry.json`. It
  reads again sources that came back missing or invalid from a regular pack of
  the same platform.
- `parts` (optional): `{"s-...": [n, m]}` for a source of the pack that is part
  n of a file split in m parts (m >= 2). A pack holds at most one part of a file.
  A split file is `carded` on a platform when each of its m parts has a card
  (from the pack holding it, or from a retry pack holding it); otherwise its row
  carries `parts_missing`, the parts that came back missing or invalid, and
  `retry-parts.json` lists them per platform and source.
Other keys are allowed and ignored. A file named `*-summary.json` (the
planner's `plan-summary.json`) is not a manifest and is skipped.

Statuses
--------
Every source of the inventory gets one row per platform it was packed for:

    carded    a valid card came back (from every regular pack holding it, or from a retry pack)
    missing   the output is there and holds no card for it
    invalid   the only card for it was refused
    pending   its pack has no output yet; or it is in no pack at all
    retry     it waits in a retry pack that has no output yet
    excluded  the inventory excludes it, and no pack holds it
    duplicate the inventory marks it as a copy of another source, and no pack holds it

A card repeated by a resumed reader counts once. `retry.json` lists, per
platform, the sources that are missing or invalid.
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lastro.schema.contracts import LAYERS, LEDGER_COLUMNS, PLATFORMS, validate
from lastro.verify import VerifyError

PACK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
RETRY_STATUSES = ("missing", "invalid")


def load_inventory(path: str | Path) -> list[dict[str, Any]]:
    """The `source` records of an inventory file. A broken line stops the run: the ledger would miss a file."""
    path = Path(path)
    records, seen = [], set()
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError as exc:
            raise VerifyError(f"{path}, line {number}: not JSON ({exc})") from exc
        problems = validate(record, "source")
        if problems:
            raise VerifyError(f"{path}, line {number}: not a source record: {'; '.join(problems)}")
        if record["id"] in seen:
            raise VerifyError(f"{path}, line {number}: source id {record['id']} repeats")
        seen.add(record["id"])
        records.append(record)
    return records


def _manifest_problems(data: Any) -> list[str]:
    if not isinstance(data, dict):
        return ["the file does not hold a JSON object"]
    problems = []
    if not isinstance(data.get("id"), str) or not PACK_ID_RE.match(data["id"]):
        problems.append("id must be a pack name (letters, digits, '.', '_', '-')")
    if data.get("platform") not in PLATFORMS:
        problems.append(f"platform must be one of {', '.join(PLATFORMS)}")
    if data.get("layer") not in LAYERS:
        problems.append(f"layer must be one of {', '.join(LAYERS)}")
    sources = data.get("sources")
    if not isinstance(sources, list) or not sources or not all(isinstance(s, str) and s.strip() for s in sources):
        problems.append("sources must be a non-empty list of source ids")
    elif len(set(sources)) != len(sources):
        problems.append("a source id repeats in sources")
    if not isinstance(data.get("retry", False), bool):
        problems.append("retry must be true or false")
    parts = data.get("parts", {})
    if not isinstance(parts, dict) or not all(
        isinstance(sources, list) and sid in sources and isinstance(p, list) and len(p) == 2
        and all(isinstance(x, int) and not isinstance(x, bool) for x in p) and 1 <= p[0] <= p[1] and p[1] >= 2
        for sid, p in parts.items()
    ):
        problems.append("parts must map sources of the pack to [part, of], with 1 <= part <= of and of >= 2")
    return problems


def load_manifests(folder: str | Path) -> list[dict[str, Any]]:
    """Every pack manifest under a folder, sorted by id. A wrong manifest stops the run."""
    folder = Path(folder)
    if not folder.is_dir():
        raise VerifyError(f"{folder}: the packs folder does not exist")
    manifests, ids = [], set()
    for path in sorted(folder.rglob("*.json")):
        if path.name.endswith("-summary.json"):
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            raise VerifyError(f"{path}: not JSON ({exc})") from exc
        problems = _manifest_problems(data)
        if problems:
            raise VerifyError(f"{path}: not a pack manifest: {'; '.join(problems)}")
        if data["id"] in ids:
            raise VerifyError(f"{path}: pack id {data['id']} repeats")
        ids.add(data["id"])
        manifests.append({**data, "retry": data.get("retry", False), "_file": str(path)})
    return sorted(manifests, key=lambda m: m["id"])


@dataclass
class PackResult:
    """What one pack's output says about its sources (None in the ledger's map: no output yet)."""

    carded: set[str] = field(default_factory=set)
    invalid_cards: set[str] = field(default_factory=set)


def _pack_status(source: str, manifest: dict[str, Any], results: dict[str, PackResult | None]) -> str:
    result = results.get(manifest["id"])
    if result is None:
        return "pending"
    if source in result.carded:
        return "carded"
    return "invalid" if source in result.invalid_cards else "missing"


def _status(source: str, regular: list[dict[str, Any]], retries: list[dict[str, Any]], results: dict[str, PackResult | None]) -> str:
    first = [_pack_status(source, m, results) for m in regular]
    again = [_pack_status(source, m, results) for m in retries]
    if first and all(s == "carded" for s in first):
        return "carded"
    if again:
        if "carded" in again:
            return "carded"
        return "retry" if "pending" in again else again[-1]
    if "pending" in first:
        return "pending"
    return "invalid" if "invalid" in first else "missing"


def _split_status(source: str, regular: list[dict[str, Any]], retries: list[dict[str, Any]], results: dict[str, PackResult | None]) -> tuple[str, list[int]]:
    """A split file: the status of each part (a pack without `parts` for it holds them all), then of the file."""
    count = max(m["parts"][source][1] for m in regular + retries if source in m.get("parts", {}))

    def holds(manifest: dict[str, Any], n: int) -> bool:
        part = manifest.get("parts", {}).get(source)
        return part is None or part[0] == n

    statuses = {}
    for n in range(1, count + 1):
        first = [m for m in regular if holds(m, n)]
        again = [m for m in retries if holds(m, n)]
        statuses[n] = _status(source, first, again, results) if first or again else "pending"
    failed = [n for n, s in statuses.items() if s in RETRY_STATUSES]
    if failed:
        return ("invalid" if any(statuses[n] == "invalid" for n in failed) else "missing"), failed
    values = set(statuses.values())
    return ("carded" if values == {"carded"} else "retry" if "retry" in values else "pending"), []


def build_ledger(
    inventory: list[dict[str, Any]],
    manifests: list[dict[str, Any]],
    results: dict[str, PackResult | None],
    claim_counts: dict[tuple[str, str], int],
) -> list[dict[str, Any]]:
    """One row per source and platform it was packed for; one row for a source in no pack."""
    packed: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for manifest in manifests:
        for source in manifest["sources"]:
            packed.setdefault(source, {}).setdefault(manifest["platform"], []).append(manifest)
    rows = []
    for record in inventory:
        sid = record["id"]
        base = {"source_id": sid, "path": record["path"], "sha256": record["sha256"], "layer": record["layer"]}
        platforms = packed.get(sid, {})
        if not platforms:
            status = "excluded" if record.get("excluded") else "duplicate" if record.get("duplicate_of") else "pending"
            rows.append({**base, "pack": "", "platform": "", "status": status, "claims": 0, "retry_pack": ""})
            continue
        for platform in PLATFORMS:
            packs = platforms.get(platform)
            if not packs:
                continue
            regular = [m for m in packs if not m["retry"]]
            retries = [m for m in packs if m["retry"]]
            split = any(sid in m.get("parts", {}) for m in packs)
            status, parts_missing = _split_status(sid, regular, retries, results) if split else (_status(sid, regular, retries, results), [])
            row = {
                **base,
                "pack": ";".join(m["id"] for m in regular),
                "platform": platform,
                "status": status,
                "claims": claim_counts.get((sid, platform), 0),
                "retry_pack": ";".join(m["id"] for m in retries),
            }
            if split:
                row["parts_missing"] = parts_missing
            rows.append(row)
    return rows


def retry_list(rows: list[dict[str, Any]], manifests: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Per platform that has packs: the sources that came back missing or invalid."""
    out: dict[str, list[str]] = {p: [] for p in PLATFORMS if any(m["platform"] == p for m in manifests)}
    for row in rows:
        if row["status"] in RETRY_STATUSES:
            out[row["platform"]].append(row["source_id"])
    return {platform: sorted(set(ids)) for platform, ids in out.items()}


def retry_parts(rows: list[dict[str, Any]]) -> dict[str, dict[str, list[int]]]:
    """Per platform, per split source in the retry list: the parts to read again."""
    out: dict[str, dict[str, list[int]]] = {}
    for row in rows:
        if row["status"] in RETRY_STATUSES and row.get("parts_missing"):
            out.setdefault(row["platform"], {})[row["source_id"]] = list(row["parts_missing"])
    return {platform: dict(sorted(items.items())) for platform, items in sorted(out.items())}


def write_ledger(rows: list[dict[str, Any]], path: str | Path) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(LEDGER_COLUMNS), lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
