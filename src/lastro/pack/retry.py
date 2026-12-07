"""B2b: retry packs, from the verifier's retry list.

    python -m lastro audit --retry --verified VERIFY_DIR --packs PACKS --inventory inventory.jsonl --workspace workspace.yaml

`retry.json` (written by `lastro verify`) lists, per platform, the sources
whose card came back missing or invalid; `retry-parts.json`, for a split
source, which parts. A retry pack holds only those, on the same platform, in
the same layer and for the same model as the regular pack they came in first,
with that pack's measured base when it is larger than the one given now.
A part keeps the lines and headings of the first plan (taken from the
manifest), so the ledger still counts it as part n of m. Retry packs are named
`R-T2-codex-01`, numbered after the retry packs already in the folder, and are
written next to the regular packs (by default), where the next
`lastro verify` reads them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from lastro.pack.plan import (
    DEFAULT_MODELS, Item, Pack, PlanError, Settings, Tokens, build_packs, dump, group, load_table, make_budget,
    part_item, read_doc, whole_items, write_packs,
)
from lastro.pack.render import fill_header, header_values, render_file
from lastro.schema.contracts import PLATFORMS
from lastro.verify.ledger import load_manifests

RETRY_SUMMARY = "retry-summary.json"
RETRY_ID = re.compile(r"^R-(T[123])-([a-z]+)-(\d+)$")


def _read_json(path: Path, default: Any = None) -> Any:
    if not path.is_file():
        if default is not None:
            return default
        raise PlanError(f"{path}: not found (run `lastro verify` first)")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise PlanError(f"{path}: not JSON ({exc})") from exc


def build_retry(verified: str | Path, packs_dir: str | Path, records: list[dict[str, Any]], base_dir: Path,
                context: dict[str, str], settings: Settings, counter: Tokens | None = None,
                table: dict[str, Any] | None = None) -> tuple[list[Pack], dict[str, Any]]:
    """The retry packs for what the verifier found missing, and a summary. Nothing is written."""
    counter = counter or Tokens()
    table = table or load_table()
    verified = Path(verified)
    wanted: dict[str, list[str]] = _read_json(verified / "retry.json")
    parts_wanted: dict[str, dict[str, list[int]]] = _read_json(verified / "retry-parts.json", default={})
    manifests = load_manifests(packs_dir)
    by_id = {record["id"]: record for record in records}
    taken: dict[tuple[str, str], int] = {}
    for manifest in manifests:
        match = RETRY_ID.match(manifest["id"])
        if match:
            key = (match.group(1), match.group(2))
            taken[key] = max(taken.get(key, 0), int(match.group(3)))

    skipped: list[dict[str, str]] = []
    queued: dict[tuple[str, str], list[tuple[tuple[str, int], Item, str, int]]] = {}
    for platform in PLATFORMS:
        for sid in wanted.get(platform, []):
            holders = [m for m in manifests if m["platform"] == platform and not m["retry"] and sid in m["sources"]]
            record = by_id.get(sid)
            if not holders or record is None:
                skipped.append({"source": sid, "platform": platform, "reason": "in no regular pack of this platform" if record else "not in the inventory"})
                continue
            doc = read_doc(record, base_dir)
            if isinstance(doc, str):
                skipped.append({"source": sid, "platform": platform, "reason": f"{doc} since the inventory"})
                continue
            only = parts_wanted.get(platform, {}).get(sid)
            for manifest in sorted(holders, key=lambda m: m["id"]):
                part = manifest.get("parts", {}).get(sid)
                if part is None:
                    item = whole_items([doc], counter)[sid]
                else:
                    if only is not None and part[0] not in only:
                        continue
                    entry = next((f for f in manifest.get("files", []) if f.get("source") == sid and f.get("part") == part), None)
                    if entry is None:
                        skipped.append({"source": sid, "platform": platform, "reason": f"{manifest['id']} does not give the lines of part {part[0]}"})
                        continue
                    first, last = entry["lines"]
                    item = part_item(doc, first - 1, last, (part[0], part[1]), tuple(entry.get("context", [])))
                    item = Item(item.file, counter.count(render_file(item.file)), item.first, item.last)
                model = manifest.get("model") or DEFAULT_MODELS[platform]
                base = max(settings.base[platform], int(manifest.get("base_tokens") or 0))
                order = (manifest["id"], manifest["sources"].index(sid))
                queued.setdefault((manifest["layer"], platform), []).append((order, item, model, base))

    packs: list[Pack] = []
    for (layer, platform), entries in sorted(queued.items()):
        entries.sort(key=lambda e: e[0])
        model = entries[0][2]
        header = counter.count(fill_header(header_values(f"R-{layer}-{platform}-999", layer, context)))
        budget = make_budget(table, platform, layer, model, max(e[3] for e in entries), header)
        items = [e[1] for e in entries]
        packs.extend(build_packs(group(items, budget.cap), budget, context, counter, prefix="R-",
                                 start=taken.get((layer, platform), 0) + 1, retry=True))
    summary = {
        "version": 1,
        "verified": verified.as_posix(),
        "packs": [{"id": p.id, "platform": p.platform, "layer": p.layer, "sources": len(p.items),
                   "content_tokens": p.content_tokens, "total_tokens": p.total_tokens, "limit": p.budget.limit} for p in packs],
        "sources": {platform: sum(len(p.items) for p in packs if p.platform == platform) for platform in PLATFORMS if any(p.platform == platform for p in packs)},
        "skipped": skipped,
    }
    return packs, summary


def write_retry(out: str | Path, packs: list[Pack], summary: dict[str, Any]) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    write_packs(out, packs)
    (out / RETRY_SUMMARY).write_bytes(dump(summary))
