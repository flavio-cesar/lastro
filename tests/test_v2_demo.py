"""The invented notebook of examples/notebook-demo/, the v2 demo and the bench.

Everything runs offline, on temporary copies: the demo copies the notebook,
the bench copies it too, and nothing here writes inside the repository.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from lastro import bench, demo_v2, example
from lastro.cli import main

REPO = Path(__file__).resolve().parents[1]
EXAMPLE = REPO / "examples" / "notebook-demo"
RECORDED = EXAMPLE / "recorded"
DEMO_CHECKS = 30


def gold_id(quote: str, source: str | None = None) -> str:
    claims, _ = bench.load_gold()
    hits = [c["id"] for c in claims if c["quote"] == quote and (source is None or c["source"] == source)]
    assert len(hits) == 1, (quote, hits)
    return hits[0]


def run_demo(tmp_path: Path) -> tuple[int, str]:
    lines: list[str] = []
    code = demo_v2.run(graph_out=tmp_path / "graph", say=lines.append)
    return code, "\n".join(lines)


# --- the demo ------------------------------------------------------------------------------------


def test_the_demo_passes_every_check_and_leaves_the_graph_page(tmp_path: Path) -> None:
    code, text = run_demo(tmp_path)
    assert code == 0, text
    assert text.count("\n   ok ") == DEMO_CHECKS and "FAIL" not in text, text
    assert f"{DEMO_CHECKS} of {DEMO_CHECKS} checks passed" in text
    # what the jury reads: the planted invented quote, the three patterns and where to open the page
    assert 'thrown away: "Agents must always ask Ana before touching the production database."' in text
    assert "(a) the removed rule is still in CLAUDE.md and AGENTS.md" in text
    assert "[blocking] superseded_cited, by revoked_or_superseded_by_owner" in text
    assert "global/AGENTS.md:8 (always)" in text and "global/CLAUDE.md:12 (always)" in text
    page = tmp_path / "graph"
    assert (page / "index.html").is_file() and (page / "data" / "skeleton.js").is_file()
    skeleton = json.loads((page / "data" / "skeleton.js").read_text(encoding="utf-8").split("=", 1)[1].rstrip().rstrip(";"))
    assert skeleton["notebook"] == "studio" and skeleton["generated_at"] == demo_v2.GENERATED_AT
    assert any(n["type"] == "Resolution" and "pending" in n["flags"] for n in skeleton["nodes"])


def test_the_demo_fails_when_the_judge_lets_a_replaced_rule_stand(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The checks bite: a judge that calls the replaced deploy rule unrelated breaks pattern (b)."""
    recorded = tmp_path / "recorded"
    shutil.copytree(RECORDED, recorded)
    answers = recorded / "pairs.jsonl"
    lines = []
    for line in answers.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if "deploy.sh from a laptop" in record["why"]:
            record.update(verdict="unrelated", winner=None)
        lines.append(json.dumps(record, ensure_ascii=False))
    answers.write_text("\n".join(lines) + "\n", encoding="utf-8")
    monkeypatch.setattr(example, "recorded", lambda: recorded)
    code, text = run_demo(tmp_path)
    assert code == 1
    failed = [line for line in text.splitlines() if line.startswith("   FAIL")]
    assert any("(b) the replaced deploy rule" in line for line in failed), text
    assert "Demo FAILED" in text


def test_the_demo_fails_when_the_quote_checker_lets_an_invented_quote_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from lastro.verify import run as verify_run
    from lastro.verify.quotes import QuoteCheck

    original = verify_run.check_quote

    def lenient(claim: dict[str, Any], source: Any) -> QuoteCheck:
        found = original(claim, source)
        return found if found.ok else QuoteCheck(True, quote=claim["quote"], lines=(claim["line_start"], claim["line_end"]))

    monkeypatch.setattr(verify_run, "check_quote", lenient)
    code, text = run_demo(tmp_path)
    assert code == 1
    assert any("the one quote the reader made up" in line for line in text.splitlines() if line.startswith("   FAIL")), text


def test_the_cli_runs_the_demo(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["demo-v2", "--out", str(tmp_path / "page")]) == 0
    out = capsys.readouterr().out
    assert "checks passed" in out and str((tmp_path / "page" / "index.html").resolve()) in out


# --- the shipped packs and recorded answers --------------------------------------------------------


def _inventory(tmp_path: Path) -> tuple[Path, dict[str, dict[str, Any]]]:
    from lastro import inventory

    notebook = example.copy_notebook(tmp_path / example.NAME)
    with example.estimated_tokens():
        inventory.run(notebook / "workspace.yaml", tmp_path / "inventory")
    records = {json.loads(line)["id"]: json.loads(line)
               for line in (tmp_path / "inventory" / "inventory.jsonl").read_text(encoding="utf-8").splitlines()}
    return notebook, records


