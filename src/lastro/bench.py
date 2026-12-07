"""`lastro bench`: measure any reader model on the invented notebook, against a frozen gold.

    lastro bench --outputs DIR [--pairs pairs.jsonl] [--json]

The gold lives in `examples/notebook-demo/bench/`: every claim a careful
reader should write for the notebook (`gold-claims.jsonl`) and labelled pairs
of those claims (`gold-pairs.jsonl`). `manifest.json` freezes both, and the
notebook they were written for, by sha256: a bench whose files moved is
refused, so every number printed was measured against the same gold.

Give your model the packs of `examples/notebook-demo/packs/` (each `.txt`
holds its own instructions) and put its batch files in `DIR/claude/<pack>/`
or `DIR/<pack>/`: the folder name is the plan's slot, any model can fill it.
The bench copies the notebook to a temporary folder, runs `lastro verify` on
the outputs (the quote checker) and `lastro pairs` on what passed, and
measures:

    coverage      gold claims a verified claim covers: its quote holds the gold quote, or the
                  other way round, in the same file. Strict counts one gold claim per reader
                  claim (a maximum matching); merged also counts the claims a reader joined
    invented      quotes the checker threw away, out of every quote written
    category,     over the strict matches: the same category, the same status (date shown too)
    status
    pairs         gold pairs that reached the judge as a candidate; with --pairs (the pair
                  records `lastro judge` wrote for this reading), the verdict of each gold pair,
                  per verdict, and the conflicts found: gold `supersedes` or `conflicts` pairs
                  the judge also called a replacement or a conflict

and says whether the reading passes the floor of the plan (section 2.4):
coverage 85%, invented at most 2%, category and status 90%, conflicts found
85% (measured only with --pairs). The exit code is 0 when it passes.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from lastro import example

GOLD_CLAIMS = "gold-claims.jsonl"
GOLD_PAIRS = "gold-pairs.jsonl"
MANIFEST = "manifest.json"
FLOORS = {"coverage": 0.85, "invented": 0.02, "category": 0.90, "status": 0.90, "conflicts_found": 0.85}
CONFLICT_VERDICTS = ("supersedes", "conflicts")
LEVEL_RANK = {"cheap": 0, "medium": 1, "person": 2}

_NUMBER_AT_START = re.compile(r"(?m)^[ \t]*\d{1,6}\| ?")
_NUMBER_INSIDE = re.compile(r"(?<=\s)\d{4,6}\| ?")


class BenchError(RuntimeError):
    """The bench cannot run: the gold does not match its manifest, or the outputs are missing."""


def folder() -> Path:
    return example.folder() / "bench"


# --- the frozen gold -----------------------------------------------------------------------


def _text_sha(path: Path) -> str:
    """sha256 of a text file with its line ends as LF, so a checkout that converts them hashes the same."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def digests(bench: Path | None = None, notebook: Path | None = None) -> dict[str, Any]:
    """What the manifest freezes: each gold file, and the notebook (every file it is made of)."""
    bench = bench or folder()
    notebook = notebook or example.folder()
    lines = "".join(f"{path.relative_to(notebook).as_posix()} {_text_sha(path)}\n" for path in example.notebook_files(notebook))
    return {
        "files": {name: _text_sha(bench / name) for name in (GOLD_CLAIMS, GOLD_PAIRS)},
        "notebook": hashlib.sha256(lines.encode("utf-8")).hexdigest(),
    }


