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
Other keys are allowed and ignored.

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
    return problems


def load_manifests(folder: str | Path) -> list[dict[str, Any]]:
    """Every pack manifest under a folder, sorted by id. A wrong manifest stops the run."""
    folder = Path(folder)
    if not folder.is_dir():
        raise VerifyError(f"{folder}: the packs folder does not exist")
    manifests, ids = [], set()
    for path in sorted(folder.rglob("*.json")):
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
            rows.append({
                **base,
                "pack": ";".join(m["id"] for m in regular),
                "platform": platform,
                "status": _status(sid, regular, retries, results),
                "claims": claim_counts.get((sid, platform), 0),
                "retry_pack": ";".join(m["id"] for m in retries),
            })
    return rows


def retry_list(rows: list[dict[str, Any]], manifests: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Per platform that has packs: the sources that came back missing or invalid."""
    out: dict[str, list[str]] = {p: [] for p in PLATFORMS if any(m["platform"] == p for m in manifests)}
    for row in rows:
        if row["status"] in RETRY_STATUSES:
            out[row["platform"]].append(row["source_id"])
    return {platform: sorted(set(ids)) for platform, ids in out.items()}


def write_ledger(rows: list[dict[str, Any]], path: str | Path) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(LEDGER_COLUMNS), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