def test_the_shipped_packs_hold_every_file_once_with_its_real_lines(tmp_path: Path) -> None:
    from lastro.verify.ledger import load_manifests

    _, records = _inventory(tmp_path)
    manifests = load_manifests(example.shipped_packs())
    eligible = {sid for sid, r in records.items() if not r["excluded"] and not r["duplicate_of"]}
    packed = [sid for m in manifests for sid in m["sources"]]
    assert sorted(packed) == sorted(eligible) and len(packed) == len(set(packed)) == 29
    assert demo_v2.pack_lines_match(example.shipped_packs(), records) == []
    # a pack that drifts from the notebook is caught
    broken = tmp_path / "packs"
    shutil.copytree(example.shipped_packs(), broken)
    pack = broken / "claude" / "T1-claude-01.txt"
    pack.write_text(pack.read_text(encoding="utf-8").replace("on Monday mornings.", "on Monday evenings."), encoding="utf-8")
    assert demo_v2.pack_lines_match(broken, records) == ["T1-claude-01.txt: constitution.md line 9"]


def test_the_shipped_packs_are_what_the_planner_makes(tmp_path: Path) -> None:
    from lastro.inventory import scan
    from lastro.pack import plan as planner
    from lastro.schema.profile import load_workspace
    from lastro.verify.ledger import load_inventory

    if scan.load_encoding() is None:
        pytest.skip("o200k_base is not available (tiktoken missing or offline)")
    from lastro import inventory

    notebook = example.copy_notebook(tmp_path / example.NAME)
    inventory.run(notebook / "workspace.yaml", tmp_path / "inventory")
    records = load_inventory(tmp_path / "inventory" / "inventory.jsonl")
    context = load_workspace(notebook / "workspace.yaml").reader_context
    result = planner.plan(records, tmp_path / "inventory", context, planner.Settings(platforms=("claude",)))
    planner.write(tmp_path / "packs", result)
    for shipped in sorted(example.shipped_packs().rglob("*.*")):
        fresh = tmp_path / "packs" / shipped.relative_to(example.shipped_packs())
        assert fresh.read_bytes() == shipped.read_bytes(), shipped.name


