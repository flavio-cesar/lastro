"""A whole round, checked: what `lastro verify` runs.

Reads the inventory, the pack manifests (format in `ledger.py`) and the reader
outputs (one folder of out-NNN.jsonl batch files per pack, or one file: see
`outputs.py`), checks every claim against its source file, and writes to one
folder:

    verified-claims.jsonl  per claim that passed:
                           {"claim": {...}, "claim_id": "c-...", "line_fix": [a, b] | null,
                            "platform": "...", "pack": "..."}
    rejected.jsonl         every refused line or claim: platform, pack, file, line, reason,
                           detail, and the record (or the raw text when it did not parse)
    cards.jsonl            per valid card: {"card": {...}, "platform": "...", "pack": "..."}
    ledger.csv             the reading ledger
    retry.json             per platform, the sources to read again
    retry-parts.json       per platform, per split source in retry.json, the parts to read again
    marks-uncovered.json   decision marks with no verified claim in their section (needs profiles)
    verify-summary.json    counts per platform and per pack

Reject reasons, besides those of `outputs.py`: `source_not_in_pack` (a record
about a file the pack does not hold), `source_unknown`, `source_missing` and
`source_changed` (the file is gone or its sha256 differs from the inventory:
the claim cannot be checked, and the run goes on), `invented` (the quote is not
in the file, see `quotes.py`).

`claim_id` is computed on the quote as matched, without pack line numbers: use
the field, do not recompute it from the raw quote. A claim (same claim_id) or a
card (same source) repeated in one pack, in one batch file or across two (a
resumed reader writes it again), is kept once, the last one, and counted in
`duplicates`. Per pack the summary also gives `batch_done` (how many came),
`output_files` (how many were read) and `missing_batch_files`.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from lastro.schema.contracts import PLATFORMS, claim_id
from lastro.schema.profile import Profile
from lastro.verify import VerifyError
from lastro.verify.ledger import PackResult, build_ledger, load_inventory, load_manifests, retry_list, retry_parts, write_ledger
from lastro.verify.marks import load_profiles, mark_sets, uncovered
from lastro.verify.outputs import OutputFiles, candidate_paths, locate_output, read_output
from lastro.verify.quotes import SourceText, check_quote

COUNTS = (
    "lines", "valid", "invalid", "claims", "quotes_ok", "invented", "markdown_relaxed", "line_mismatch",
    "source_problems", "duplicates", "cards", "batch_done", "output_files",
)


class Sources:
    """Source files, read once each and checked against the sha256 of the inventory."""

    def __init__(self, inventory: list[dict[str, Any]], base: Path) -> None:
        self.by_id = {record["id"]: record for record in inventory}
        self.base = base
        self.cache: dict[str, SourceText | tuple[str, str]] = {}

    def get(self, sid: str) -> SourceText | tuple[str, str]:
        """The prepared text, or (reason, detail) when the file cannot be checked."""
        if sid not in self.cache:
            self.cache[sid] = self._load(sid)
        return self.cache[sid]

    def _load(self, sid: str) -> SourceText | tuple[str, str]:
        record = self.by_id.get(sid)
        if record is None:
            return ("source_unknown", f"{sid} is not in the inventory")
        path = Path(record["path"])
        if not path.is_absolute():
            path = self.base / path
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return ("source_missing", f"{record['path']} is not there any more")
        except OSError as exc:
            return ("source_missing", f"{record['path']} cannot be read: {exc.strerror or exc}")
        if hashlib.sha256(data).hexdigest() != record["sha256"]:
            return ("source_changed", f"{record['path']} changed after the inventory (its sha256 differs)")
        return SourceText(data.decode("utf-8-sig", errors="replace"))


def _pct(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 2) if whole else None


def _write_jsonl(path: Path, items: list[dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def _check_pack(
    manifest: dict[str, Any], output: OutputFiles, sources: Sources, stats: dict[str, Any],
    verified: list[dict[str, Any]], rejected: list[dict[str, Any]], cards_out: list[dict[str, Any]],
) -> tuple[PackResult, list[tuple[str, tuple[int, int]]]]:
    """One pack's output: fills the lists and the stats, returns what the ledger and the marks need."""
    read = read_output(output.files, manifest["id"])
    where = {"platform": manifest["platform"], "pack": manifest["id"]}
    in_pack = set(manifest["sources"])
    foreign = 0

    def refuse(name: str, number: int, reason: str, detail: str, record: dict[str, Any]) -> None:
        rejected.append({**where, "file": name, "line": number, "reason": reason, "detail": detail, "record": record})

    for item in read.invalid:
        body = {"record": item["record"]} if "record" in item else {"text": item["text"]}
        rejected.append({**where, "file": item["file"], "line": item["line"], "reason": item["reason"], "detail": item["detail"], **body})

    kept: dict[str, tuple[dict[str, Any], tuple[int, int]]] = {}
    for name, number, claim in read.claims:
        if claim["source"] not in in_pack:
            refuse(name, number, "source_not_in_pack", f"{claim['source']} is not a source of pack {manifest['id']}", claim)
            foreign += 1
            continue
        stats["claims"] += 1
        text = sources.get(claim["source"])
        if not isinstance(text, SourceText):
            refuse(name, number, text[0], text[1], claim)
            stats["source_problems"] += 1
            continue
        check = check_quote(claim, text)
        if not check.ok:
            refuse(name, number, "invented", check.reason or "the quote is not in the source", claim)
            stats["invented"] += 1
            continue
        stats["quotes_ok"] += 1
        if check.markdown_relaxed:
            stats["markdown_relaxed"] += 1
        if check.line_fix:
            stats["line_mismatch"] += 1
        cid = claim_id(claim["source"], check.quote or claim["quote"])
        if cid in kept:
            stats["duplicates"] += 1
        fix = list(check.line_fix) if check.line_fix else None
        entry = {"claim": claim, "claim_id": cid, "line_fix": fix, "markdown_relaxed": check.markdown_relaxed, **where}
        kept[cid] = (entry, check.lines or (claim["line_start"], claim["line_end"]))

    cards: dict[str, dict[str, Any]] = {}
    for name, number, card in read.cards:
        if card["source"] not in in_pack:
            refuse(name, number, "source_not_in_pack", f"{card['source']} is not a source of pack {manifest['id']}", card)
            foreign += 1
            continue
        if card["source"] in cards:
            stats["duplicates"] += 1
        cards[card["source"]] = card
    for name, number, batch in read.batches:
        outside = [s for s in batch["sources"] if s not in in_pack]
        if outside:
            refuse(name, number, "source_not_in_pack", f"{', '.join(outside)} not in pack {manifest['id']}", batch)
            foreign += 1

    verified.extend(entry for entry, _ in kept.values())
    cards_out.extend({"card": card, **where} for card in cards.values())
    stats["lines"] = read.lines
    stats["batch_done"] = len(read.batches)
    stats["output_files"] = len(output.files)
    stats["missing_batch_files"] = list(output.missing_batch_files)
    stats["valid"] = read.valid - foreign
    stats["invalid"] = len(read.invalid) + foreign
    stats["cards"] = len(cards)
    stats["cards_missing"] = len(in_pack - set(cards))
    stats["invented_pct"] = _pct(stats["invented"], stats["quotes_ok"] + stats["invented"])
    # The rate under the plan's first rule (only whitespace and quote marks ignored), kept visible.
    stats["invented_strict_pct"] = _pct(stats["invented"] + stats["markdown_relaxed"], stats["quotes_ok"] + stats["invented"])
    invalid_cards = {i["source"] for i in read.invalid if i["kind"] == "card" and i["source"]} - set(cards)
    found = [(entry["claim"]["source"], lines) for entry, lines in kept.values()]
    return PackResult(carded=set(cards), invalid_cards=invalid_cards), found


