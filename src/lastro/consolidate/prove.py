"""The coverage proof: three accounts that must close. The command fails when one does not.

    1. notes at the origin = rows of the ledger (the same paths, each once)
    2. every row has its destination node, or is `archived` with its text kept
       (a frozen copy whose bytes have the row's sha256)
    3. every sentence of every origin note appears, word for word
       (`contracts.normalize_text`), in the text kept for it

It reads what the run wrote (`cobertura.csv`, `plano.jsonl`, the frozen copies)
and walks the memory folders again, read-only, for the origin. After `--load`
the kept texts are read back from the vaults instead of the plan, so the proof
is about what the vaults hold.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from lastro.consolidate.freeze import frozen_index
from lastro.consolidate.notes import collect, decode, sentences
from lastro.consolidate.reconcile import CONSOLIDATE_MARK
from lastro.graphload.vault import open_read
from lastro.schema.contracts import COVERAGE_COLUMNS, COVERAGE_SITUATIONS, normalize_text
from lastro.schema.profile import Workspace

LEDGER = "cobertura.csv"
PLAN = "plano.jsonl"
PROOF = "prova.json"
KEPT = 50  # failures listed one by one; beyond this only counted

TEXTS_QUERY = "MATCH (m:Memory) WHERE m.extracted_by = $mark RETURN m.name AS name, m.original_text AS text"


def read_ledger(out: Path) -> list[dict[str, str]]:
    with open(out / LEDGER, encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != COVERAGE_COLUMNS:
            raise ValueError(f"{out / LEDGER}: the columns must be {', '.join(COVERAGE_COLUMNS)}")
        return list(reader)


def read_plan(out: Path) -> tuple[dict[str, dict[str, Any]], dict[tuple[str, str], dict[str, Any]], set[tuple[str, str]]]:
    """(note entries by path, planned nodes by (vault, ref), (vault, ref) of nodes already in a vault)."""
    notes: dict[str, dict[str, Any]] = {}
    nodes: dict[tuple[str, str], dict[str, Any]] = {}
    existing: set[tuple[str, str]] = set()
    with open(out / PLAN, encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            item = json.loads(line)
            if item["kind"] == "note":
                notes[item["path"]] = item
            elif item["kind"] == "node":
                nodes[(item["vault"], f"{item['label']}/{item['name']}")] = item["props"]
            elif item["kind"] == "existing":
                existing.add((item["vault"], item["ref"]))
    return notes, nodes, existing


def read_vault_texts(vaults: dict[str, Path]) -> dict[str, dict[str, str]]:
    """The original texts the vaults hold, by vault and Memory name (only nodes this step wrote)."""
    texts: dict[str, dict[str, str]] = {}
    for name, path in sorted(vaults.items()):
        with open_read(path) as session:
            rows = session.read(TEXTS_QUERY, {"mark": CONSOLIDATE_MARK})
        texts[name] = {row["name"]: row["text"] for row in rows if isinstance(row.get("text"), str)}
    return texts


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check(out: Path, ws: Workspace, vault_texts: dict[str, dict[str, str]] | None = None) -> dict[str, Any]:
    """Run the three accounts on what is in `out`. Writes prova.json and returns it."""
    rows = read_ledger(out)
    planned_notes, nodes, existing = read_plan(out)
    frozen = frozen_index(out)
    origin, _ = collect(ws)
    by_path = {note.ref: note for note in origin}

    # 1. notes at the origin = rows
    paths = [row["path"] for row in rows]
    repeated = sorted({p for p in paths if paths.count(p) > 1})
    missing = sorted(set(by_path) - set(paths))
    extra = sorted(set(paths) - set(by_path))
    one = {
        "ok": len(origin) == len(rows) and not missing and not extra and not repeated,
        "origin": len(origin), "rows": len(rows), "missing": missing[:KEPT], "extra": extra[:KEPT], "repeated": repeated[:KEPT],
    }

    # 2. a destination, or archived with the text kept; and 3. every sentence kept
    two_fail: list[dict[str, str]] = []
    three_missing: list[dict[str, str]] = []
    changed: list[str] = []
    with_node = archived = sentences_total = 0
    for row in rows:
        path = row["path"]
        kept: list[tuple[str, str | None]] = []  # (where, text) of every place the note's text is kept
        if row["situation"] not in COVERAGE_SITUATIONS:
            two_fail.append({"path": path, "why": f"situation {row['situation']!r} is not one of {', '.join(COVERAGE_SITUATIONS)}"})
        elif row["situation"] == "archived":
            copy = row["target_ref"] or frozen.get(row["sha256"], "")
            data = None
            if copy:
                try:
                    data = (out / copy).read_bytes()
                except OSError:
                    data = None
            if data is None or _sha(data) != row["sha256"]:
                two_fail.append({"path": path, "why": "archived, but no frozen copy with its bytes (run with --freeze)"})
            else:
                archived += 1
                kept.append((copy, decode(data)))
        else:
            entry = planned_notes.get(path)
            node = row["node"]
            if not node or entry is None:
                two_fail.append({"path": path, "why": "no destination node"})
            else:
                vaults = entry.get("node_vaults") or []
                present = any((v, node) in nodes or (v, node) in existing for v in vaults)
                if not present:
                    two_fail.append({"path": path, "why": f"{node} is in no vault's plan"})
                text_ref = entry.get("text_node") or ""
                text_vaults = entry.get("text_vaults") or []
                lost = False
                for vault in text_vaults:
                    if vault_texts is not None:
                        text = vault_texts.get(vault, {}).get(text_ref.split("/", 1)[-1])
                    else:
                        text = (nodes.get((vault, text_ref)) or {}).get("original_text")
                    if not isinstance(text, str):
                        lost = True
                    kept.append((f"{vault}:{text_ref}", text if isinstance(text, str) else None))
                if not text_vaults or lost:
                    two_fail.append({"path": path, "why": f"the original text ({text_ref or 'none'}) is not kept in every vault"})
                elif present:
                    with_node += 1
        note = by_path.get(path)
        if note is None:
            continue
        if note.sha256 != row["sha256"]:
            changed.append(path)
            continue
        wanted = sentences(note.text)
        sentences_total += len(wanted)
        if not kept:
            three_missing.append({"path": path, "where": "", "sentence": wanted[0] if wanted else "(no text kept)"})
        for where, text in kept:
            haystack = normalize_text(text) if text is not None else ""
            for sentence in wanted:
                if sentence not in haystack:
                    three_missing.append({"path": path, "where": where, "sentence": sentence[:200]})
                    break
    two = {"ok": not two_fail, "rows": len(rows), "with_node": with_node, "archived_with_text": archived,
           "failures": len(two_fail), "failed": two_fail[:KEPT]}
    three = {"ok": not three_missing and not changed, "notes": len(rows), "sentences": sentences_total,
             "failures": len(three_missing), "missing": three_missing[:KEPT], "changed_since_ledger": changed[:KEPT]}
    proof = {"version": 1, "ok": one["ok"] and two["ok"] and three["ok"], "read_back_from_vaults": vault_texts is not None,
             "notes_equal_rows": one, "every_row_has_destination": two, "every_sentence_kept": three}
    (out / PROOF).write_text(json.dumps(proof, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return proof
