"""`lastro consolidate`: gather the inputs, run the steps, write what comes out.

    lastro consolidate --workspace W --inventory DIR --verified DIR --vaults-from-workspace --out DIR
                       [--freeze] [--load] [--prove] [--today YYYY-MM-DD] [--lang pt|en]

Writes to `--out` (outside every memory, notebook and vault):

    cobertura.csv            the ledger: one row per note (contracts.COVERAGE_COLUMNS)
    ambiguas.csv             the notes no rule could route: a person decides
    resolucoes.jsonl         the queue items (`resolution` records: conflict, newer_memory)
    plano.jsonl              what each vault would receive: notes, nodes (with the texts), links
    relatorio.json           counts, the MEMORY.md cut, the freeze, the load and the proof
    memoria-congelada/...    with --freeze (see freeze.py)
    prova.json               with --prove (see prove.py)

By default nothing is written anywhere else. `--load` writes the plan into
the vaults, one transaction per vault.
"""

from __future__ import annotations

import csv
import json
import re
import time
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from lastro.consolidate import ConsolidateError
from lastro.consolidate import build as build_mod
from lastro.consolidate import freeze as freeze_mod
from lastro.consolidate import notes as notes_mod
from lastro.consolidate import prove as prove_mod
from lastro.consolidate import route as route_mod
from lastro.consolidate.reconcile import VaultView, read_vault
from lastro.graphload import inputs as inputs_mod
from lastro.graphload import load as load_mod
from lastro.pairs.candidates import plain
from lastro.schema.contracts import COVERAGE_COLUMNS
from lastro.schema.profile import load_profile, load_workspace
from lastro.store import VaultError

AMBIGUOUS = "ambiguas.csv"
RESOLUTIONS = "resolucoes.jsonl"
REPORT = "relatorio.json"


def _check_out(out: Path, roots: list[tuple[str, Path]]) -> None:
    target = out.resolve()
    for name, root in roots:
        root = root.resolve()
        if target == root or root in target.parents:
            raise ConsolidateError(f"the output folder {target.as_posix()} is inside {name} ({root.as_posix()}); pick a folder outside every memory, notebook and vault")


def _aliases(ws: Any) -> tuple[str, ...]:
    text = ws.reader_context.get("owner_aliases", "") or ws.reader_context.get("owner", "")
    found = []
    for item in text.split(","):
        words = " ".join(re.findall(r"[a-z0-9]+", plain(item)))
        if words and words not in found:
            found.append(words)
    return tuple(found)


