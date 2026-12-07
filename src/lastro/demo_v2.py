"""`python -m lastro demo-v2`: the whole v2 flow on an invented notebook, with no model, key or login.

The notebook is `examples/notebook-demo/`: Ana, a freelance developer, two
projects, three coding agents and a year of their notes. Everything in it is
made up. The demo copies it to a temporary folder and runs every step a real
round runs, in order:

    lastro inventory      every file, its hash, tokens, layer, copies, links and each agent's reading chain
    lastro audit --plan   the reading packs (shipped: the planner counts with o200k, which needs a download)
    (the readers)         recorded answers, written for this example, stand in for a model
    lastro verify         every quote checked word for word; the reading ledger
    lastro pairs          the pairs that may conflict, found with no model
    lastro judge          recorded answers stand in for the cheap and the medium model
    lastro resolve        the decision queue: priority, precedence rule, proposal
    lastro load-graph     one Relate vault per notebook
    lastro query --vault  the named queries
    lastro export-graph   the graph-data files, then `lastro graph`: the page

Every step checks its own result and prints what the check proves. The demo
exits with 0 only when every check passes. Tokens are counted by size (the
o200k table is never downloaded) and every file of the copy carries the same
date, so two runs on two machines print the same numbers.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from lastro import example

GENERATED_AT = example.TODAY + "T12:00:00Z"
JUDGE_MODELS = {"cheap": "recorded-cheap", "medium": "recorded-medium"}

# What the invented notebook was written to show (see examples/notebook-demo/README.md).
STUDIO_FILES = 18
EXCLUDED = "studio/secrets/hosting-keys.md"
UNREACHED = {"studio/ideas/offline-mode-sketch.md", "studio/archive/2026-09-kickoff.md", "claude-memory/project-orchard-logo.md"}
REMOVED_RULE_COPIES = {("global/CLAUDE.md", 12), ("global/AGENTS.md", 8), ("claude-memory/feedback-read-whole-agenda.md", 6)}
REMOVAL = ("studio/constitution.md", 18)
REPLACED_DEPLOY = ("studio/guide/working-with-agents.md", 10)
DEPLOY_DECISION = ("studio/constitution.md", 17)
SEALED_REVOKED = ("studio/guide/working-with-agents.md", 6)
REVOCATION = ("studio/constitution.md", 16)
WEEKLY_LAW, WEEKLY_MEMORY = ("studio/constitution.md", 9), ("claude-memory/project-weekly-review.md", 6)
EDITS_LAW, EDITS_GUIDE = ("studio/constitution.md", 7), ("studio/guide/working-with-agents.md", 7)
LOOK_ALIKES = {
    frozenset({("studio/constitution.md", 10), ("studio/constitution.md", 11)}): "Friday deploys, one rule per project",
    frozenset({("global/shared-rules/lessons.md", 5), ("studio/guide/working-with-agents.md", 12)}): "pnpm everywhere, npm in harvest-board",
}
UNREAD_RULE = "never store volunteers' phone numbers"
GEMINI_CLAIMS = 2  # the two rules of Antigravity's GEMINI.md: the only claims of the gap it reads


class DemoFailure(AssertionError):
    """A step could not go on: what it needs from an earlier step is missing."""


class Checks:
    """Numbered checks that pass or fail, each printed with what it proves."""

    def __init__(self, say: Callable[[str], None]):
        self.say = say
        self.passed = 0
        self.failed: list[str] = []

    def expect(self, condition: Any, text: str) -> bool:
        number = self.passed + len(self.failed) + 1
        if condition:
            self.passed += 1
            self.say(f"   ok   {number:2d}. {text}")
        else:
            self.failed.append(f"{number}. {text}")
            self.say(f"   FAIL {number:2d}. {text}")
        return bool(condition)


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _where(view: dict[str, Any]) -> tuple[str, int]:
    return view["path"], view["lines"][0]


def _short(text: str, size: int = 78) -> str:
    flat = " ".join((text or "").split())
    return flat if len(flat) <= size else flat[: size - 1].rsplit(" ", 1)[0] + "…"


def pack_lines_match(packs: Path, records: dict[str, dict[str, Any]]) -> list[str]:
    """Every numbered line of every pack against the file it came from. Returns the mismatches."""
    from lastro.pack.render import FILE_LINE

    problems = []
    for text_file in sorted(packs.rglob("*.txt")):
        current, expected = None, []
        for line in text_file.read_text(encoding="utf-8").splitlines():
            marker = FILE_LINE.match(line)
            if marker:
                current = marker.group(1)
                record = records.get(current)
                if record is None:
                    problems.append(f"{text_file.name}: {current} is not in the inventory")
                    current = None
                    continue
                expected = Path(record["path"]).read_bytes().decode("utf-8-sig").splitlines()
                continue
            if current and line.startswith("=== END FILE"):
                current = None
                continue
            if current and "| " in line[:8]:
                number, _, body = line.partition("| ")
                if not number.isdigit() or int(number) > len(expected) or expected[int(number) - 1] != body:
                    problems.append(f"{text_file.name}: {records[current]['relpath']} line {number.lstrip('0')}")
    return problems


def run(graph_out: str | Path | None = None, keep: bool = False, say: Callable[[str], None] = print,
        lang: str = "en") -> int:
    started = time.monotonic()
    try:
        source = example.require()
    except example.ExampleMissing as exc:
        say(str(exc))
        return 2
    page = Path(graph_out) if graph_out else Path(tempfile.gettempdir()) / "lastro-demo-v2-graph"
    workdir = Path(tempfile.mkdtemp(prefix="lastro-demo-v2-"))
    checks = Checks(say)
    try:
        with example.estimated_tokens():
            _walk(source, workdir, page, lang, checks, say)
    except DemoFailure as failure:
        checks.failed.append(str(failure))
        say(f"\nDemo stopped: {failure}")
    except Exception as exc:  # noqa: BLE001 - a step that breaks is a failed demo, said in one line
        checks.failed.append(f"a step stopped with {type(exc).__name__}: {exc}")
        say(f"\nDemo stopped by an error: {type(exc).__name__}: {exc}")
    finally:
        if not keep:
            shutil.rmtree(workdir, ignore_errors=True)
    seconds = time.monotonic() - started
    total = checks.passed + len(checks.failed)
    if checks.failed:
        say(f"\nDemo FAILED: {len(checks.failed)} of {total} checks failed ({seconds:.1f} s).")
        for item in checks.failed:
            say(f"  {item}")
    else:
        say(f"\nDemo finished: {checks.passed} of {total} checks passed in {seconds:.1f} s, with no network, no key and no login.")
        say("Nothing in the repository was touched.")
    if keep:
        say(f"The work folder was kept at {workdir}")
    return 1 if checks.failed else 0


def prepare(workdir: Path, lang: str = "en") -> Path:
    """Run the whole flow quietly in `workdir` (a fresh folder) and return the copy's workspace file.

    `lastro app --demo` opens what this leaves: the notebook copy with its two
    loaded vaults, and `run/` with the inventory, the claims and the queue that
    `lastro apply` reads. Raises DemoFailure when a check fails.
    """
    checks = Checks(lambda _text: None)
    with example.estimated_tokens():
        _walk(example.require(), workdir, workdir / "page", lang, checks, lambda _text: None)
    if checks.failed:
        raise DemoFailure("; ".join(checks.failed))
    return workdir / example.NAME / "workspace.yaml"


def _walk(source: Path, workdir: Path, page: Path, lang: str, checks: Checks, say: Callable[[str], None]) -> None:
    from lastro import inventory
    from lastro.graphload import load
    from lastro.graphload import queries as vault_queries
    from lastro.graphload.export import export
    from lastro.graphview.export import load_details, load_json, write_graph
    from lastro.pairs.candidates import run_pairs
    from lastro.pairs.claims import claim_view
    from lastro.pairs.judge import run_judge
    from lastro.pairs.queue import run_resolve
    from lastro.schema.contracts import validate_graph
    from lastro.verify.ledger import load_manifests
    from lastro.verify.run import verify

    expect = checks.expect
    say("Lastro demo, v2. Ana is a freelance developer with two projects (harvest-board and kiln-site) and")
    say("three coding agents (Claude Code, Codex, Antigravity) that write notes for each other. Everything is")
    say("invented, and everything below runs on a temporary copy of examples/notebook-demo/.")

    notebook = example.copy_notebook(workdir / example.NAME, source)
    workspace = notebook / "workspace.yaml"
    run_dir = workdir / "run"

    # 1 -------------------------------------------------------------------------------
    say("\n1. Inventory: every file of the notebook and of the agent memory, with no model")
    say("   $ lastro inventory --workspace workspace.yaml --out run/inventory")
    summary = inventory.run(workspace, run_dir / "inventory")
    records = {json.loads(line)["id"]: json.loads(line) for line in
               (run_dir / "inventory" / "inventory.jsonl").read_text(encoding="utf-8").splitlines()}
    by_path = {f"{r['root']}/{r['relpath']}": r for r in records.values()}
    say(f"   {summary['files']} files, about {summary['tokens']:,} tokens; by read mode: "
        + ", ".join(f"{mode} {v['files']}" for mode, v in summary["by_read_mode"].items()))
    expect(summary["files"] == 31 and {k: v["files"] for k, v in summary["by_root"].items()}
           == {"claude-memory": 8, "global": 5, "studio": STUDIO_FILES},
           "31 files in three roots: the shared rules (5), the studio notebook (18) and Claude's memory (8)")
    secret = by_path.get(EXCLUDED, {})
    expect(secret.get("excluded") == "secret" and secret.get("tokens") == 0 and set(secret.get("sha256", "1")) == {"0"},
           f"{EXCLUDED} is excluded by the profile and was never opened (no hash, no tokens)")
    copies = [r for r in records.values() if r["duplicate_of"]]
    expect(len(copies) == 1 and copies[0]["relpath"].endswith("skills/studio-orchestrator/SKILL.md"),
           "the orchestrator skill exists twice, byte for byte (one per agent): it is read once")

    # 2 -------------------------------------------------------------------------------
    say("\n2. What each agent reads when a session starts (its reading chain)")
    chains = json.loads((run_dir / "inventory" / "boot-chain.json").read_text(encoding="utf-8"))["agents"]
    for agent, chain in chains.items():
        always = [e["relpath"] for e in chain["chain"] if e["mode"] == "always"]
        on_task = [e for e in chain["chain"] if e["mode"] == "on_task"]
        say(f"   {agent:12} always: {', '.join(always)}")
        say(f"   {'':12} on task: {len(on_task)} more files ({sum(e['tokens'] for e in on_task):,} tokens)")
    reach = {agent: {f"{e['root']}/{e['relpath']}" for e in chain["chain"]} for agent, chain in chains.items()}
    expect({"global/CLAUDE.md", "global/shared-rules/lessons.md", "claude-memory/MEMORY.md"} <= reach["claude"]
           and "studio/constitution.md" in reach["claude"],
           "Claude Code reads CLAUDE.md, the shared rules and its MEMORY.md always, and the studio notebook through its skill")
    expect("global/AGENTS.md" in reach["codex"] and "studio/constitution.md" in reach["codex"]
           and not any(p.startswith("claude-memory/") for p in reach["codex"]),
           "Codex reads AGENTS.md and reaches the studio notebook through its own skill, but not Claude's memory")
    def seen(agent: str, prefix: str) -> int:
        return sum(1 for p in reach[agent] if p.startswith(prefix))

    expect(seen("antigravity", "studio/") == seen("codex", "studio/") > 0 and seen("antigravity", "claude-memory/") == 0
           and seen("claude", "claude-memory/") > 0
           and not reach["antigravity"] & {"global/CLAUDE.md", "global/shared-rules/lessons.md", "global/shared-rules/known-bugs.md"},
           f"visibility gap: Antigravity reaches the studio notebook through the skill it shares with Codex "
           f"({seen('antigravity', 'studio/')} files, like the others), but never Claude's memory (Claude Code reads "
           f"{seen('claude', 'claude-memory/')} of its files), CLAUDE.md, or the shared rules only CLAUDE.md and AGENTS.md point to")

    # 3 -------------------------------------------------------------------------------
    say("\n3. Files no agent reaches")
    unreached = {p for p, r in by_path.items() if r["read_mode"] == "unreached" and not r["excluded"]}
    for path in sorted(unreached):
        say(f"   {path}")
    expect(unreached == UNREACHED, "three files no instruction, skill, index or link leads to: an idea, an old kickoff, "
                                   "and a memory note that fell out of MEMORY.md")

    # 4 -------------------------------------------------------------------------------
    say("\n4. Reading packs, made by `lastro audit --plan` (shipped in examples/notebook-demo/packs/)")
    packs = workdir / "packs"
    shutil.copytree(example.shipped_packs(), packs)
    manifests = load_manifests(packs)
    for manifest in manifests:
        say(f"   {manifest['id']}: {len(manifest['sources'])} files, {manifest['content_tokens']:,} tokens of notes, "
            f"one call of {manifest['total_tokens']:,} tokens at most (limit {manifest['limit']:,})")
    eligible = {sid for sid, r in records.items() if not r["excluded"] and not r["duplicate_of"]}
    packed = Counter(sid for m in manifests for sid in m["sources"])
    expect(set(packed) == eligible and set(packed.values()) == {1},
           f"every file that is not excluded or a copy is in exactly one pack ({len(eligible)} files in {len(manifests)} packs)")
    mismatches = pack_lines_match(packs, records)
    expect(not mismatches, "every numbered line of the packs is the line of the file as it is now, so the line a reader "
                           "cites is the line an agent finds" + (f" ({mismatches[0]})" if mismatches else ""))

    # 5 -------------------------------------------------------------------------------
    say("\n5. The readers' answers (recorded for this example), checked by `lastro verify`")
    say("   $ lastro verify --inventory run/inventory/inventory.jsonl --packs packs --outputs recorded/outputs --out run/verified")
    outputs = workdir / "outputs"
    shutil.copytree(example.recorded() / "outputs", outputs)
    verified = verify(run_dir / "inventory" / "inventory.jsonl", packs, outputs, run_dir / "verified", [workspace])
    stats = verified["platforms"]["claude"]
    rejected = _jsonl(run_dir / "verified" / "rejected.jsonl")
    planted = json.loads((example.recorded() / "planted.json").read_text(encoding="utf-8"))["invented"]
    say(f"   {stats['claims']} claims and {stats['cards']} cards in {stats['output_files']} batch files")
    for item in rejected:
        say(f'   thrown away: "{item["record"]["quote"]}"')
        say(f"      ({records[item['record']['source']]['relpath']}, line {item['record']['line_start']}: {item['detail']})")
    expect(len(rejected) == 1 and rejected[0]["reason"] == "invented" and rejected[0]["record"]["quote"] == planted["quote"],
           "the one quote the reader made up (a paraphrase planted in the answers) is caught and thrown away")
    expect(stats["quotes_ok"] == stats["claims"] - 1 and stats["invalid"] == 0,
           f"the other {stats['quotes_ok']} quotes are word for word in the file and lines they name")

    # 6 -------------------------------------------------------------------------------
    say("\n6. The reading ledger: what became of every file")
    ledger = verified["ledger"]
    say("   " + ", ".join(f"{status} {n}" for status, n in ledger.items()))
    expect(ledger == {"carded": len(eligible), "duplicate": 1, "excluded": 1} and not any(verified["retry"].values()),
           "the ledger closes: every file came back with a card, or is excluded, or is a copy; nothing waits for a re-read")
    expect(verified["marks"].get("uncovered") == 0,
           "no decision mark (Decision, REVOKED, REMOVED, a dated line...) was left without a claim in its section")

    # 7 -------------------------------------------------------------------------------
    say("\n7. Pairs that may conflict, found with no model (`lastro pairs`)")
    pairs_summary = run_pairs([run_dir / "verified"], run_dir / "inventory" / "inventory.jsonl", workspace, run_dir / "pairs")
    found = pairs_summary["candidates"]
    say(f"   {pairs_summary['claims']['unified']} claims ({', '.join(f'{k} {v}' for k, v in pairs_summary['claims']['by_route'].items())}); "
        f"{found['candidates']} candidate pairs: {found['copies']} copies with the same words, {found['to_judge']} for the judge")
    candidates = _jsonl(run_dir / "pairs" / "candidates.jsonl")
    views = {item["claim_id"]: claim_view(item) for item in _jsonl(run_dir / "pairs" / "claims.jsonl")}
    pair_places = {c["pair_id"]: frozenset({_where(c["a"]), _where(c["b"])}) for c in candidates}
    wanted = [frozenset({REMOVAL, copy}) for copy in REMOVED_RULE_COPIES] + [
        frozenset({DEPLOY_DECISION, REPLACED_DEPLOY}), frozenset({REVOCATION, SEALED_REVOKED}),
        frozenset({WEEKLY_LAW, WEEKLY_MEMORY}), frozenset({EDITS_LAW, EDITS_GUIDE}), *LOOK_ALIKES,
    ]
    missing = [sorted(w) for w in wanted if not any(w <= places or places <= w for places in pair_places.values())]
    expect(not missing, "every pair the notebook was written to hide reached the judge: the removed rule and its three "
                        "copies, the replaced deploy, the revoked rule, the newer memory, two laws, two look-alikes"
           + (f" (missing {missing[0]})" if missing else ""))

    # 8 -------------------------------------------------------------------------------
    say("\n8. The judge (recorded answers): a cheap model first, a medium one for what is unsure or takes a rule out of force")
    judged = run_judge(run_dir / "pairs" / "candidates.jsonl", "cheap", run_dir / "judge",
                       runner=example.recorded_runner(example.recorded() / "pairs.jsonl"), models=JUDGE_MODELS)
    say("   verdicts: " + ", ".join(f"{k} {v}" for k, v in judged["verdicts"].items()))
    say("   sent to the medium judge: " + ", ".join(f"{k} {v}" for k, v in judged["escalated"].items()))
    final = {p["id"]: p for p in _jsonl(run_dir / "judge" / "pairs.jsonl")}
    expect(judged["unanswered"] == 0 and len(final) == found["candidates"], "every candidate pair has a verdict")
    friday = next((pid for pid, places in pair_places.items() if places in LOOK_ALIKES and "Friday" in LOOK_ALIKES[places]), None)
    expect(friday and final[friday]["verdict"] == "different_scope" and final[friday]["level"] == "medium",
           "the cheap judge called the two Friday-deploy rules a conflict with low confidence; the medium judge "
           "saw two projects (different scope), so no conflict reaches Ana")

    # 9 -------------------------------------------------------------------------------
    say("\n9. The decision queue (`lastro resolve`): precedence proposes, only Ana decides")
    queue_summary = run_resolve(run_dir / "judge" / "pairs.jsonl", run_dir / "pairs" / "claims.jsonl", run_dir / "queue", lang)
    queue = _jsonl(run_dir / "queue" / "resolutions.jsonl")
    say("   " + ", ".join(f"{k} {v}" for k, v in queue_summary["by_priority"].items()) + f" ({len(queue)} items)")

    def items_with(place: tuple[str, int]) -> list[dict[str, Any]]:
        return [q for q in queue if place in {_where(views[q["a"]]), _where(views[q["b"]])}]

    def loser_of(item: dict[str, Any]) -> tuple[str, int] | None:
        if not item["winner"]:
            return None
        return _where(views[item["b"] if item["winner"] == "a" else item["a"]])

    def show(item: dict[str, Any]) -> None:
        say(f"   [{item['priority']}] {item['resolution_kind']}, by {item['rule_applied']}")
        say(f"      {_short(item['proposal'], 150)}")

    # Each copy of the removed rule meets two lines of the constitution: Ana's decision, and the line
    # that records the removal (the same words, marked REMOVED). Both win, by her dated words.
    removal_items = [q for q in items_with(REMOVAL) if loser_of(q) in REMOVED_RULE_COPIES]
    by_decision = [q for q in removal_items if views[q[q["winner"]]]["category"] == "decision"]
    say("   (a) the rule Ana removed on 2026-12-02, still copied where agents read it:")
    for item in by_decision:
        show(item)
    say(f"      and {len(removal_items) - len(by_decision)} more items, one per copy, against the line that records the removal")
    copies_hit = Counter(loser_of(q) for q in removal_items)
    expect(set(copies_hit) == REMOVED_RULE_COPIES and set(copies_hit.values()) == {2} and len(by_decision) == 3
           and all(q["priority"] == "important" and q["rule_applied"] == "revoked_or_superseded_by_owner" for q in removal_items),
           "(a) the removed rule is still in CLAUDE.md and AGENTS.md (read at every start) and in a memory note: each copy "
           "is an important item twice, against Ana's decision and against the line marked REMOVED, won by her dated words")
    deploy = [q for q in items_with(REPLACED_DEPLOY) if loser_of(q) == REPLACED_DEPLOY]
    say("   (b) the deploy rule a decision replaced, still in the guide:")
    for item in deploy:
        show(item)
    expect(len(deploy) == 1 and deploy[0]["priority"] == "blocking" and deploy[0]["rule_applied"] == "revoked_or_superseded_by_owner",
           "(b) the replaced deploy rule (./deploy.sh from a laptop) is blocking: a deploy cannot be undone, and the "
           "dated decision of 2026-11-20 wins")
    sealed = [q for q in items_with(SEALED_REVOKED) if loser_of(q) == SEALED_REVOKED]
    say("   (c) the rule revoked on 2026-11-15 that still carries the seal \"✅ Rule\" in the guide:")
    for item in sealed:
        show(item)
    expect(len(sealed) == 2 and all(q["priority"] == "blocking" and q["rule_applied"] == "revoked_or_superseded_by_owner"
                                    for q in sealed),
           "(c) the revoked rule still sealed as a rule (agents answer client e-mails in Ana's name) is blocking twice: "
           "against the revocation and against Ana's own words")
    weekly = [q for q in items_with(WEEKLY_LAW) if loser_of(q) == WEEKLY_LAW]
    for item in weekly:
        show(item)
    expect(len(weekly) == 1 and weekly[0]["resolution_kind"] == "newer_memory",
           "Ana's newer words, kept only in Claude's memory (weekly review on Tuesday), become a proposal to update the constitution")
    edits = [q for q in items_with(EDITS_LAW) if _where(views[q["a"]]) in (EDITS_LAW, EDITS_GUIDE)
             and _where(views[q["b"]]) in (EDITS_LAW, EDITS_GUIDE)]
    for item in edits:
        show(item)
    expect(len(edits) == 1 and edits[0]["rule_applied"] == "owner_decides" and edits[0]["winner"] is None,
           "two laws that disagree (the constitution and the guide, on editing the constitution) get no proposal: Ana decides")
    queued_places = {frozenset({_where(views[q["a"]]), _where(views[q["b"]])}) for q in queue}
    expect(not any(pair in queued_places for pair in LOOK_ALIKES),
           "pairs that only look like conflicts (Friday deploys per project; pnpm everywhere but npm in one project) stay out of the queue")

    # 10 ------------------------------------------------------------------------------
    say("\n10. The graph (`lastro load-graph`): one Relate vault per notebook")
    report = load.run(workspace, run_dir / "inventory", run_dir / "verified", run_dir / "load",
                      pairs=run_dir / "judge" / "pairs.jsonl", resolutions=run_dir / "queue" / "resolutions.jsonl",
                      today=example.TODAY, models={"claude": example.READER_MODEL}, lang=lang)
    for name, vault in report["vaults"].items():
        if vault["ok"]:
            say(f"   {name}: " + ", ".join(f"{n} {label}" for label, n in vault["nodes"].items()))
        else:
            say(f"   {name}: FAILED: {vault['error']}")
    if not report["ok"]:
        raise DemoFailure("a vault did not load, so the queries cannot run")
    studio = notebook / "vaults" / "studio"
    covered = all(
        (row := vault_queries.run(notebook / "vaults" / name, "coverage", today=example.TODAY)[0])["missing_cards"] == 0
        and row["missing_mentions"] == 0
        for name in ("studio", "global")
    )
    expect(covered, "coverage is zero in both vaults: no file without a card, no claim without the file and line it came from")

    # 11 ------------------------------------------------------------------------------
    say("\n11. What the graph answers (`lastro query --vault vaults/studio <name>`)")

    def ask(name: str, **params: Any) -> list[dict[str, Any]]:
        return vault_queries.run(studio, name, params, today=example.TODAY)

    in_force = ask("in-force")
    say("   in-force, heaviest first:")
    for row in in_force[:5]:
        say(f"      {row['weight']:2d}  {_short(row['text'], 70)}  ({row['weight_why']})")
    expect(in_force and all(isinstance(r["weight"], int) and r["weight_why"] for r in in_force),
           f"each of the {len(in_force)} claims in force has a weight and the reason for it")
    stale = ask("stale-copies")
    say("   stale-copies:")
    for row in stale:
        say(f"      {row['path']}:{row['line_start']} ({row['read_mode']})  {_short(row['copy_text'], 60)}")
    stale_places = {(r["path"], r["line_start"]) for r in stale}
    expect(REMOVED_RULE_COPIES <= stale_places, "the copies of the removed rule are stale, with file and line, the "
                                                "files read at every start first")
    cited = ask("superseded-still-cited")
    cited_places = {(r["path"], r["line_start"]) for r in cited}
    say(f"   superseded-still-cited: {len(cited)} lines in files agents read every day")
    expect({REPLACED_DEPLOY, SEALED_REVOKED} <= cited_places,
           "the replaced deploy rule and the revoked rule are still cited in the guide, which agents read on every task")
    conflicts = ask("conflicts-by-precedence")
    say(f"   conflicts-by-precedence: {len(conflicts)} open items, blocking first")
    expect(conflicts and conflicts[0]["priority"] == "blocking"
           and sum(1 for r in conflicts if r["priority"] == "blocking") == queue_summary["by_priority"]["blocking"],
           "the open conflicts come out with who wins and by which rule, the blocking ones first")
    gap = ask("visibility-gap")
    places = mention_paths(studio)
    no_antigravity = [r for r in gap if "antigravity" in r["not_read_by"]]
    only_memory = [r for r in no_antigravity if places.get(r["claim"]) and all(p.startswith("claude-memory/") for p in places[r["claim"]])]
    only_claude_md = [r for r in no_antigravity if places.get(r["claim"]) == {"global/CLAUDE.md"}]
    say(f"   visibility-gap: {len(gap)} claims in force some agent reads and another does not")
    expect(only_memory and only_claude_md and all(r["read_by"] == ["claude-code"] for r in only_memory + only_claude_md)
           and not any(p.startswith("studio/") for r in no_antigravity for p in places.get(r["claim"], ()))
           and sum(1 for r in gap if "antigravity" in r["read_by"]) == GEMINI_CLAIMS,
           f"{len(no_antigravity)} claims in force never reach Antigravity: {len(only_memory)} kept only in Claude's memory "
           f"and {len(only_claude_md)} only in CLAUDE.md (Claude Code alone reads those), the other "
           f"{len(no_antigravity) - len(only_memory) - len(only_claude_md)} in the shared rules or AGENTS.md. "
           "Every claim of the studio notebook reaches all three agents")
    unread = [r for r in ask("unreached") if r["kind"] != "source"]
    texts = [views_text(studio, r["name"]) for r in unread]
    say("   unreached claims: " + "; ".join(_short(text, 60) for text in texts))
    expect(any(UNREAD_RULE in text.casefold() for text in texts),
           "a rule still in force (never store volunteers' phone numbers) sits in a file no agent ever reads")

    # 12 ------------------------------------------------------------------------------
    say("\n12. The graph page (`lastro export-graph`, then `lastro graph`)")
    data = run_dir / "graph-data"
    exported = export(studio, data, generated_at=GENERATED_AT, lang=lang)
    skeleton = load_json(data / "skeleton.json")
    written = write_graph(skeleton, load_details(data / "details"), page, lang)
    say(f"   {exported['nodes']} nodes, {exported['edges']} edges, {exported['queue']} queue items, "
        f"{exported['references']} research notes in one group")
    expect(not validate_graph(skeleton) and (page / "index.html").is_file() and (page / "data" / "skeleton.js").is_file()
           and len(written) >= 4,
           "the page is written: a small folder that opens from disk with no server and no network")
    say(f"   Open it in a browser: {(page / 'index.html').resolve()}")


def mention_paths(vault: Path) -> dict[str, set[str]]:
    """Every claim node of a vault and the files that mention it."""
    from lastro.graphload.vault import open_read

    found: dict[str, set[str]] = {}
    with open_read(vault) as session:
        for row in session.read("MATCH (c)-[:MENTIONED_IN]->(s:Source) RETURN c.name AS claim, s.path AS path"):
            found.setdefault(row["claim"], set()).add(row["path"])
    return found


def views_text(vault: Path, name: str) -> str:
    """The text of one claim node, for printing."""
    from lastro.graphload.vault import open_read

    with open_read(vault) as session:
        rows = session.read("MATCH (c) WHERE c.name = $name RETURN coalesce(c.rule, c.statement) AS text", {"name": name})
    return rows[0]["text"] if rows else name
