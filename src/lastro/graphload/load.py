"""Load a round into the notebook vaults: one vault per notebook, one transaction per vault.

    python -m lastro load-graph --workspace workspace.yaml --inventory DIR --verified DIR \\
        [--claims claims.jsonl] [--pairs pairs.jsonl] [--resolutions resolutions.jsonl] \\
        [--truncated truncated.jsonl] --out DIR [--today YYYY-MM-DD] [--lang en|pt]

`--inventory` holds inventory.jsonl and boot-chain.json (B1); `--verified`
holds verified-claims.jsonl and cards.jsonl (B2a). `--claims` takes the
unified claims of `lastro pairs` instead of the raw readings (one node per
unified claim; the ids it absorbed resolve to it in pairs and resolutions);
`--truncated` marks the memory-index lines `lastro resolve` found. Every notebook of the
workspace that names a `vault` gets one; a folder that does not exist yet is
created as an empty vault (`init_vault`), any other folder must pass
`require_vault`. Writes to `--out`:

    routing-queue.jsonl   claims no vault can take yet (agent memory, no vault)
    load-report.json      what was read, skipped and written, per vault, with times

A vault that fails is left as it was (its transaction is rolled back) and the
others still load; the report says which one and why.
"""

from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path
from typing import Any

from lastro.graphload import inputs as inputs_mod
from lastro.graphload import plan as plan_mod
from lastro.graphload.inputs import LoadError
from lastro.graphload.vault import VaultWriter
from lastro.schema import MODELS_TABLE
from lastro.schema.profile import load_profile, load_workspace
from lastro.schema.vaultmark import init_vault

NODE_ORDER = ("Source", "Agent", "Project", "Tool", "TaskKind", "Rule", "Decision", "State", "Memory", "Reference", "Resolution")
LINK_ORDER = ("MENTIONED_IN", "LOADS", "CITES", "APPLIES_TO", "SUPERSEDES", "CONFLICTS_WITH", "FROM_SOURCE", "ABOUT")

EXISTING_CLAIMS = (
    "MATCH (n) WHERE labels(n)[0] IN ['Rule', 'Decision', 'Memory', 'State'] "
    "RETURN labels(n)[0] AS label, n.name AS name, n.quote AS quote"
)
EXISTING_RESOLUTIONS = "MATCH (q:Resolution) RETURN q.name AS name, q.status AS status"


def reader_models(overrides: dict[str, str] | None = None) -> dict[str, str]:
    """The reader model of each platform, from the models table, for `extracted_by`."""
    table = json.loads(MODELS_TABLE.read_text(encoding="utf-8"))["models"]
    models = {}
    for model, info in sorted(table.items()):
        if info.get("role") == "reader":
            models.setdefault(info["platform"], model)
    models.update(overrides or {})
    return models


def write_plan(session: Any, plan: plan_mod.Plan) -> None:
    """Write a plan in a fixed order: nodes by label, then links by type."""
    labels = [label for label in NODE_ORDER if plan.nodes.get(label)] + sorted(set(plan.nodes) - set(NODE_ORDER))
    for label in labels:
        rows = plan.nodes[label]
        if rows:
            session.merge_nodes(label, sorted(rows.items()))
    order = {name: i for i, name in enumerate(LINK_ORDER)}
    for link_key in sorted(plan.links, key=lambda k: (order.get(k[0], 99), k)):
        rel_type, from_label, to_label, key = link_key
        rows = plan.links[link_key]
        if rows:
            session.link(rel_type, from_label, to_label, [(i[0], i[1], rows[i]) for i in sorted(rows, key=repr)], key)


def _check_out(out: Path, roots: list[tuple[str, Path]]) -> None:
    target = out.resolve()
    for name, root in roots:
        root = root.resolve()
        if target == root or root in target.parents:
            raise LoadError(f"the output folder {target.as_posix()} is inside {name} ({root.as_posix()}); pick a folder outside every notebook and vault")


def _open_vault(path: Path, notebook: str) -> VaultWriter:
    if not path.exists() or (path.is_dir() and not any(path.iterdir())):
        init_vault(path, notebook)
    writer = VaultWriter(path)
    if writer.notebook != notebook:
        raise LoadError(f"{path} is the vault of notebook '{writer.notebook}', not '{notebook}'")
    return writer