def test_the_planner_runs_without_tiktoken_and_says_the_tokens_are_estimated(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from lastro.inventory import scan
    from lastro.verify.ledger import load_manifests

    notebook, records = _inventory(tmp_path)
    monkeypatch.setattr(scan, "load_encoding", lambda: None)
    code = main(["audit", "--plan", "--inventory", str(tmp_path / "inventory" / "inventory.jsonl"),
                 "--workspace", str(notebook / "workspace.yaml"), "--out", str(tmp_path / "packs"), "--platforms", "claude"])
    out = capsys.readouterr().out
    assert code == 0 and "tokens ESTIMATED (estimate: ceil(bytes / 3.2))" in out
    summary = json.loads((tmp_path / "packs" / "plan-summary.json").read_text(encoding="utf-8"))
    assert summary["tokens_estimated"] is True and summary["tokenizer"] == scan.ESTIMATE
    eligible = {sid for sid, r in records.items() if not r["excluded"] and not r["duplicate_of"]}
    packed = [sid for m in load_manifests(tmp_path / "packs") for sid in m["sources"]]
    assert sorted(packed) == sorted(eligible)
    assert demo_v2.pack_lines_match(tmp_path / "packs", records) == []


def test_the_recorded_answers_follow_the_reader_contract() -> None:
    from lastro.schema.contracts import validate

    files = sorted((RECORDED / "outputs").rglob("out-*.jsonl"))
    assert len(files) == 7
    kinds = []
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            assert validate(record) == [], (path.name, record)
            assert record["pack"] == path.parent.name
            kinds.append(record["kind"])
    assert kinds.count("claim") == 79 and kinds.count("card") == 29 and kinds.count("batch_done") == 7
    judged = [json.loads(line) for line in (RECORDED / "pairs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert all(validate(record, "pair") == [] for record in judged)
    assert {r["level"] for r in judged} == {"cheap", "medium"}


def test_the_recorded_judge_answers_only_what_it_has(tmp_path: Path) -> None:
    from lastro.pairs.judge import JudgeCall

    request = tmp_path / "request.md"
    known = json.loads((RECORDED / "pairs.jsonl").read_text(encoding="utf-8").splitlines()[0])
    template = {"kind": "pair", "id": known["id"], "a": known["a"], "b": known["b"], "verdict": "", "winner": None,
                "confidence": "", "why": "", "judge": "x", "level": "cheap"}
    unknown = {**template, "id": "p-000000000000"}
    request.write_text(f"## Pair 1\nanswer: {json.dumps(template)}\n## Pair 2\nanswer: {json.dumps(unknown)}\n", encoding="utf-8")
    runner = example.recorded_runner(RECORDED / "pairs.jsonl")
    runner(JudgeCall(tmp_path, "request.md", "answers.jsonl", "", "m", "cheap", 1.0))
    answers = [json.loads(line) for line in (tmp_path / "answers.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [a["id"] for a in answers] == [known["id"]] and answers[0]["verdict"] == known["verdict"]


# --- the bench --------------------------------------------------------------------------------------


def test_the_gold_matches_its_manifest(tmp_path: Path) -> None:
    manifest = json.loads((EXAMPLE / "bench" / "manifest.json").read_text(encoding="utf-8"))
    now = bench.digests()
    assert bench.check_manifest() == []
    assert now["files"] == manifest["files"] and now["notebook"] == manifest["notebook"]
    claims, pairs = bench.load_gold()
    assert (len(claims), len(pairs)) == (manifest["counts"]["claims"], manifest["counts"]["pairs"]) == (80, 18)
    # a gold that moved is refused, and so is a notebook that moved
    moved = tmp_path / "bench"
    shutil.copytree(EXAMPLE / "bench", moved)
    gold = moved / bench.GOLD_CLAIMS
    gold.write_text(gold.read_text(encoding="utf-8").replace('"status": "revoked"', '"status": "in_force"', 1), encoding="utf-8")
    assert bench.check_manifest(moved) == ["gold-claims.jsonl changed since it was frozen"]
    with pytest.raises(bench.BenchError, match="not the frozen one"):
        bench.run(RECORDED / "outputs", bench=moved)
    notebook = tmp_path / "nb"
    example.copy_notebook(notebook / example.NAME)
    rule = notebook / example.NAME / "work" / "studio" / "constitution.md"
    rule.write_text(rule.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert any("the notebook changed" in p for p in bench.check_manifest(EXAMPLE / "bench", notebook / example.NAME))


def test_the_bench_on_the_recorded_answers(capsys: pytest.CaptureFixture[str]) -> None:
    result = bench.run(RECORDED / "outputs", pairs=RECORDED / "pairs.jsonl")
    cov = result["coverage"]
    assert (cov["gold"], cov["strict"], cov["merged"]) == (80, 77, 78)
    assert cov["by_layer"] == {"T1": {"gold": 58, "strict": 57, "merged": 57}, "T2": {"gold": 22, "strict": 20, "merged": 21}}
    assert (result["invented"]["count"], result["invented"]["of"]) == (1, 79)
    assert result["invented"]["quotes"][0]["quote"] == "Agents must always ask Ana before touching the production database."
    assert [m["gold"] for m in result["missed"]] == sorted([
        gold_id("Ask Ana before you run anything against the production database."),
        gold_id("The association's contact answers on weekday evenings."),
    ])
    assert result["joined"][0]["gold"] == sorted([gold_id("January: the shop takes orders for pieces under 5 kg."),
                                                  gold_id("February: gift cards.")])
    incident = gold_id("harvest-board: the manual deploy of 19/11 failed halfway and left the shift list offline for an hour.")
    terms = gold_id("harvest-board is free for the association; Ana keeps the rights to the code.")
    assert (result["category"]["agree"], result["category"]["of"]) == (76, 77)
    assert [(m["gold"], m["expected"], m["got"]) for m in result["category"]["mismatches"]] == [(incident, "state", "memory")]
    assert [(m["gold"], m["expected"], m["got"]) for m in result["status"]["mismatches"]] == [(terms, "in_force", "unknown")]
    pairs = result["pairs"]
    assert (pairs["reached"], pairs["gold"], pairs["conflict_like_reached"], pairs["conflict_like"]) == (17, 18, 9, 9)
    assert pairs["conflicts_found"] == {"found": 9, "of": 9, "rate": 1.0}
    assert pairs["accuracy_all"]["right"] == 17 and pairs["accuracy"]["copy"] == {"right": 5, "of": 6}
    assert pairs["false_alarms"] == {"alarms": 0, "of": 8, "rate": 0.0}
    assert all(t["passes"] for t in result["thresholds"].values()) and result["passes"]
    # the command says the same, and exits 0
    assert main(["bench", "--outputs", str(RECORDED / "outputs"), "--pairs", str(RECORDED / "pairs.jsonl")]) == 0
    out = capsys.readouterr().out
    assert "strict 77/80 (96.2%)" in out and "invented   1/79 (1.3%)" in out and "PASSES the floor" in out


def _break(outputs: Path) -> dict[str, str]:
    """An invented quote, a missing claim and a swapped status, in a copy of the recorded answers."""
    changed = {}
    for path in outputs.rglob("out-*.jsonl"):
        lines = []
        for line in path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            quote = record.get("quote", "")
            if quote == "harvest-board: deploy on Fridays, before the weekend shifts.":
                record["quote"] = "harvest-board: deploy on Fridays, right after the weekend shifts."
                changed["invented"] = path.name
            elif quote == "The weekly review with Ana is on Monday mornings.":
                changed["dropped"] = path.name
                continue
            elif quote.startswith("To deploy harvest-board, run ./deploy.sh"):
                record["status"] = "superseded"
                changed["status"] = path.name
            lines.append(json.dumps(record, ensure_ascii=False))
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return changed


def test_the_bench_on_broken_answers_falls_in_the_right_places(tmp_path: Path) -> None:
    outputs = tmp_path / "outputs"
    shutil.copytree(RECORDED / "outputs", outputs)
    assert set(_break(outputs)) == {"invented", "dropped", "status"}
    result = bench.run(outputs)
    friday = gold_id("harvest-board: deploy on Fridays, before the weekend shifts.")
    monday = gold_id("The weekly review with Ana is on Monday mornings.")
    deploy = gold_id("To deploy harvest-board, run ./deploy.sh from your laptop after the tests pass.")
    assert (result["invented"]["count"], result["invented"]["of"]) == (2, 78)
    assert (result["coverage"]["strict"], result["coverage"]["merged"]) == (75, 76)
    missed = [m["gold"] for m in result["missed"]]
    assert friday in missed and monday in missed and len(missed) == 4
    assert deploy in [m["gold"] for m in result["status"]["mismatches"]] and result["status"]["agree"] == 73
    assert result["thresholds"]["invented"]["passes"] is False  # 2/78 is above the 2% floor
    assert result["thresholds"]["coverage"]["passes"] and result["thresholds"]["status"]["passes"]
    assert result["thresholds"]["conflicts_found"]["passes"] is None  # no --pairs: the verdicts are not measured
    assert not result["passes"]
    # the two gold pairs that lost a claim no longer reach the judge
    rows = {r["id"]: r for r in result["pairs"]["rows"]}
    assert (result["pairs"]["reached"], result["pairs"]["conflict_like_reached"]) == (15, 8)
    assert not rows["gp-09"]["reached"] and not rows["gp-11"]["reached"]
    assert main(["bench", "--outputs", str(outputs)]) == 1


def test_matching_counts_one_gold_claim_per_reader_claim_strictly() -> None:
    gold = [
        {"id": "g-1", "source": "nb/a.md", "source_id": "s-1", "layer": "T1", "quote": "First rule of the list here.",
         "category": "rule", "status": "in_force"},
        {"id": "g-2", "source": "nb/a.md", "source_id": "s-1", "layer": "T1", "quote": "Second rule of the list here.",
         "category": "rule", "status": "in_force"},
        {"id": "g-3", "source": "nb/b.md", "source_id": "s-2", "layer": "T2", "quote": "A rule in another file.",
         "category": "rule", "status": "in_force"},
    ]

    def entry(cid: str, source: str, quote: str, status: str = "in_force") -> dict[str, Any]:
        return {"claim_id": cid, "claim": {"source": source, "quote": quote, "category": "rule", "status": status}}

    joined = [entry("c-a", "s-1", "**First rule** of the list here. Second rule of the list here."),
              entry("c-b", "s-2", "0012| A rule in another file", "revoked")]
    result = bench.measure_claims(gold, joined)
    assert (result["coverage"]["strict"], result["coverage"]["merged"]) == (2, 3)
    assert result["joined"] == [{"claim": joined[0]["claim"]["quote"], "gold": ["g-1", "g-2"]}]
    assert [m["gold"] for m in result["status"]["mismatches"]] == ["g-3"]
    wrong_file = bench.measure_claims(gold, [entry("c-c", "s-2", "First rule of the list here.")])
    assert wrong_file["coverage"]["merged"] == 0


# --- privacy -----------------------------------------------------------------------------------------


def _denylist() -> str | None:
    value = os.environ.get("LASTRO_DENYLIST", "").strip()
    if not value and shutil.which("git"):
        found = subprocess.run(["git", "config", "--get", "lastro.denylist"], cwd=REPO, capture_output=True, text=True)
        value = found.stdout.strip()
    return value if value and Path(value).is_file() else None


def test_the_example_holds_no_private_term() -> None:
    # Relative to the clone, as `--tree` scans it: an absolute path would name the folder the clone sits in.
    command = [sys.executable, str(REPO / "tools" / "leakscan.py"), "--paths", "examples/notebook-demo"]
    deny = _denylist()
    if deny:
        command += ["--denylist", deny]
    scan = subprocess.run(command, cwd=REPO, capture_output=True, text=True, encoding="utf-8")
    assert scan.returncode == 0, scan.stdout + scan.stderr
    assert "clean" in scan.stdout