def check_manifest(bench: Path | None = None, notebook: Path | None = None) -> list[str]:
    """Every way the gold or the notebook differs from what the manifest froze. Empty: the bench is the frozen one."""
    bench = bench or folder()
    try:
        manifest = json.loads((bench / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"{bench / MANIFEST} cannot be read: {exc}"]
    try:
        now = digests(bench, notebook)
    except OSError as exc:
        return [f"the gold cannot be read: {exc}"]
    problems = [f"{name} changed since it was frozen" for name, sha in now["files"].items() if manifest.get("files", {}).get(name) != sha]
    if manifest.get("notebook") != now["notebook"]:
        problems.append("the notebook changed since the gold was frozen (its quotes and lines may not hold)")
    return problems


def load_gold(bench: Path | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    bench = bench or folder()
    claims = [json.loads(line) for line in (bench / GOLD_CLAIMS).read_text(encoding="utf-8").splitlines() if line.strip()]
    pairs = [json.loads(line) for line in (bench / GOLD_PAIRS).read_text(encoding="utf-8").splitlines() if line.strip()]
    return claims, pairs


# --- matching a reading to the gold -------------------------------------------------------------


def match_key(quote: str) -> str:
    """What a reader's quote and a gold quote are compared on: words in order, case, emphasis, edge punctuation and pack numbers aside."""
    from lastro.pairs.candidates import quote_key

    return quote_key(_NUMBER_INSIDE.sub("", _NUMBER_AT_START.sub("", quote)))


def covers(reader_quote: str, gold_quote: str) -> bool:
    mine, theirs = match_key(reader_quote), match_key(gold_quote)
    return bool(mine and theirs) and (theirs in mine or mine in theirs)


def max_matching(edges: dict[str, list[str]]) -> dict[str, str]:
    """A maximum matching gold id -> reader claim id (Kuhn's algorithm, in sorted order: the same input gives the same matching)."""
    owner: dict[str, str] = {}

    def assign(gold: str, seen: set[str]) -> bool:
        for claim in edges[gold]:
            if claim in seen:
                continue
            seen.add(claim)
            if claim not in owner or assign(owner[claim], seen):
                owner[claim] = gold
                return True
        return False

    for gold in sorted(edges):
        assign(gold, set())
    return {gold: claim for claim, gold in owner.items()}


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def measure_claims(gold: list[dict[str, Any]], verified: list[dict[str, Any]]) -> dict[str, Any]:
    """Coverage, category, status and date of a reading (verified entries of `lastro verify`) against the gold."""
    by_source: dict[str, list[dict[str, Any]]] = {}
    for entry in verified:
        by_source.setdefault(entry["claim"]["source"], []).append(entry)
    edges: dict[str, list[str]] = {}
    claims: dict[str, dict[str, Any]] = {}
    for item in gold:
        found = sorted({e["claim_id"] for e in by_source.get(item["source_id"], []) if covers(e["claim"]["quote"], item["quote"])})
        edges[item["id"]] = found
        for entry in by_source.get(item["source_id"], []):
            claims[entry["claim_id"]] = entry["claim"]
    matching = max_matching(edges)
    covered = {gid for gid, found in edges.items() if found}
    by_id = {item["id"]: item for item in gold}
    joined: dict[str, list[str]] = {}
    for gid, found in edges.items():
        for cid in found:
            joined.setdefault(cid, []).append(gid)

    def agreement(field: str) -> dict[str, Any]:
        mismatches = [{"gold": gid, "quote": by_id[gid]["quote"], "expected": by_id[gid].get(field), "got": claims[cid].get(field)}
                      for gid, cid in sorted(matching.items()) if by_id[gid].get(field) != claims[cid].get(field)]
        agree = len(matching) - len(mismatches)
        return {"agree": agree, "of": len(matching), "rate": _rate(agree, len(matching)), "mismatches": mismatches}

    layers = sorted({item["layer"] for item in gold})
    return {
        "coverage": {
            "gold": len(gold), "strict": len(matching), "merged": len(covered),
            "strict_rate": _rate(len(matching), len(gold)), "merged_rate": _rate(len(covered), len(gold)),
            "by_layer": {layer: {"gold": sum(1 for g in gold if g["layer"] == layer),
                                 "strict": sum(1 for gid in matching if by_id[gid]["layer"] == layer),
                                 "merged": sum(1 for gid in covered if by_id[gid]["layer"] == layer)} for layer in layers},
        },
        "missed": [{"gold": gid, "source": by_id[gid]["source"], "quote": by_id[gid]["quote"]} for gid in sorted(set(edges) - covered)],
        "joined": [{"claim": claims[cid]["quote"], "gold": sorted(gids)} for cid, gids in sorted(joined.items()) if len(gids) > 1],
        "category": agreement("category"),
        "status": agreement("status"),
        "date": agreement("date"),
        "covering": {gid: found for gid, found in edges.items()},
    }


def load_judged(path: str | Path) -> dict[str, dict[str, Any]]:
    """Pair records by pair id; a higher level (person > medium > cheap) replaces a lower one, as `lastro judge` does."""
    from lastro.schema.contracts import validate

    found: dict[str, dict[str, Any]] = {}
    for number, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError as exc:
            raise BenchError(f"{path}, line {number}: not JSON ({exc})") from exc
        if validate(record, "pair"):
            raise BenchError(f"{path}, line {number}: not a pair record: {'; '.join(validate(record, 'pair'))}")
        old = found.get(record["id"])
        if old is None or LEVEL_RANK[record["level"]] >= LEVEL_RANK[old["level"]]:
            found[record["id"]] = record
    return found


def measure_pairs(gold_pairs: list[dict[str, Any]], covering: dict[str, list[str]], candidates: set[str],
                  judged: dict[str, dict[str, Any]] | None) -> dict[str, Any]:
    """Which gold pairs reached the judge and, with the judge's answers, what it said about each."""
    from lastro.schema.contracts import pair_id

    rows = []
    for gp in gold_pairs:
        ids = sorted({pair_id(x, y) for x in covering.get(gp["a"], []) for y in covering.get(gp["b"], []) if x != y})
        reached = [pid for pid in ids if pid in candidates]
        verdict = None
        if judged is not None:
            answered = [judged[pid] for pid in reached if pid in judged]
            verdict = answered[0]["verdict"] if answered else None
        rows.append({"id": gp["id"], "verdict": gp["verdict"], "pattern": gp.get("pattern"), "reached": bool(reached),
                     "judged": verdict})
    conflict_like = [r for r in rows if r["verdict"] in CONFLICT_VERDICTS]
    out: dict[str, Any] = {
        "gold": len(rows), "reached": sum(r["reached"] for r in rows),
        "conflict_like": len(conflict_like), "conflict_like_reached": sum(r["reached"] for r in conflict_like),
        "judged": judged is not None, "rows": rows,
    }
    if judged is not None:
        classes = sorted({r["verdict"] for r in rows})
        out["accuracy"] = {
            verdict: {"right": sum(1 for r in rows if r["verdict"] == verdict and r["judged"] == verdict),
                      "of": sum(1 for r in rows if r["verdict"] == verdict)}
            for verdict in classes
        }
        right = sum(1 for r in rows if r["judged"] == r["verdict"])
        out["accuracy_all"] = {"right": right, "of": len(rows), "rate": _rate(right, len(rows))}
        found = sum(1 for r in conflict_like if r["judged"] in CONFLICT_VERDICTS)
        out["conflicts_found"] = {"found": found, "of": len(conflict_like), "rate": _rate(found, len(conflict_like))}
        calm = [r for r in rows if r["verdict"] not in CONFLICT_VERDICTS and r["judged"] is not None]
        alarms = sum(1 for r in calm if r["judged"] in CONFLICT_VERDICTS)
        out["false_alarms"] = {"alarms": alarms, "of": len(calm), "rate": _rate(alarms, len(calm))}
    return out


# --- the command ----------------------------------------------------------------------------------


def run(outputs: str | Path, pairs: str | Path | None = None, bench: Path | None = None) -> dict[str, Any]:
    """Measure the reading in `outputs` (and the judge's `pairs`, if given) against the frozen gold."""
    from lastro import inventory
    from lastro.pairs import PairsError
    from lastro.pairs.candidates import run_pairs
    from lastro.verify import VerifyError
    from lastro.verify.run import verify

    bench = bench or folder()
    source = example.require()
    problems = check_manifest(bench)
    if problems:
        raise BenchError("the bench is not the frozen one: " + "; ".join(problems))
    outputs = Path(outputs)
    if not outputs.is_dir():
        raise BenchError(f"{outputs}: the outputs folder does not exist")
    judged = load_judged(pairs) if pairs else None
    gold, gold_pairs = load_gold(bench)
    workdir = Path(tempfile.mkdtemp(prefix="lastro-bench-"))
    try:
        with example.estimated_tokens():
            notebook = example.copy_notebook(workdir / example.NAME, source)
            workspace = notebook / "workspace.yaml"
            inventory.run(workspace, workdir / "inventory")
            try:
                checked = verify(workdir / "inventory" / "inventory.jsonl", example.shipped_packs(), outputs, workdir / "verified", [workspace])
            except VerifyError as exc:
                raise BenchError(str(exc)) from exc
            verified_file = workdir / "verified" / "verified-claims.jsonl"
            verified = [json.loads(line) for line in verified_file.read_text(encoding="utf-8").splitlines() if line.strip()]
            candidates: set[str] = set()
            if verified:
                try:
                    run_pairs([verified_file], workdir / "inventory" / "inventory.jsonl", workspace, workdir / "pairs")
                except PairsError as exc:
                    raise BenchError(str(exc)) from exc
                candidates = {json.loads(line)["pair_id"] for line in
                              (workdir / "pairs" / "candidates.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()}
            rejected = [json.loads(line) for line in (workdir / "verified" / "rejected.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    claims = measure_claims(gold, verified)
    covering = claims.pop("covering")
    platforms = checked["platforms"]
    written = sum(p["quotes_ok"] + p["invented"] for p in platforms.values())
    invented = sum(p["invented"] for p in platforms.values())
    lines = sum(p["lines"] for p in platforms.values())
    invalid = sum(p["invalid"] for p in platforms.values())
    pending = sum(p["packs_pending"] for p in platforms.values())
    pair_stats = measure_pairs(gold_pairs, covering, candidates, judged)
    values = {
        "coverage": claims["coverage"]["strict_rate"],
        "invented": _rate(invented, written),
        "category": claims["category"]["rate"],
        "status": claims["status"]["rate"],
        "conflicts_found": pair_stats.get("conflicts_found", {}).get("rate"),
    }
    thresholds = {}
    for name, floor in FLOORS.items():
        value = values[name]
        if value is None:
            thresholds[name] = {"value": None, "floor": floor, "passes": None}
            continue
        ok = value <= floor if name == "invented" else value >= floor
        thresholds[name] = {"value": value, "floor": floor, "passes": ok}
    if values["coverage"] is None or written == 0:
        thresholds["coverage"]["passes"] = False
    warnings = list(checked["warnings"])
    if pending:
        warnings.append(f"{pending} pack(s) have no output in {outputs}: their gold claims count as missed")
    return {
        "gold": {"claims": len(gold), "pairs": len(gold_pairs), "frozen": True},
        "reading": {"platforms": sorted(platforms), "lines": lines, "invalid_lines": invalid, "invalid_rate": _rate(invalid, lines),
                    "claims_written": written, "packs_without_output": pending},
        "invented": {"count": invented, "of": written, "rate": values["invented"],
                     "quotes": [{"quote": r["record"]["quote"], "detail": r["detail"]} for r in rejected if r["reason"] == "invented"]},
        **claims,
        "pairs": pair_stats,
        "thresholds": thresholds,
        "passes": all(t["passes"] is not False for t in thresholds.values()),
        "warnings": warnings,
    }


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{100 * value:.1f}%"


def report_text(result: dict[str, Any]) -> str:
    cov = result["coverage"]
    lines = [
        f"gold: {result['gold']['claims']} claims, {result['gold']['pairs']} labelled pairs (frozen, hashes match the manifest)",
        f"reading: {result['reading']['claims_written']} claims written, {result['reading']['invalid_lines']} invalid lines "
        f"({_pct(result['reading']['invalid_rate'])}), {result['reading']['packs_without_output']} packs without output",
        "",
        f"coverage   strict {cov['strict']}/{cov['gold']} ({_pct(cov['strict_rate'])}), counting joined claims "
        f"{cov['merged']}/{cov['gold']} ({_pct(cov['merged_rate'])}); "
        + ", ".join(f"{layer} {v['strict']}/{v['gold']}" for layer, v in cov["by_layer"].items()),
        f"invented   {result['invented']['count']}/{result['invented']['of']} ({_pct(result['invented']['rate'])})",
        f"category   {result['category']['agree']}/{result['category']['of']} ({_pct(result['category']['rate'])})",
        f"status     {result['status']['agree']}/{result['status']['of']} ({_pct(result['status']['rate'])})",
        f"date       {result['date']['agree']}/{result['date']['of']} ({_pct(result['date']['rate'])}, shown, no floor)",
    ]
    pairs = result["pairs"]
    lines.append(f"pairs      {pairs['reached']}/{pairs['gold']} gold pairs reached the judge "
                 f"({pairs['conflict_like_reached']}/{pairs['conflict_like']} of the replacements and conflicts)")
    if pairs["judged"]:
        lines.append("           verdicts right: " + ", ".join(f"{k} {v['right']}/{v['of']}" for k, v in pairs["accuracy"].items())
                     + f"; all {pairs['accuracy_all']['right']}/{pairs['accuracy_all']['of']}")
        lines.append(f"           conflicts found {pairs['conflicts_found']['found']}/{pairs['conflicts_found']['of']} "
                     f"({_pct(pairs['conflicts_found']['rate'])}); false alarms {pairs['false_alarms']['alarms']}/{pairs['false_alarms']['of']}")
    else:
        lines.append("           give --pairs <pairs.jsonl from lastro judge> to score the verdicts and the conflicts found")
    for item in result["missed"]:
        lines.append(f"  missed {item['gold']}: {item['source']}: {item['quote']}")
    for item in result["joined"]:
        lines.append(f"  joined into one claim: {', '.join(item['gold'])}")
    for field in ("category", "status"):
        for item in result[field]["mismatches"]:
            lines.append(f"  {field} of {item['gold']}: expected {item['expected']}, got {item['got']}")
    for item in result["invented"]["quotes"]:
        lines.append(f"  invented: \"{item['quote']}\"")
    lines.append("")
    lines.append("floor of the plan (2.4):")
    names = {"coverage": "coverage (strict)", "invented": "invented quotes", "category": "category", "status": "status",
             "conflicts_found": "conflicts found"}
    for name, t in result["thresholds"].items():
        sign = "at most" if name == "invented" else "at least"
        mark = {True: "passes", False: "FAILS", None: "not measured"}[t["passes"]]
        lines.append(f"  {names[name]:18} {_pct(t['value']):>7}  ({sign} {_pct(t['floor'])})  {mark}")
    lines.append("PASSES the floor" + (" (pairs not measured)" if result["thresholds"]["conflicts_found"]["passes"] is None else "")
                 if result["passes"] else "does NOT pass the floor")
    for warning in result["warnings"]:
        if "belongs to no pack manifest" in warning or "no output" in warning:
            lines.append(f"warning: {warning}")
    return "\n".join(lines)