def _marks(
    inventory: list[dict[str, Any]], profiles: dict[str, Profile], sources: Sources,
    read_sources: set[str], found_lines: dict[str, list[tuple[int, int]]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    by_notebook, union = mark_sets(profiles)
    marks: list[dict[str, Any]] = []
    scanned, not_read, without_profile, unreadable = 0, 0, 0, []
    for record in inventory:
        if record.get("excluded") or record.get("duplicate_of"):
            continue
        profile = profiles.get(record["notebook"])
        if profile and (profile.is_excluded(record["relpath"]) or profile.is_catalog_only(record["relpath"])):
            continue
        if record["id"] not in read_sources:
            not_read += 1
            continue
        text = sources.get(record["id"])
        if not isinstance(text, SourceText):
            unreadable.append(record["id"])
            continue
        if profile is None:
            without_profile += 1
        scanned += 1
        markset = by_notebook.get(record["notebook"], union)
        marks.extend(uncovered(record, text.lines, markset, found_lines.get(record["id"], [])))
    summary = {
        "uncovered": len(marks), "files_with_uncovered": len({m["source"] for m in marks}),
        "files_scanned": scanned, "files_not_read_yet": not_read,
        "files_without_profile": without_profile, "files_unreadable": sorted(unreadable),
    }
    return marks, summary


def verify(
    inventory_path: str | Path,
    packs_dir: str | Path,
    outputs_dir: str | Path,
    out_dir: str | Path,
    profile_paths: list[str | Path] | None = None,
) -> dict[str, Any]:
    """Check a round and write its files to `out_dir`. Returns the summary."""
    inventory_path = Path(inventory_path)
    inventory = load_inventory(inventory_path)
    manifests = load_manifests(packs_dir)
    outputs_dir = Path(outputs_dir)
    if not outputs_dir.is_dir():
        raise VerifyError(f"{outputs_dir}: the outputs folder does not exist")
    profiles = load_profiles(list(profile_paths)) if profile_paths else None
    sources = Sources(inventory, inventory_path.parent)

    warnings: list[str] = []
    for manifest in manifests:
        for sid in manifest["sources"]:
            record = sources.by_id.get(sid)
            if record is None:
                warnings.append(f"pack {manifest['id']}: source {sid} is not in the inventory")
            elif record.get("excluded"):
                warnings.append(f"pack {manifest['id']}: source {sid} is excluded ({record['excluded']}) and should not be in any pack")

    verified: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    cards_out: list[dict[str, Any]] = []
    results: dict[str, PackResult | None] = {}
    packs: dict[str, dict[str, Any]] = {}
    claim_sets: dict[tuple[str, str], set[str]] = {}
    found_lines: dict[str, list[tuple[int, int]]] = {}
    read_sources: set[str] = set()
    known_outputs: set[Path] = set()

    for manifest in manifests:
        output, notes = locate_output(outputs_dir, manifest["platform"], manifest["id"])
        warnings += notes
        known_outputs |= candidate_paths(outputs_dir, manifest["platform"], manifest["id"])
        stats: dict[str, Any] = {
            "platform": manifest["platform"], "layer": manifest["layer"], "retry": manifest["retry"],
            "sources": len(manifest["sources"]), "output": str(output.location) if output else None,
            **{name: 0 for name in COUNTS}, "missing_batch_files": [], "invented_pct": None, "cards_missing": None,
        }
        packs[manifest["id"]] = stats
        if output is None:
            results[manifest["id"]] = None
            continue
        if output.missing_batch_files:
            warnings.append(f"pack {manifest['id']}: batch files missing: {', '.join(output.missing_batch_files)}")
        read_sources.update(manifest["sources"])
        first = len(verified)
        results[manifest["id"]], found = _check_pack(manifest, output, sources, stats, verified, rejected, cards_out)
        for entry in verified[first:]:
            claim_sets.setdefault((entry["claim"]["source"], manifest["platform"]), set()).add(entry["claim_id"])
        for sid, lines in found:
            found_lines.setdefault(sid, []).append(lines)

    for path in sorted(outputs_dir.rglob("*.jsonl")):
        if path.resolve() not in known_outputs:
            warnings.append(f"output {path} belongs to no pack manifest")

    rows = build_ledger(inventory, manifests, results, {key: len(ids) for key, ids in claim_sets.items()})
    retry = retry_list(rows, manifests)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    marks_file = out / "marks-uncovered.json"
    if profiles is None:
        marks_summary: dict[str, Any] = {"skipped": "no --profiles given: decision marks were not checked"}
        warnings.append(marks_summary["skipped"])
        marks_file.unlink(missing_ok=True)  # never leave an older run's list next to this run's files
    else:
        marks, marks_summary = _marks(inventory, profiles, sources, read_sources, found_lines)
        _write_json(marks_file, marks)

    platforms: dict[str, dict[str, Any]] = {}
    for platform in PLATFORMS:
        mine = [s for s in packs.values() if s["platform"] == platform]
        if not mine:
            continue
        total = {name: sum(s[name] for s in mine) for name in COUNTS}
        total["packs"] = len(mine)
        total["packs_pending"] = sum(1 for s in mine if s["output"] is None)
        total["cards_missing"] = sum(s["cards_missing"] or 0 for s in mine)
        total["missing_batch_files"] = sum(len(s["missing_batch_files"]) for s in mine)
        total["invented_pct"] = _pct(total["invented"], total["quotes_ok"] + total["invented"])
        total["invented_strict_pct"] = _pct(total["invented"] + total["markdown_relaxed"], total["quotes_ok"] + total["invented"])
        platforms[platform] = total
    problems: dict[str, list[str]] = {}
    for sid, value in sources.cache.items():
        if not isinstance(value, SourceText):
            problems.setdefault(value[0], []).append(sid)

    summary = {
        "sources": len(inventory),
        "packs": len(manifests),
        "platforms": platforms,
        "by_pack": packs,
        "ledger": dict(sorted(Counter(row["status"] for row in rows).items())),
        "retry": {platform: len(ids) for platform, ids in retry.items()},
        "source_problems": {reason: sorted(ids) for reason, ids in sorted(problems.items())},
        "marks": marks_summary,
        "warnings": warnings,
    }
    _write_jsonl(out / "verified-claims.jsonl", verified)
    _write_jsonl(out / "rejected.jsonl", rejected)
    _write_jsonl(out / "cards.jsonl", cards_out)
    write_ledger(rows, out / "ledger.csv")
    _write_json(out / "retry.json", retry)
    _write_json(out / "retry-parts.json", retry_parts(rows))
    _write_json(out / "verify-summary.json", summary)
    return summary