def _write_csv(path: Path, columns: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _write_plan(path: Path, built: build_mod.Built) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        def put(item: dict[str, Any]) -> None:
            handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")

        for entry in built.entries:
            put({"kind": "note", "path": entry.note.ref, "sid": entry.note.sid, "sha256": entry.note.sha256,
                 "notebook": entry.notebook, "label": entry.label, "situation": entry.situation, "node": entry.node,
                 "node_vaults": entry.node_vaults, "text_node": entry.text_node, "text_vaults": entry.text_vaults,
                 "target_ref": entry.target_ref, "route": entry.route.method, "why": entry.outcome.why if entry.outcome else entry.reason})
        for vault in sorted(built.plans):
            plan = built.plans[vault]
            for label in sorted(plan.nodes):
                for name in sorted(plan.nodes[label]):
                    put({"kind": "node", "vault": vault, "label": label, "name": name, "props": plan.nodes[label][name]})
            for (rel_type, from_label, to_label, _key), rows in sorted(plan.links.items()):
                for ident in sorted(rows, key=repr):
                    put({"kind": "link", "vault": vault, "type": rel_type, "from": f"{from_label}/{ident[0]}",
                         "to": f"{to_label}/{ident[1]}", "props": rows[ident]})
        for vault in sorted(built.existing):
            for ref in sorted(built.existing[vault]):
                put({"kind": "existing", "vault": vault, "ref": ref})


def _load(built: build_mod.Built, vaults: dict[str, Path]) -> dict[str, Any]:
    report: dict[str, Any] = {}
    for name in sorted(built.plans):
        plan = built.plans[name]
        if not plan.nodes and not plan.links:
            continue
        started = time.perf_counter()
        try:
            writer = load_mod._open_vault(vaults[name], name)
            with writer.session() as session:
                load_mod.write_plan(session, plan)
            report[name] = {"ok": True, "seconds": round(time.perf_counter() - started, 3),
                            "nodes": plan.count_nodes(), "links": plan.count_links()}
        except Exception as exc:  # noqa: BLE001 - one vault failing must not stop the others
            report[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    return report


def run(
    workspace: str | Path,
    inventory_dir: str | Path,
    verified_dir: str | Path,
    out: str | Path,
    vaults_from_workspace: bool = False,
    freeze: bool = False,
    load: bool = False,
    prove: bool = False,
    today: str | None = None,
    lang: str = "pt",
) -> dict[str, Any]:
    started = time.perf_counter()
    today = today or date.today().isoformat()
    ws = load_workspace(workspace)
    vaults = {e.name: e.vault for e in ws.all_notebooks() if e.vault is not None} if vaults_from_workspace else {}
    if load and not vaults:
        raise ConsolidateError("--load writes into the vaults the workspace names: add --vaults-from-workspace")
    out = Path(out)
    roots = [(f"agent memory {m.name}", m.path) for m in ws.agent_memory] + [(f"the vault of {n}", p) for n, p in vaults.items()]
    for entry in ws.all_notebooks():
        try:
            roots.append((f"notebook {entry.name}", load_profile(entry.profile).root))
        except (OSError, ValueError):
            pass
    _check_out(out, roots)
    out.mkdir(parents=True, exist_ok=True)

    notebooks = {e.name for e in ws.all_notebooks()}
    config = route_mod.load_config(out / route_mod.ROUTING_FILE, notebooks, {m.name for m in ws.agent_memory})
    inventory_dir, verified_dir = Path(inventory_dir), Path(verified_dir)
    data = inputs_mod.read(inventory_dir / "inventory.jsonl", inventory_dir / "boot-chain.json",
                           verified_dir / "verified-claims.jsonl", verified_dir / "cards.jsonl")
    notes, walked = notes_mod.collect(ws)

    frozen_summary = freeze_mod.freeze(notes, out, today) if freeze else None
    frozen = freeze_mod.frozen_index(out)

    readers: dict[str, Counter[str]] = {}
    for entry in data.claims:
        readers.setdefault(entry["claim"]["source"], Counter())[entry["claim"]["notebook"]] += 1
    routes = {
        note.ref: route_mod.route_note(note, config, readers.get(note.sid, Counter()),
                                       (data.cards.get(note.sid) or {}).get("card", {}).get("notebook"))
        for note in notes
    }

    views: dict[str, VaultView] = {}
    vault_problems: dict[str, str] = {}
    for name, path in sorted(vaults.items()):
        try:
            views[name] = read_vault(path)
        except (VaultError, ValueError, OSError, RuntimeError) as exc:
            views[name] = VaultView()
            vault_problems[name] = f"{type(exc).__name__}: {exc}"
    global_vault = ws.global_notebook.name if ws.global_notebook and ws.global_notebook.name in vaults else None
    ctx = build_mod.Context(
        vaults=sorted(vaults), global_vault=global_vault,
        canon={n: v.canon for n, v in views.items()}, names={n: v.names for n, v in views.items()},
        foreign={n: v.foreign for n, v in views.items()}, decided={n: v.decided for n, v in views.items()},
        sources=data.sources, frozen=frozen, today=today, lang=lang, aliases=_aliases(ws),
    )
    built = build_mod.build(notes, routes, ctx)

    rows = sorted((e.row(today) for e in built.entries), key=lambda r: r["path"])
    _write_csv(out / prove_mod.LEDGER, COVERAGE_COLUMNS, rows)
    ambiguous = [
        {"path": e.note.ref, "sha256": e.note.sha256, "agent": e.note.agent, "note_kind": e.note.note_kind,
         "title": e.note.title[:160], "why": e.route.why(), "frozen_copy": e.target_ref}
        for e in built.entries if e.reason == "ambiguous"
    ]
    _write_csv(out / AMBIGUOUS, ("path", "sha256", "agent", "note_kind", "title", "why", "frozen_copy"), ambiguous)
    with open(out / RESOLUTIONS, "w", encoding="utf-8", newline="\n") as handle:
        for record in built.resolutions:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    _write_plan(out / prove_mod.PLAN, built)

    load_report = _load(built, vaults) if load else None
    proof = None
    if prove:
        texts = None
        if load_report is not None:
            loaded = {n: vaults[n] for n, r in load_report.items() if r.get("ok")}
            texts = prove_mod.read_vault_texts(loaded)
            for name in built.plans:  # a vault with nothing planned holds nothing to prove
                texts.setdefault(name, {})
        proof = prove_mod.check(out, ws, texts)

    def count(key: Any) -> dict[str, int]:
        return dict(sorted(Counter(key(e) for e in built.entries).items()))

    report = {
        "version": 1, "today": today, "workspace": ws.source.as_posix(), "out": out.resolve().as_posix(),
        "routing_file": config.source.as_posix() if config.source else None,
        "memories": walked, "notes": len(notes),
        "by_memory": count(lambda e: e.note.memory),
        "by_notebook": count(lambda e: e.notebook or "(none)"),
        "by_situation": count(lambda e: e.situation),
        "by_notebook_and_situation": count(lambda e: f"{e.notebook or '(none)'}/{e.situation}"),
        "by_label": count(lambda e: e.label or "(none)"),
        "by_route": count(lambda e: e.route.method),
        "archived_by_reason": dict(sorted(Counter(e.reason for e in built.entries if e.reason).items())),
        "outcomes": count(lambda e: (e.outcome.queue or e.outcome.situation) if e.outcome else "-"),
        "ambiguous": len(ambiguous),
        "queue": {"items": len(built.resolutions),
                  "by_kind": dict(sorted(Counter(r["resolution_kind"] for r in built.resolutions).items())),
                  "by_priority": dict(sorted(Counter(r["priority"] for r in built.resolutions).items()))},
        "memory_index": built.index,
        "vaults_read": {n: len(v.canon) for n, v in views.items()}, "vault_problems": vault_problems,
        "planned": {n: {"nodes": p.count_nodes(), "links": p.count_links()} for n, p in sorted(built.plans.items())},
        "freeze": frozen_summary, "load": load_report,
        "proof": None if proof is None else {
            "ok": proof["ok"], "read_back_from_vaults": proof["read_back_from_vaults"],
            "notes_equal_rows": {k: proof["notes_equal_rows"][k] for k in ("ok", "origin", "rows")},
            "every_row_has_destination": {k: proof["every_row_has_destination"][k] for k in ("ok", "rows", "with_node", "archived_with_text", "failures")},
            "every_sentence_kept": {k: proof["every_sentence_kept"][k] for k in ("ok", "notes", "sentences", "failures")},
        },
        "ok": (proof is None or proof["ok"]) and (load_report is None or all(r["ok"] for r in load_report.values()))
              and not (frozen_summary and frozen_summary["mismatches"]),
        "seconds": round(time.perf_counter() - started, 3),
    }
    (out / REPORT).write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return report


def short_text(report: dict[str, Any]) -> str:
    lines = [f"consolidate: {report['notes']} notes in {len(report['memories'])} agent memories, {report['seconds']} s, today {report['today']}"]
    if not report["routing_file"]:
        lines.append(f"  routing:    no {route_mod.ROUTING_FILE} in the output folder: routed by the readers alone")
    lines.append("  notebooks:  " + ", ".join(f"{k} {v}" for k, v in report["by_notebook"].items()))
    lines.append("  situation:  " + ", ".join(f"{k} {v}" for k, v in report["by_situation"].items()))
    lines.append("  routed by:  " + ", ".join(f"{k} {v}" for k, v in report["by_route"].items()))
    lines.append(f"  ambiguous:  {report['ambiguous']} (listed in {AMBIGUOUS})")
    queue = report["queue"]
    lines.append(f"  queue:      {queue['items']} item(s) " + ", ".join(f"{k} {v}" for k, v in {**queue['by_kind'], **queue['by_priority']}.items()))
    for item in report["memory_index"]:
        lines.append(f"  {item['path']}: {item['lines']} of {item['max_lines']} lines, {item['bytes']:,} of {item['max_bytes']:,} bytes "
                     f"({item['lines_left']} lines and {item['bytes_left']:,} bytes before the cut); {item['links']} links, "
                     f"{len(item['links_broken'])} broken, {item['notes_not_indexed']} notes not in the index")
    for name, problem in report["vault_problems"].items():
        lines.append(f"  vault {name}: not read ({problem}); its notes were not reconciled")
    if report["freeze"]:
        f = report["freeze"]
        lines.append(f"  frozen:     {f['files']} notes, {f['bytes']:,} bytes in {f['folder']} "
                     f"({'already there' if f['reused'] else 'new'}), {f['verified']} checked by hash"
                     + (f", {len(f['mismatches'])} MISMATCHED" if f["mismatches"] else ""))
    if report["load"] is not None:
        for name, item in report["load"].items():
            lines.append(f"  load {name}: " + ("ok, " + ", ".join(f"{n} {k}" for k, n in item["nodes"].items()) if item["ok"] else f"FAILED: {item['error']}"))
    if report["proof"] is not None:
        p = report["proof"]
        one, two, three = p["notes_equal_rows"], p["every_row_has_destination"], p["every_sentence_kept"]
        mark = {True: "ok", False: "FAILED"}
        lines.append(f"  proof 1:    {mark[one['ok']]}: {one['origin']} notes at the origin, {one['rows']} rows")
        lines.append(f"  proof 2:    {mark[two['ok']]}: {two['with_node']} with a node, {two['archived_with_text']} archived with the text, {two['failures']} without")
        lines.append(f"  proof 3:    {mark[three['ok']]}: {three['sentences']} sentences of {three['notes']} notes, {three['failures']} missing")
    lines.append(f"wrote {prove_mod.LEDGER}, {AMBIGUOUS}, {RESOLUTIONS}, {prove_mod.PLAN}, {REPORT}"
                 + (f", {prove_mod.PROOF}" if report["proof"] is not None else "") + f" to {report['out']}")
    return "\n".join(lines)