def load_vault(path: Path, notebook: str, routed: list[plan_mod.Routed], data: inputs_mod.Inputs,
               today: str, models: dict[str, str], lang: str = "en") -> dict[str, Any]:
    """Plan and write one vault in one transaction. Returns what was written."""
    started = time.perf_counter()
    writer = _open_vault(path, notebook)
    with writer.session() as session:
        existing = session.read(EXISTING_CLAIMS)
        resolutions = {row["name"]: row["status"] for row in session.read(EXISTING_RESOLUTIONS)}
        planned = plan_mod.plan_vault(notebook, routed, data, today, models, existing, resolutions, lang=lang)
        write_plan(session, planned)
    return {
        "vault": path.as_posix(), "ok": True, "seconds": round(time.perf_counter() - started, 3),
        "nodes": planned.count_nodes(), "links": planned.count_links(),
        "notes": dict(sorted(planned.notes.items())), "links_refused": planned.refused[:50],
    }


def run(
    workspace: str | Path,
    inventory_dir: str | Path,
    verified_dir: str | Path,
    out: str | Path,
    pairs: str | Path | None = None,
    resolutions: str | Path | None = None,
    today: str | None = None,
    models: dict[str, str] | None = None,
    claims: str | Path | None = None,
    truncated: str | Path | None = None,
    lang: str = "en",
) -> dict[str, Any]:
    """Load a round into every vault of the workspace. Returns the report (also written to --out).

    `claims`: the unified claims of `lastro pairs` (claims.jsonl), placed instead of the raw readings.
    `truncated`: the memory-index lines of `lastro resolve` (truncated.jsonl), marked `copy_state: truncated`.
    `lang` (en or pt) is the language the weight of each claim is explained in (`weight_why`).
    """
    started = time.perf_counter()
    ws = load_workspace(workspace)
    vaults = {entry.name: entry.vault for entry in ws.all_notebooks() if entry.vault is not None}
    if not vaults:
        raise LoadError(f"{ws.source}: no notebook names a vault, so there is nowhere to load")
    roots = [(m.name, m.path) for m in ws.agent_memory] + [(f"the vault of {n}", p) for n, p in vaults.items()]
    for entry in ws.all_notebooks():
        try:
            roots.append((entry.name, load_profile(entry.profile).root))
        except (OSError, ValueError):
            pass  # a profile that cannot be read cannot hold the output folder either
    out = Path(out)
    _check_out(out, roots)
    inventory_dir, verified_dir = Path(inventory_dir), Path(verified_dir)
    data = inputs_mod.read(
        inventory_dir / "inventory.jsonl", inventory_dir / "boot-chain.json",
        verified_dir / "verified-claims.jsonl", verified_dir / "cards.jsonl", pairs, resolutions, claims, truncated,
    )
    today = today or date.today().isoformat()
    models = reader_models(models)
    routed, queue = plan_mod.route(data.claims, data.sources, vaults)
    report: dict[str, Any] = {
        "version": 1, "today": today, "workspace": ws.source.as_posix(), "reader_models": models,
        "claims_from": "unified" if claims is not None else "verified", "absorbed_ids": len(data.merged),
        "inputs": data.summary(), "routing_queue": len(queue), "vaults": {},
    }
    for notebook in sorted(vaults):
        try:
            report["vaults"][notebook] = load_vault(vaults[notebook], notebook, routed[notebook], data, today, models, lang)
        except Exception as exc:  # noqa: BLE001 - one vault failing must not stop the others
            report["vaults"][notebook] = {"vault": vaults[notebook].as_posix(), "ok": False,
                                          "error": f"{type(exc).__name__}: {exc}"}
    report["ok"] = all(v["ok"] for v in report["vaults"].values())
    report["seconds"] = round(time.perf_counter() - started, 3)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "routing-queue.jsonl", "w", encoding="utf-8", newline="\n") as handle:
        for item in queue:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    (out / "load-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return report


def short_text(report: dict[str, Any], out: str | Path) -> str:
    lines = [f"load: {report['seconds']} s, today {report['today']}"]
    skipped = report["inputs"]["skipped_total"]
    lines.append(f"  inputs:  {skipped} record(s) skipped" + (" (listed in load-report.json)" if skipped else ""))
    for name, vault in report["vaults"].items():
        if not vault["ok"]:
            lines.append(f"  {name}: FAILED, nothing written: {vault['error']}")
            continue
        nodes = ", ".join(f"{n} {label}" for label, n in vault["nodes"].items())
        links = ", ".join(f"{n} {kind}" for kind, n in vault["links"].items())
        lines.append(f"  {name}: {vault['seconds']} s; {nodes}; {links}")
    lines.append(f"  routing queue: {report['routing_queue']} claim(s) wait for a notebook")
    lines.append(f"wrote routing-queue.jsonl and load-report.json to {Path(out).as_posix()}")
    return "\n".join(lines)
