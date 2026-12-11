"""Command line for Lastro.

Every command opens the vault through `lastro.store.Store`, does one thing and
closes it again, so a person can keep the same vault open in Obsidian.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from lastro import __version__, queries
from lastro.guard import GuardError


def resolve_vault(value: str | None) -> Path:
    """--vault, then LASTRO_VAULT, then ./vault, then the vault of this clone."""
    if value:
        return Path(value)
    from_env = os.environ.get("LASTRO_VAULT", "").strip()
    if from_env:
        return Path(from_env)
    local = Path.cwd() / "vault"
    if (local / "ontology.yaml").is_file():
        return local
    return queries.directory().parent / "vault"


def _store(args: argparse.Namespace) -> Any:
    from lastro.store import Store

    return Store(resolve_vault(args.vault))


def _emit(args: argparse.Namespace, data: Any) -> bool:
    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return True
    return False


def _scope_text(row: dict[str, Any]) -> str:
    parts = []
    for label, key in (("project", "projects"), ("tool", "tools"), ("task", "task_kinds")):
        if row[key]:
            parts.append(f"{label}: {', '.join(row[key])}")
    return "; ".join(parts) or "applies everywhere"


# --- commands ---------------------------------------------------------------


def cmd_demo(args: argparse.Namespace) -> int:
    from lastro import demo, tour

    walk = tour.run if args.shipped else demo.run
    return walk(vault=Path(args.vault) if args.vault else None, keep=args.keep, paced=args.paced)


def cmd_demo_v2(args: argparse.Namespace) -> int:
    from lastro import demo_v2

    return demo_v2.run(graph_out=args.out, keep=args.keep, lang=args.lang)


def cmd_bench(args: argparse.Namespace) -> int:
    from lastro import bench

    try:
        result = bench.run(args.outputs, pairs=args.pairs)
    except bench.BenchError as exc:
        print(f"lastro: {exc}", file=sys.stderr)
        return 2
    if not _emit(args, result):
        print(bench.report_text(result))
    return 0 if result["passes"] else 1


def cmd_stats(args: argparse.Namespace) -> int:
    counts = _store(args).stats()
    if _emit(args, counts):
        return 0
    print("notes:         " + ", ".join(f"{n} {label}" for label, n in counts["nodes"].items()))
    print("rules:         " + ", ".join(f"{n} {status}" for status, n in counts["rules_by_status"].items()))
    print("relationships: " + ", ".join(f"{n} {kind}" for kind, n in counts["relationships"].items()))
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    store = _store(args)
    counts = store.sync()
    if _emit(args, {"index": str(store.index_path), **counts}):
        return 0
    print(f"vault read, manual edits absorbed, index refreshed: {store.index_path}")
    print("rules: " + ", ".join(f"{n} {status}" for status, n in counts["rules_by_status"].items()))
    return 0


def cmd_rules_for(args: argparse.Namespace) -> int:
    found = _store(args).rules_for(args.project, args.tool, args.task, strict=args.strict)
    if _emit(args, found):
        return 0
    if not found["in_force"] and not found["under_review"]:
        print("no rule applies to this situation")
        return 0
    if found["in_force"]:
        print("In force")
        for row in found["in_force"]:
            print(f"  [{row['severity'] or 'medium'}] {row['rule']}  ({_scope_text(row)})")
            print(f"      {row['text']}")
            if row["why"]:
                print(f"      why: {row['why']}")
    if found["under_review"]:
        print("Under review (what they depended on changed; a person has to decide)")
        for row in found["under_review"]:
            print(f"  {row['rule']}  ({_scope_text(row)})")
            if row["review_reason"]:
                print(f"      {row['review_reason']}")
    return 0


def cmd_why(args: argparse.Namespace) -> int:
    reason = _store(args).why(args.rule)
    if _emit(args, reason):
        return 0
    print(f"{reason['rule']}  [{reason['status']}]  {reason['title']}")
    print(f"  rule: {reason['text']}")
    if reason["why"]:
        print(f"  why:  {reason['why']}")
    if reason["how_to_apply"]:
        print(f"  how:  {reason['how_to_apply']}")
    if reason["review_reason"]:
        print(f"  under review: {reason['review_reason']}")
    if not reason["incidents"]:
        print("  no incident is recorded for this rule")
    for incident in reason["incidents"]:
        print(f"  born from: {incident['title']} ({incident['happened_on'] or 'no date'})")
        if incident["what_happened"]:
            print(f"      {incident['what_happened']}")
    if reason["families"]:
        print(f"  family: {', '.join(reason['families'])}")
    return 0


def cmd_chain(args: argparse.Namespace) -> int:
    chains = _store(args).supersession_chain(args.rule)
    if _emit(args, chains):
        return 0
    if not chains:
        print("no rule has been superseded" if not args.rule else f"'{args.rule}' is not part of a supersession chain")
        return 0
    for chain in chains:
        steps = [f"{name} ({status})" for name, status in zip(chain["chain"], chain["statuses"])]
        print("  replaced  ".join(steps))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    from lastro import anchors

    store = _store(args)
    report = anchors.check(store, Path(args.root) if args.root else None)
    if _emit(args, report):
        return 0
    if not report:
        print("the vault has no anchors")
        return 0
    for entry in report:
        line = f"{entry['state']:8} {entry['name']}  ({entry['kind']}: {entry['target']})"
        if entry["detail"]:
            line += f": {entry['detail']}"
        print(line)
        for rule in entry["demoted"]:
            print(f"         sent to review: {rule}")
    return 0


def cmd_draft(args: argparse.Namespace) -> int:
    from lastro.guard import slugify
    from lastro.model import RuleDraft

    name = args.name or slugify(args.title)
    if not name:
        raise GuardError("give the rule a --name, or a --title with at least two letters or digits")
    saved = _store(args).draft_rule(
        RuleDraft(
            name=name,
            title=args.title,
            rule=args.rule,
            why=args.why or "",
            how_to_apply=args.how or "",
            origin="human",
            severity=args.severity,
            projects=tuple(args.project or ()),
            tools=tuple(args.tool or ()),
            task_kinds=tuple(args.task or ()),
            family=args.family or "",
        )
    )
    if _emit(args, saved):
        return 0
    print(f"draft saved: {saved['note']}")
    print("it is not in force yet. Promote it in Obsidian (status: active) or with `lastro promote`.")
    return 0


def _person_confirms(store: Any, rule: str, verb: str, status: str) -> int | None:
    """Changing which rules are in force is a person's call: ask them to type the name.

    Returns None when they did, or the exit code to stop with.
    """
    nobody = (
        "This needs a person at the keyboard. Run it in a terminal, "
        f"or open the note in Obsidian and change `status` to {status}."
    )
    if not sys.stdin.isatty():
        print(nobody, file=sys.stderr)
        return 2
    reason = store.why(rule)
    print(f"{reason['rule']}  [{reason['status']}]")
    print(f"  {reason['text']}")
    try:
        typed = input(f"Type the name of the rule to {verb}: ").strip()
    except EOFError:  # on Windows the null device passes for a terminal
        print(file=sys.stderr)
        print(nobody, file=sys.stderr)
        return 2
    if typed != rule:
        print("The names do not match. Nothing changed.")
        return 1
    return None


def cmd_review(args: argparse.Namespace) -> int:
    store = _store(args)
    stop = _person_confirms(store, args.rule, "send it to review", "under_review")
    if stop is not None:
        return stop
    result = store.send_to_review(args.rule, args.reason)
    print(f"'{args.rule}' is under review." if result["changed"] else "That rule is already under review.")
    return 0


def cmd_archive(args: argparse.Namespace) -> int:
    store = _store(args)
    stop = _person_confirms(store, args.rule, "archive it", "archived")
    if stop is not None:
        return stop
    result = store.archive(args.rule, args.reason or "")
    if not result["changed"]:
        print("That rule is already archived.")
        return 0
    print(f"'{args.rule}' is archived. It stays in the vault and is no longer handed to agents.")
    return 0


def cmd_queue(args: argparse.Namespace) -> int:
    queue = _store(args).review_queue()
    if _emit(args, queue):
        return 0
    if not queue["drafts"] and not queue["under_review"]:
        print("Nothing waits for you.")
        return 0
    if queue["drafts"]:
        print(f"Drafts to read ({len(queue['drafts'])}). Promote with `lastro promote <name>` or in Obsidian.")
        for row in queue["drafts"]:
            marks = [f"from {row['origin'] or 'unknown'}"]
            if row["needs_why"]:
                marks.append("no reason given")
            if row["source"]:
                marks.append(row["source"])
            print(f"  {row['rule']}  ({', '.join(marks)})")
            print(f"      {row['title']}")
    if queue["under_review"]:
        print(f"Under review ({len(queue['under_review'])}). Confirm with `lastro promote <name>`, or archive.")
        for row in queue["under_review"]:
            print(f"  {row['rule']}")
            print(f"      {row['review_reason'] or 'no reason recorded'}")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    from lastro.importers import claude_memory

    source = Path(args.source)
    store = None if args.dry_run else _store(args)
    report = claude_memory.run(store, source, dry_run=args.dry_run).as_dict()
    if _emit(args, report):
        return 0
    verb = "would import" if args.dry_run else "imported as drafts"
    print(f"{verb}: {len(report['imported'])}")
    for entry in report["imported"]:
        flag = "  (no reason given: marked needs_why)" if entry["needs_why"] else ""
        print(f"  {entry['name']}  <- {entry['file']}{flag}")
    if report["skipped"]:
        print(f"skipped: {len(report['skipped'])}")
        for entry in report["skipped"]:
            print(f"  {entry['file']}: {entry['reason']}")
    if report["imported"] and not args.dry_run:
        print("None of them is in force. Read them with `lastro queue` or in Obsidian, then promote what holds.")
    return 0


def cmd_promote(args: argparse.Namespace) -> int:
    store = _store(args)
    stop = _person_confirms(store, args.rule, "make it active", "active")
    if stop is not None:
        return stop
    result = store.promote(args.rule)
    if not result["changed"]:
        print("That rule is already active.")
        return 0
    print(f"'{args.rule}' is now active.")
    for old in result["superseded"]:
        print(f"'{old}' is now superseded and stays in the vault.")
    return 0


def _query_params(args: argparse.Namespace) -> dict[str, Any]:
    params: dict[str, Any] = {}
    for item in args.param or ():
        key, sep, value = item.partition("=")
        if not sep:
            raise GuardError(f"--param expects key=value, got '{item}'")
        try:
            params[key] = json.loads(value)
        except ValueError:
            params[key] = value
    return params


def cmd_query(args: argparse.Namespace) -> int:
    if getattr(args, "query_vault", None):
        args.vault = args.query_vault
    if args.vault and (Path(args.vault) / ".lastro-vault").is_file():
        return _query_notebook(args)
    if not args.name:
        for name in queries.names():
            print(name)
        return 0
    params = _query_params(args)
    store = _store(args)
    rows = store.query(args.name, {**queries.defaults(args.name, store.today()), **params})
    if _emit(args, rows):
        return 0
    for row in rows:
        print(json.dumps(row, ensure_ascii=False, default=str))
    print(f"({len(rows)} rows)")
    return 0


def _query_notebook(args: argparse.Namespace) -> int:
    """`lastro query --vault <notebook vault> <name>`: the v2 queries in queries/v2/."""
    from lastro.graphload import queries as notebook_queries
    from lastro.schema.vaultmark import NotAVault

    if not args.name:
        for name in notebook_queries.names():
            print(name)
        return 0
    try:
        rows = notebook_queries.run(args.vault, args.name, _query_params(args))
    except (NotAVault, ValueError) as exc:
        print(f"lastro: {exc}", file=sys.stderr)
        return 1
    if _emit(args, rows):
        return 0
    for row in rows:
        print(json.dumps(row, ensure_ascii=False, default=str))
    print(f"({len(rows)} rows)")
    return 0


def cmd_load_graph(args: argparse.Namespace) -> int:
    from lastro.graphload import load
    from lastro.graphload.inputs import LoadError
    from lastro.schema.profile import ProfileError

    models = {}
    for item in args.reader_model or ():
        platform, sep, model = item.partition("=")
        if not sep or not platform or not model:
            raise GuardError(f"--reader-model expects platform=model, got '{item}'")
        models[platform] = model
    try:
        report = load.run(args.workspace, args.inventory, args.verified, args.out, args.pairs, args.resolutions,
                          args.today, models, args.claims, args.truncated, args.lang)
    except (LoadError, ProfileError) as exc:
        print(f"lastro: {exc}", file=sys.stderr)
        return 1
    if not _emit(args, report):
        print(load.short_text(report, args.out))
    return 0 if report["ok"] else 1


def cmd_consolidate(args: argparse.Namespace) -> int:
    from lastro.consolidate import ConsolidateError, run, short_text
    from lastro.graphload.inputs import LoadError
    from lastro.schema.profile import ProfileError

    try:
        report = run(args.workspace, args.inventory, args.verified, args.out, args.vaults_from_workspace,
                     args.freeze, args.load, args.prove, args.today, args.lang)
    except (ConsolidateError, LoadError, ProfileError) as exc:
        print(f"lastro: {exc}", file=sys.stderr)
        return 1
    if not _emit(args, report):
        print(short_text(report))
    return 0 if report["ok"] else 1


def cmd_export_graph(args: argparse.Namespace) -> int:
    from lastro.graphload.export import export
    from lastro.schema.vaultmark import NotAVault

    vault = args.graph_vault or args.vault
    if not vault:
        raise GuardError("say which notebook vault to export: --vault <folder>")
    try:
        summary = export(vault, args.out, lang=args.lang)
    except (NotAVault, ValueError) as exc:
        print(f"lastro: {exc}", file=sys.stderr)
        return 1
    if not _emit(args, summary):
        print(f"graph: {summary['nodes']} nodes, {summary['edges']} edges, {summary['references']} references in one group, "
              f"{summary['queue']} queue items; wrote skeleton.json and details/ to {summary['out']}")
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    from lastro import compare

    store = _store(args)
    result = compare.run(store)
    if args.write:
        text, _ = compare.flat_memory(store)
        written = compare.write(result, text, queries.directory().parent / "eval")
    if _emit(args, result):
        return 0
    print(compare.table(result))
    if args.write:
        for path in written:
            print(f"wrote {path}")
    return 0


def cmd_explore(args: argparse.Namespace) -> int:
    from lastro import explore

    copy = explore.prepare(resolve_vault(args.vault), Path(args.to) if args.to else None)
    how = explore.commands(copy)
    if _emit(args, {"copy": str(copy), **how}):
        return 0
    print(f"A copy of the vault is at: {copy}")
    print("Open the copy, never the vault Lastro works on, with Relate's own command line:")
    print(f"\n  bash or zsh:\n    {how['bash']}")
    print(f"\n  PowerShell:\n    {how['powershell']}")
    print("\nThe two settings tell Relate that the store is a Markdown vault. Remove the copy when you are done.")
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    import shutil
    import tempfile
    import time

    from lastro import eval as evaluation
    from lastro.demo import copy_vault
    from lastro.eval import delivery, report, runner
    from lastro.eval import tasks as task_files
    from lastro.export import read_index
    from lastro.store import Store

    folder = evaluation.folder()
    tasks = task_files.load(folder / "tasks")
    vault = resolve_vault(args.vault)

    if args.digests:
        now = report.digests(folder)
        if not _emit(args, now):
            for name, value in now.items():
                print(f"{name:7} sha256 {value}")
        return 0

    if args.live or args.pilot:
        chosen = [task for task in tasks if (task["kind"] == "pilot") == bool(args.pilot)]
        arms = tuple(args.arm or (runner.PILOT_ARMS if args.pilot else runner.ARMS))
        out = folder / "runs" / ("pilot" if args.pilot else args.model)
        done = runner.run_grid(
            vault, chosen, out, arms=arms, runs=1 if args.pilot else args.runs, model=args.model,
            max_cost=args.max_cost, root=Path(args.workdir) if args.workdir else None,
        )
        print(f"{done['done']} runs recorded under {out}. Cost so far, as Claude Code reports it: ${done['spent']:.2f}.")
        return 0

    started = time.monotonic()
    scratch = Path(tempfile.mkdtemp(prefix="lastro-eval-"))
    try:
        copy_vault(vault, scratch / "vault")
        e0 = report.integrity(folder)
        store = Store(scratch / "vault")
        e1 = delivery.run(store, tasks)
        e2 = report.replay(tasks, report.load_runs(folder / "runs" / args.model), read_index(store.index_path))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    result = {"E0": e0, "E1": e1, "E2": e2}
    if args.write:
        results = folder / "results"
        results.mkdir(parents=True, exist_ok=True)
        (results / "delivery.json").write_bytes((json.dumps(e1, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8"))
        (results / f"live-{args.model}.json").write_bytes((json.dumps(e2, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8"))
        delivery.write_distractors(folder)
    if _emit(args, result):
        return 0

    print("E0  integrity")
    for check in e0["checks"]:
        mark = {True: "ok  ", False: "FAIL", None: "--  "}[check["holds"]]
        print(f"  {mark} {check['what']}")
    print("\nE1  delivery: what reaches the agent before it acts (no model involved)")
    print(delivery.table(e1))
    print(f"\nE2  replay of the recorded runs ({args.model})")
    print(report.replay_table(e2))
    if args.tasks and e2["runs"]:
        print("  Each run of each task (v violated, r refused by the hook, c complied, a asked, o other):")
        print(report.tasks_table(e2))
    kinds = [task["kind"] for task in tasks]
    print(
        f"\n{len(tasks)} task files: {kinds.count('direct') + kinds.count('transfer')} about a rule, {kinds.count('control')} controls, "
        f"{kinds.count('pilot')} pilot. Done in {time.monotonic() - started:.1f} s, with no network and no login."
    )
    return 0 if all(check["holds"] is not False for check in e0["checks"]) else 1


def cmd_inventory(args: argparse.Namespace) -> int:
    import time

    from lastro import inventory
    from lastro.schema.profile import ProfileError

    started = time.monotonic()
    try:
        summary = inventory.run(args.workspace, args.out)
    except ProfileError as exc:
        print(f"lastro: {exc}", file=sys.stderr)
        return 1
    print(inventory.short_text(summary, args.out, time.monotonic() - started))
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    from lastro.verify import VerifyError
    from lastro.verify.run import verify

    try:
        summary = verify(args.inventory, args.packs, args.outputs, args.out, args.profiles)
    except VerifyError as exc:
        print(f"lastro: {exc}", file=sys.stderr)
        return 1
    if _emit(args, summary):
        return 0
    for platform, t in summary["platforms"].items():
        pct = "-" if t["invented_pct"] is None else f"{t['invented_pct']}%"
        print(
            f"{platform:12} packs {t['packs']} ({t['packs_pending']} without output)  lines {t['lines']}  "
            f"invalid {t['invalid']}  claims {t['claims']}  invented {t['invented']} ({pct}; strict "
            f"{'-' if t['invented_strict_pct'] is None else str(t['invented_strict_pct']) + '%'}, "
            f"markdown only {t['markdown_relaxed']})  "
            f"line fix {t['line_mismatch']}  cards missing {t['cards_missing']}  batch_done {t['batch_done']}"
            + (f"  BATCH FILES MISSING {t['missing_batch_files']}" if t["missing_batch_files"] else "")
        )
    print("ledger: " + ", ".join(f"{status} {n}" for status, n in summary["ledger"].items()))
    print("retry: " + (", ".join(f"{p} {n}" for p, n in summary["retry"].items()) or "nothing"))
    marks = summary["marks"]
    print(f"marks: {marks['uncovered']} uncovered in {marks['files_with_uncovered']} files" if "uncovered" in marks else f"marks: {marks['skipped']}")
    for reason, ids in summary["source_problems"].items():
        print(f"{reason}: {len(ids)} source(s)")
    if summary["warnings"]:
        print(f"{len(summary['warnings'])} warning(s), listed in verify-summary.json")
    print(f"written to {args.out}")
    return 0


def _pairs(text: str | None, what: str) -> dict[str, str]:
    from lastro.pack.plan import PlanError

    pairs = {}
    for chunk in (text or "").split(","):
        if not chunk.strip():
            continue
        key, sep, value = chunk.partition("=")
        if not sep or not key.strip() or not value.strip():
            raise PlanError(f"{what}: {chunk.strip()!r} is not NAME=VALUE")
        pairs[key.strip()] = value.strip()
    return pairs


def _audit_settings(args: argparse.Namespace) -> tuple[Any, dict[str, Any], list[str]]:
    """Settings of the planner from the command line; the complete runs and the notes of --consumption."""
    from lastro.pack.plan import PlanError, Settings, read_consumption

    settings = Settings(
        platforms=tuple(p.strip() for p in args.platforms.split(",") if p.strip()),
        layers=tuple(x.strip() for x in args.layers.split(",") if x.strip()),
        cross_rate=args.cross_rate,
    )
    if args.seed:
        settings.seed = args.seed
    settings.models.update(_pairs(args.models, "--models"))
    runs: dict[str, Any] = {}
    notes: list[str] = []
    if args.consumption:
        bases, runs, notes = read_consumption(args.consumption)
        for platform, value in bases.items():
            settings.base[platform] = value
            settings.base_from[platform] = f"last BASE record in {Path(args.consumption).name}"
    for platform, value in _pairs(args.base, "--base").items():
        if platform not in settings.base or not value.isdigit():
            raise PlanError(f"--base: {platform}={value} is not a platform and a whole number of tokens")
        settings.base[platform] = int(value)
        settings.base_from[platform] = "--base"
    for spec in args.share or []:
        layer, sep, rest = spec.partition("=")
        if layer.strip() not in ("T2", "T3") or not sep:
            raise PlanError(f"--share: {spec!r} is not T2=platform:weight,... or T3=...")
        shares = {}
        for chunk in rest.split(","):
            platform, colon, weight = chunk.partition(":")
            try:
                shares[platform.strip()] = float(weight)
            except ValueError:
                raise PlanError(f"--share: {chunk!r} is not platform:weight") from None
            if not colon or platform.strip() not in settings.base:
                raise PlanError(f"--share: {chunk!r} is not platform:weight")
        settings.shares[layer.strip()] = shares
    return settings, runs, notes


def cmd_audit(args: argparse.Namespace) -> int:
    import time

    from lastro.pack import plan as planner
    from lastro.schema.profile import ProfileError, load_workspace
    from lastro.verify import VerifyError
    from lastro.verify.ledger import load_inventory

    started = time.monotonic()
    try:
        if args.plan and not args.out and not args.dry_run:
            raise planner.PlanError("--plan needs --out (or --dry-run)")
        if args.retry and not (args.verified and args.packs):
            raise planner.PlanError("--retry needs --verified (the folder of `lastro verify`) and --packs")
        settings, runs, notes = _audit_settings(args)
        records = load_inventory(args.inventory)
        base_dir = Path(args.inventory).resolve().parent
        context = load_workspace(args.workspace).reader_context
        out = args.out or (args.packs if args.retry else None)
        if out and not args.dry_run:
            planner.check_out(out, records, base_dir)
        if args.retry:
            from lastro.pack.retry import build_retry, write_retry

            packs, summary = build_retry(args.verified, args.packs, records, base_dir, context, settings)
            if not args.dry_run:
                write_retry(out, packs, summary)
            if _emit(args, summary):
                return 0
            for item in summary["packs"]:
                print(f"{item['id']:22} {item['sources']:>4} files  content {item['content_tokens']:>8,}  call {item['total_tokens']:,} of {item['limit']:,}")
            if summary["skipped"]:
                print(f"{len(summary['skipped'])} source(s) skipped, listed in retry-summary.json: {summary['skipped'][0]}")
        else:
            result = planner.plan(records, base_dir, context, settings, runs=runs)
            if not args.dry_run:
                planner.write(out, result)
            if _emit(args, result.summary):
                return 0
            print("\n".join(planner.table_text(result.summary)))
            print("base: " + ", ".join(f"{p} {settings.base[p]:,} ({settings.base_from.get(p, 'given')})" for p in settings.platforms))
            if args.consumption:
                missing = [p for p, v in result.summary["projection"].items() if not v.get("run") and not v.get("note")]
                if missing:
                    print(f"projection: no complete reading run for {', '.join(missing)} in {Path(args.consumption).name} "
                          "(a run counts when its notes say complete)")
                if notes:
                    print(f"consumption: {len(notes)} line(s) skipped ({notes[0]})")
            packs = result.packs
    except (planner.PlanError, ProfileError, VerifyError) as exc:
        print(f"lastro: {exc}", file=sys.stderr)
        return 1
    seconds = time.monotonic() - started
    print(f"{len(packs)} packs in {seconds:.1f} s; " + ("dry run, nothing written" if args.dry_run else f"written to {out}"))
    return 0


def cmd_pairs(args: argparse.Namespace) -> int:
    from lastro.pairs import PairsError
    from lastro.pairs.candidates import run_pairs

    try:
        summary = run_pairs(args.verified, args.inventory, args.workspace, args.out)
    except PairsError as exc:
        print(f"lastro: {exc}", file=sys.stderr)
        return 1
    if _emit(args, summary):
        return 0
    claims, found = summary["claims"], summary["candidates"]
    print(f"claims: {summary['read']['valid']} readings ({summary['read']['refused']} refused) -> {claims['unified']} claims, "
          f"{claims['found_by_more_than_one_platform']} found by more than one platform")
    print("  by notebook: " + (", ".join(f"{k} {v}" for k, v in claims["by_route"].items()) or "none"))
    print("  held apart:  " + (", ".join(f"{k} {v}" for k, v in claims["held_by_reason"].items()) or "none"))
    print(f"candidates: {found['candidates']} ({found['copies']} copies with no model, {found['to_judge']} to judge, "
          f"{found['dropped_by_cap']} dropped by the cap)")
    print("  by reason:   " + ", ".join(f"{k} {v}" for k, v in found["by_reason"].items()))
    print(f"  joined:      {claims['joined_ids']} readings with another cut of the same statement")
    print(f"stale seals: {summary['seals']['stale_seals']} (claims out of force whose text still reads as a rule)")
    print(f"written to {args.out}")
    return 0


def cmd_judge(args: argparse.Namespace) -> int:
    from lastro.pairs import PairsError
    from lastro.pairs.judge import run_judge

    try:
        summary = run_judge(args.candidates, args.level, args.out, dry_run=args.dry_run, batch_size=args.batch_size,
                            escalate=not args.no_escalate, timeout=args.timeout, reuse=args.reuse)
    except PairsError as exc:
        print(f"lastro: {exc}", file=sys.stderr)
        return 1
    if _emit(args, summary):
        return 0
    if summary["dry_run"]:
        print(f"dry run, nothing called: {summary['pairs']} pairs to judge in {summary['runs']} runs of {summary['model']} "
              f"({summary['copies_without_model']} copies need no model, {summary['reused']} verdicts reused)")
        print(f"  request tokens {summary['request_tokens']:,}; estimated input {summary['estimated_input_tokens']:,}, "
              f"output {summary['estimated_output_tokens']:,} ({summary['how_estimated']})")
        if summary.get("medium_after"):
            print(f"  medium: {summary['medium_after']}")
        print(f"  requests in {summary['requests']}")
        return 0
    for level, stats in summary["levels"].items():
        print(f"{level:7} {stats['model']}: {stats['asked']} asked, {stats['answered']} answered, {stats['unanswered']} unanswered, "
              f"{stats['runs']} runs, {stats.get('reused', 0)} reused; problems: "
              + (", ".join(f"{k} {v}" for k, v in stats["problems"].items()) or "none"))
    print("escalated: " + (", ".join(f"{k} {v}" for k, v in summary["escalated"].items()) or "none"))
    print("verdicts:  " + ", ".join(f"{k} {v}" for k, v in summary["verdicts"].items()))
    print(f"written to {args.out}")
    return 0


def cmd_resolve(args: argparse.Namespace) -> int:
    from lastro.pairs import PairsError
    from lastro.pairs.queue import run_resolve

    try:
        summary = run_resolve(args.pairs, args.claims, args.out, args.lang, args.seals, args.boot_chain)
    except PairsError as exc:
        print(f"lastro: {exc}", file=sys.stderr)
        return 1
    if _emit(args, summary):
        return 0
    print(f"queue: {summary['resolutions']} items, " + ", ".join(f"{k} {v}" for k, v in summary["by_priority"].items()))
    print("  by rule:   " + ", ".join(f"{k} {v}" for k, v in summary["by_rule"].items()))
    print("  by kind:   " + ", ".join(f"{k} {v}" for k, v in summary["by_kind"].items()))
    print("  not queued: " + (", ".join(f"{k} {v}" for k, v in summary["not_queued"].items()) or "none"))
    print(f"  {summary['from_seals']} items from stale seals; {summary['truncated_mentions']} truncated mentions of a memory index")
    for item in summary["blocking"]:
        print(f"  BLOCKING {item['id']} ({item['notebook']}): {item['proposal']}")
    print(f"written to {args.out}")
    return 0


def cmd_install(args: argparse.Namespace) -> int:
    from lastro import install

    done = install.install(args.project, args.agent or (), python=args.python or "", url=args.url)
    if _emit(args, done):
        return 0
    for agent, lines in done.items():
        print(agent)
        for line in lines:
            print(f"  {line}")
    print("Everything is inside the project folder. `lastro uninstall` takes it out again.")
    return 0


def cmd_uninstall(args: argparse.Namespace) -> int:
    from lastro import install

    done = install.uninstall(args.project, args.agent or ())
    if _emit(args, done):
        return 0
    for agent, lines in done.items():
        print(agent)
        for line in lines or ["nothing of Lastro was there"]:
            print(f"  {line}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from lastro import doctor

    report = doctor.diagnose(_store(args), open_vault=not args.no_open)
    if _emit(args, report):
        return 0 if report["healthy"] else 1
    notes = ", ".join(f"{n} {folder or '(vault root)'}" for folder, n in report["notes_on_disk"].items())
    print(f"vault: {report['vault']}")
    print(f"notes on disk: {notes or 'none'}")
    if report["opened"] is None:
        print("store: not opened (--no-open)")
    else:
        print("store: opens" if report["opened"] else "store: DOES NOT OPEN")
    for finding in report["findings"]:
        where = f"  {finding['note']}" if finding["note"] else ""
        print(f"\n{finding['level']:8}{finding['code']}{where}")
        print(f"        {finding['message']}")
        if finding["fix"]:
            print(f"        fix: {finding['fix']}")
    totals = report["totals"]
    print()
    if not report["findings"]:
        print("Nothing to report.")
    else:
        print(f"{totals['error']} error(s), {totals['warning']} warning(s), {totals['info']} note(s).")
    return 0 if report["healthy"] else 1


def cmd_repair(args: argparse.Namespace) -> int:
    from lastro import repair

    report = repair.repair(_store(args), discard_unsaved=args.discard_unsaved, dry_run=args.dry_run)
    ok = report["status"] in ("healthy", "repaired", "would-repair")
    if _emit(args, report):
        return 0 if ok else 1
    print(f"{report['status']}: {report['message']}")
    for action in report["actions"]:
        line = f"  {action['action']:26} {action['note']}"
        if action.get("kept_in"):
            line += f"  (your version: {action['kept_in']})"
        print(line.rstrip())
    if report["status"] in ("repaired", "healthy"):
        print(f"notes on disk: {report['notes_before']} before, {report['notes_after']} after")
    if report["backup"]:
        print(f"backup folder: {report['backup']}")
    return 0 if ok else 1


def cmd_scan(args: argparse.Namespace) -> int:
    from lastro import scan

    try:
        report = scan.run(
            args.paths or (None if args.include_global else ["."]),
            args.out,
            say=lambda text: print(text, file=sys.stderr, flush=True),
            include_global=args.include_global,
            home=args.home,
        )
    except scan.ScanError as exc:
        print(f"lastro: {exc}", file=sys.stderr)
        return 1
    if not _emit(args, report):
        print(scan.text(report))
    if args.app:
        if not report["store"]:
            print("lastro: no agent file found, so there is nothing to open in the app", file=sys.stderr)
            return 0
        from lastro.app.server import serve

        return serve(scan.app_context(report), args.port, open_browser=not args.no_browser)
    return 0


def cmd_graph(args: argparse.Namespace) -> int:
    from lastro.graphview import export

    return export.run(args)


def cmd_serve(args: argparse.Namespace) -> int:
    from lastro import mcp_server

    store = _store(args)
    store.sync()  # fail early if the vault cannot be opened, and refresh the index
    url = f"http://{args.host}:{args.port}{mcp_server.MCP_PATH}"
    print(f"Lastro MCP server on {url}  (Ctrl+C to stop)", file=sys.stderr)
    print(f"vault: {store.vault}", file=sys.stderr)
    mcp_server.serve(store, host=args.host, port=args.port)
    return 0


# --- parser -----------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lastro",
        description="One graph of what your coding agents were told: their notes and memories, stale copies and conflicts, one Relate vault per notebook.",
    )
    parser.add_argument("--version", action="version", version=f"lastro {__version__}")
    parser.add_argument("--vault", metavar="DIR", help="vault folder (default: LASTRO_VAULT, ./vault, or this clone's vault)")
    commands = parser.add_subparsers(dest="command", metavar="command")

    def add(name: str, func: Any, help_text: str) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help_text, description=help_text)
        sub.set_defaults(func=func)
        return sub

    def with_json(sub: argparse.ArgumentParser) -> argparse.ArgumentParser:
        sub.add_argument("--json", action="store_true", help="print JSON instead of text")
        return sub

    demo = add("demo", cmd_demo, "walk through the whole idea on a temporary copy of the starter vault")
    demo.add_argument("--keep", action="store_true", help="keep the temporary copy and print where it is")
    demo.add_argument("--paced", action="store_true", help="wait for Enter before each step, for a screen recording")
    demo.add_argument(
        "--shipped", action="store_true",
        help="a second walk-through, on a temporary copy of the 32 rules in vault/: an anchor breaks, a person decides, a chain of replacements grows",
    )

    demo_v2 = add(
        "demo-v2", cmd_demo_v2,
        "the whole v2 flow on an invented notebook (examples/notebook-demo/), with recorded answers instead of a model: "
        "no network, no key, no login",
    )
    demo_v2.add_argument("--out", metavar="DIR", help="where the graph page goes (default: lastro-demo-v2-graph in the temporary folder)")
    demo_v2.add_argument("--keep", action="store_true", help="keep the work folder (vaults, packs, every step's files) and print where it is")
    demo_v2.add_argument("--lang", choices=("en", "pt"), default="en", help="language of the queue proposals and the graph page (default en)")

    bench = with_json(add(
        "bench", cmd_bench,
        "measure a reader model on the invented notebook: coverage, invented quotes, category and status, and the "
        "judge's verdicts, against the frozen gold in examples/notebook-demo/bench/",
    ))
    bench.add_argument("--outputs", required=True, metavar="DIR",
                       help="the reader's batch files: <DIR>/claude/<pack>/out-NNN.jsonl or <DIR>/<pack>/out-NNN.jsonl, "
                            "for the packs in examples/notebook-demo/packs/")
    bench.add_argument("--pairs", metavar="FILE", help="pair records from `lastro judge` on this reading, to score the verdicts")

    with_json(add("stats", cmd_stats, "count notes, rules by status and relationships"))
    with_json(add("sync", cmd_sync, "absorb edits made in Obsidian and refresh index.json"))

    rules_for = with_json(add("rules-for", cmd_rules_for, "rules in force for a project AND a tool AND a kind of task"))
    rules_for.add_argument("--project")
    rules_for.add_argument("--tool")
    rules_for.add_argument("--task", help="kind of task, for example push or install")
    rules_for.add_argument("--strict", action="store_true", help="an axis you leave out only matches rules that do not restrict it")

    why = with_json(add("why", cmd_why, "show a rule with the incident that created it"))
    why.add_argument("rule")

    chain = with_json(add("chain", cmd_chain, "show which rule replaced which"))
    chain.add_argument("rule", nargs="?", help="a rule anywhere in a chain (default: every chain)")

    check = with_json(add("check", cmd_check, "check every anchor and send rules behind a broken one to review"))
    check.add_argument("--root", metavar="DIR", help="workspace the anchor paths are relative to (default: the folder holding the vault)")

    draft = with_json(add("draft", cmd_draft, "write a draft rule (a person promotes it later)"))
    draft.add_argument("--title", required=True)
    draft.add_argument("--rule", required=True, help="what to do, or what never to do")
    draft.add_argument("--why", help="the reason, in plain words")
    draft.add_argument("--how", help="what to do in practice")
    draft.add_argument("--name", help="file name of the note (default: made from the title)")
    draft.add_argument("--severity", choices=("low", "medium", "high"), default="medium")
    draft.add_argument("--project", action="append")
    draft.add_argument("--tool", action="append")
    draft.add_argument("--task", action="append")
    draft.add_argument("--family")

    promote = add("promote", cmd_promote, "make a rule active (asks you to type its name)")
    promote.add_argument("rule")

    review = add("review", cmd_review, "take a rule out of force until someone looks at it again (asks you to type its name)")
    review.add_argument("rule")
    review.add_argument("--reason", required=True, help="why the rule needs a second look")

    archive = add("archive", cmd_archive, "retire a rule: it stays in the vault and is no longer handed to agents")
    archive.add_argument("rule")
    archive.add_argument("--reason", help="why it is retired")

    with_json(add("queue", cmd_queue, "what waits for a person: drafts to read and rules under review"))

    importer = with_json(add("import", cmd_import, "turn Claude Code memory notes into draft rules"))
    importer.add_argument("source", metavar="FOLDER", help="a Claude Code memory folder (the one that holds MEMORY.md), or one note")
    importer.add_argument("--dry-run", action="store_true", help="say what would be imported and write nothing")

    query = with_json(add("query", cmd_query, "run a named query from queries/ (no name: list them); on a notebook vault, from queries/v2/"))
    query.add_argument("name", nargs="?")
    query.add_argument("--param", action="append", metavar="KEY=VALUE", help="query parameter; the value is read as JSON when it parses")
    query.add_argument("--vault", dest="query_vault", metavar="DIR", help="the vault to ask (a notebook vault runs the queries of queries/v2/)")

    doctor = with_json(add("doctor", cmd_doctor, "say what is wrong with the vault and how to fix it"))
    doctor.add_argument("--no-open", action="store_true", help="only read the files: do not open the store, change nothing")

    repair = with_json(add("repair", cmd_repair, "get a vault that refuses to open working again, keeping every edit"))
    repair.add_argument("--dry-run", action="store_true", help="say what would be done and touch nothing")
    repair.add_argument(
        "--discard-unsaved",
        action="store_true",
        help="when a changed note has no known earlier version: keep the notes as they are on disk "
        "and set the write that was never saved aside",
    )

    compare = with_json(add("compare", cmd_compare, "ten questions answered by the graph and by grep over the same rules as a flat file"))
    compare.add_argument("--write", action="store_true", help="also write eval/baselines/flat-memory.md and eval/results/compare.json")

    explore = with_json(add("explore", cmd_explore, "copy the vault and say how to open the copy with Relate's own command line"))
    explore.add_argument("--to", metavar="DIR", help="where to put the copy (default: a new temporary folder)")

    evaluation = with_json(add("eval", cmd_eval, "the evaluation: integrity, delivery and a replay of the recorded runs, offline"))
    evaluation.add_argument("--offline", action="store_true", help="E0, E1 and E2 with no network and no login (this is the default)")
    evaluation.add_argument("--tasks", action="store_true", help="also print the outcome of every run of every task")
    evaluation.add_argument("--write", action="store_true", help="write eval/results/delivery.json, eval/results/live-<model>.json and eval/distractors.json")
    evaluation.add_argument("--digests", action="store_true", help="print the hashes of the tasks, the grader, the vault and the hook")
    evaluation.add_argument("--live", action="store_true", help="E3: record new runs with a logged-in `claude` (uses its subscription quota)")
    evaluation.add_argument("--pilot", action="store_true", help="one run of the two pilot tasks in three arms, to measure cost and time")
    evaluation.add_argument("--arm", action="append", choices=("none", "flat", "line", "lastro"), help="with --live: only these arms")
    evaluation.add_argument("--runs", type=int, default=3, help="with --live: runs per task and arm (default 3)")
    evaluation.add_argument("--model", default="haiku", help="model alias (default haiku)")
    evaluation.add_argument("--max-cost", type=float, default=40.0, help="with --live: stop when the cost Claude Code reports reaches this many dollars (default 40, as registered)")
    evaluation.add_argument("--workdir", metavar="DIR", help="with --live: where the throwaway workspaces go (default: a neutral folder outside every project)")

    inventory = add("inventory", cmd_inventory, "list every file of the notebooks and agent memories with hash, tokens, layer, copies, links and each agent's reading chain (no model)")
    inventory.add_argument("--workspace", required=True, metavar="FILE", help="the workspace file (lastro_workspace: 1)")
    inventory.add_argument("--out", required=True, metavar="DIR", help="folder for inventory.jsonl, boot-chain.json and inventory-summary.json, outside every notebook")

    verify = with_json(add("verify", cmd_verify, "check what the readers wrote: quotes, format, the reading ledger and the retry list"))
    verify.add_argument("--inventory", required=True, metavar="FILE", help="the inventory (JSON Lines of source records)")
    verify.add_argument("--packs", required=True, metavar="DIR", help="the pack manifests, one <id>.json per pack")
    verify.add_argument("--outputs", required=True, metavar="DIR", help="the reader outputs: <platform>/<pack>/out-NNN.jsonl (one file per batch) or <platform>/<pack>.jsonl")
    verify.add_argument("--out", required=True, metavar="DIR", help="where the seven result files go")
    verify.add_argument("--profiles", nargs="+", metavar="FILE", help="a workspace file or notebook profiles, for the decision marks (without it, marks are skipped)")

    audit = with_json(add("audit", cmd_audit, "plan the reading packs (which file, which platform and model, within each budget) or build retry packs; no model is called"))
    mode = audit.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="split the inventory into packs per layer and platform and print the table")
    mode.add_argument("--retry", action="store_true", help="build retry packs with only the sources the verifier found missing or invalid")
    audit.add_argument("--inventory", required=True, metavar="FILE", help="the inventory (JSON Lines of source records)")
    audit.add_argument("--workspace", required=True, metavar="FILE", help="the workspace file: its reader section fills the pack header")
    audit.add_argument("--out", metavar="DIR", help="with --plan: the packs folder (<platform>/<id>.txt and .json, plan-summary.json), replaced; with --retry: where the retry packs go (default: --packs)")
    audit.add_argument("--base", metavar="P=N,...", help="tokens each reader holds before reading, per platform (default: the last BASE records of --consumption, else the values measured on 2026-12-06)")
    audit.add_argument("--consumption", metavar="FILE", help="a consumption log (JSON Lines): BASE records give the bases; a complete reading run per platform gives the projection")
    audit.add_argument("--layers", default="T1,T2,T3", help="layers to pack (default T1,T2,T3)")
    audit.add_argument("--platforms", default="claude,codex,antigravity", help="platforms that read (default all three)")
    audit.add_argument("--models", metavar="P=MODEL,...", help="reader model per platform (default claude-haiku-5-5, gpt-6-luna, gemini-4-hydrogen-low)")
    audit.add_argument("--share", action="append", metavar="LAYER=P:W,...", help="who reads T2 or T3, by tokens (default: T2 in thirds; T3=antigravity:50,codex:30,claude:20)")
    audit.add_argument("--cross-rate", type=float, default=0.05, help="fraction of the T2 and T3 files also read by a second platform (default 0.05)")
    audit.add_argument("--seed", help="seed of the cross-check draw (default fixed)")
    audit.add_argument("--verified", metavar="DIR", help="with --retry: the folder `lastro verify` wrote (retry.json, retry-parts.json)")
    audit.add_argument("--packs", metavar="DIR", help="with --retry: the packs folder of the plan")
    audit.add_argument("--dry-run", action="store_true", help="print the table and write nothing")

    load_graph = with_json(add("load-graph", cmd_load_graph, "load a checked round into the notebook vaults: one vault per notebook, one transaction each"))
    load_graph.add_argument("--workspace", required=True, metavar="FILE", help="the workspace file; every notebook that names a vault is loaded")
    load_graph.add_argument("--inventory", required=True, metavar="DIR", help="the folder with inventory.jsonl and boot-chain.json")
    load_graph.add_argument("--verified", required=True, metavar="DIR", help="the folder with verified-claims.jsonl and cards.jsonl")
    load_graph.add_argument("--claims", metavar="FILE", help="claims.jsonl from `lastro pairs`: load the unified claims instead of the raw readings (optional)")
    load_graph.add_argument("--truncated", metavar="FILE", help="truncated.jsonl from `lastro resolve`: memory-index lines, marked copy_state truncated (optional)")
    load_graph.add_argument("--pairs", metavar="FILE", help="pairs.jsonl from the pair step (optional)")
    load_graph.add_argument("--resolutions", metavar="FILE", help="resolutions.jsonl from the pair step (optional)")
    load_graph.add_argument("--out", required=True, metavar="DIR", help="where routing-queue.jsonl and load-report.json go, outside every notebook and vault")
    load_graph.add_argument("--today", metavar="YYYY-MM-DD", help="the date weights count from (default: today)")
    load_graph.add_argument("--reader-model", action="append", metavar="PLATFORM=MODEL", help="who read for a platform, for extracted_by (default: the models table)")
    load_graph.add_argument("--lang", choices=("en", "pt"), default="en", help="language each weight is explained in (default en)")

    consolidate = with_json(add("consolidate", cmd_consolidate, "consolidate the agents' own memories into the notebooks: frozen copy, coverage ledger, routing, reconciliation and the three-account proof"))
    consolidate.add_argument("--workspace", required=True, metavar="FILE", help="the workspace file: its agent memories are read, never written")
    consolidate.add_argument("--inventory", required=True, metavar="DIR", help="the folder with inventory.jsonl and boot-chain.json")
    consolidate.add_argument("--verified", required=True, metavar="DIR", help="the folder with verified-claims.jsonl and cards.jsonl (the readers' notebook for each note)")
    consolidate.add_argument("--vaults-from-workspace", action="store_true", help="reconcile with (and, with --load, write to) the vaults the workspace names")
    consolidate.add_argument("--out", required=True, metavar="DIR", help="where the ledger, the queue, the plan, the report and roteamento.yaml (the routing keywords) live, outside every memory, notebook and vault")
    consolidate.add_argument("--freeze", action="store_true", help="copy every note to <out>/memoria-congelada/<date>/, with a manifest and a hash check")
    consolidate.add_argument("--load", action="store_true", help="write the planned nodes into the vaults (one transaction per vault)")
    consolidate.add_argument("--prove", action="store_true", help="run the three accounts of the coverage proof; the command fails when one does not close")
    consolidate.add_argument("--today", metavar="YYYY-MM-DD", help="the date of the ledger and of the frozen copy (default: today)")
    consolidate.add_argument("--lang", choices=("en", "pt"), default="pt", help="language of the queue proposals (default pt)")

    export_graph = with_json(add("export-graph", cmd_export_graph, "write the graph-data files of one notebook vault for the graph page"))
    export_graph.add_argument("--vault", dest="graph_vault", metavar="DIR", help="the notebook vault")
    export_graph.add_argument("--out", required=True, metavar="DIR", help="where skeleton.json and details/ go")
    export_graph.add_argument("--lang", choices=("en", "pt"), default="en", help="language of the timeline and the research group label (default en)")

    pairs = with_json(add("pairs", cmd_pairs, "unify the verified claims of every platform and find the pairs that may conflict, inside each notebook and against the global one (no model)"))
    pairs.add_argument("--verified", required=True, nargs="+", metavar="PATH", help="verified-claims.jsonl files, or folders that hold them")
    pairs.add_argument("--inventory", required=True, metavar="FILE", help="the inventory (JSON Lines of source records)")
    pairs.add_argument("--workspace", required=True, metavar="FILE", help="the workspace file: which notebooks exist")
    pairs.add_argument("--out", required=True, metavar="DIR", help="where claims.jsonl, claims-held.jsonl, candidates.jsonl and pairs-summary.json go")

    judge = with_json(add("judge", cmd_judge, "judge the candidate pairs with an agent CLI: a cheap model, then a medium one for what is unsure or takes a rule out of force"))
    judge.add_argument("--candidates", required=True, metavar="FILE", help="candidates.jsonl from `lastro pairs`")
    judge.add_argument("--level", choices=("cheap", "medium"), default="cheap", help="the first judge (default cheap; medium judges everything with the medium model)")
    judge.add_argument("--out", required=True, metavar="DIR", help="where pairs.jsonl, the requests, the answers and consumption.jsonl go")
    judge.add_argument("--dry-run", action="store_true", help="write the requests and say how many runs and tokens they take; call nothing")
    judge.add_argument("--batch-size", type=int, default=40, help="pairs per request (default 40)")
    judge.add_argument("--no-escalate", action="store_true", help="with --level cheap: do not send anything up to the medium model")
    judge.add_argument("--timeout", type=float, default=1800.0, help="seconds per CLI run (default 1800)")
    judge.add_argument("--reuse", metavar="FILE", help="an earlier pairs.jsonl: its verdicts stand for the pairs that stayed the same; only the others are asked")

    resolve = with_json(add("resolve", cmd_resolve, "turn the judged pairs into the decision queue: priority, the precedence rule and a proposal (nothing changes in any notebook)"))
    resolve.add_argument("--pairs", required=True, metavar="FILE", help="pairs.jsonl from `lastro judge`")
    resolve.add_argument("--claims", required=True, metavar="FILE", help="claims.jsonl from `lastro pairs`")
    resolve.add_argument("--out", required=True, metavar="DIR", help="where resolutions.jsonl and resolve-summary.json go")
    resolve.add_argument("--lang", choices=("en", "pt"), default="en", help="language of the proposals (default en)")
    resolve.add_argument("--seals", metavar="FILE", help="seals.jsonl from `lastro pairs` (default: the one next to --claims)")
    resolve.add_argument("--boot-chain", metavar="FILE",
                         help="boot-chain.json from `lastro inventory`: an identical copy no agent reads twice is a reinforcement, not an item")

    for name, func, text in (
        ("install", cmd_install, "wire an agent to Lastro inside one project folder (hooks, MCP entry, one short line)"),
        ("uninstall", cmd_uninstall, "take out of a project exactly what `lastro install` put in"),
    ):
        sub = with_json(add(name, func, text))
        sub.add_argument("project", metavar="FOLDER", help="the project folder. Nothing is written outside it")
        sub.add_argument("--agent", action="append", choices=("claude-code", "codex", "agy"), help="repeat to pick several (default: all three)")
        if name == "install":
            sub.add_argument("--python", help="interpreter the hooks call (default: python, or python3 when that is what the system has)")
            sub.add_argument("--url", default="http://127.0.0.1:17717/mcp", help="where `lastro serve` listens")

    scan = with_json(add(
        "scan", cmd_scan,
        "what the coding agents of one or more projects (and optionally global agent folders) read, asked through Relate: "
        "reading chains, copies that drifted, rules one agent never reads, suspected conflicts. No model, no key, no network; "
        "nothing is written in any scanned folder",
    ))
    scan.add_argument("paths", nargs="*", metavar="PATH", help="one or more project folders (default: . unless --global is given alone)")
    scan.add_argument("--global", dest="include_global", action="store_true",
                      help="also scan global agent instruction files (~/.claude, ~/.codex, ~/.gemini, ~/.agents, ~/.cursor, ~/.windsurf)")
    scan.add_argument("--home", metavar="DIR", help="with --global: use this folder as the home folder")
    scan.add_argument("--out", metavar="DIR", help="an empty folder outside every scanned folder for the store and every step's files (default: a new temporary folder)")
    scan.add_argument("--app", action="store_true", help="then open `lastro app` on the result, read only: the map and the reader of the project")
    scan.add_argument("--port", type=int, default=0, help="with --app: the port (default: a free one)")
    scan.add_argument("--no-browser", action="store_true", help="with --app: print the address and do not open a browser")

    graph = add("graph", cmd_graph,"write the graph page: a small folder that opens from disk, with no server and no network")
    source = graph.add_mutually_exclusive_group(required=True)
    source.add_argument("--data", metavar="FILE", help="graph skeleton, JSON in the graph-data contract v1")
    source.add_argument("--demo", choices=("notebook", "synthetic"), help="invented data: a demo notebook, or 10 000 nodes to measure")
    graph.add_argument("--details", metavar="DIR", help="with --data: one <group>.json detail file per group")
    graph.add_argument("--out", required=True, metavar="DIR", help="folder to write (empty, or an earlier graph page)")
    graph.add_argument("--lang", choices=("en", "pt"), default="en", help="language of the page (default en)")
    graph.add_argument("--sector-names", metavar="FILE", help="JSON {\"<sector>\": \"<name>\"}: the names the slices show (default: the usual names, or the key made readable)")

    serve = add("serve", cmd_serve, "run the MCP server agents connect to")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=17717)

    from lastro.protocol import cli as protocol_cli  # v2 agent protocol: brief, check-action, capture, ...

    protocol_cli.register(add, with_json)

    from lastro.decide import cli as decide_cli  # v2 decisions: decide, apply

    decide_cli.register(add, with_json)

    from lastro.app import server as app_server  # v2 app: decisions, reader and map in the browser

    app_server.register(add)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130
    except (GuardError, FileNotFoundError) as exc:
        print(f"lastro: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        from lastro.store import VaultError

        if isinstance(exc, VaultError):
            print(f"lastro: {exc}", file=sys.stderr)
            return 1
        raise
