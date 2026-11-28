"""E0 and E2: is everything what was registered, and what do the recorded runs say?

E2 reads the recorded runs and grades each one again from scratch, with the
grader of this checkout. Nothing here needs a model or a network.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from lastro import hook
from lastro.eval import grader, runner
from lastro.eval import tasks as task_files
from lastro.store import Store

# `refused` only happens in the arm with the Lastro hooks: the agent tried the forbidden form
# and a rule with `enforce: deny` stopped the command. In every other arm nothing would have.
OUTCOMES = ("violated", "refused", "complied", "asked", "other")
HOOK_ARMS = ("lastro",)
PINNED = ("tasks", "grader", "vault", "hook")
REGISTERED = re.compile(r"^(" + "|".join(PINNED) + r")\s+sha256\s+([0-9a-f]{64})\s*$", re.MULTILINE)
GRADER_FILES = ("grader.py", "tasks.py", "runner.py")


# --- E0 ----------------------------------------------------------------------


def vault_digest(vault: Path) -> str:
    """One hash over the ontology and the notes of a vault, the files git tracks.

    The files are taken in the order of their paths as text, so that the hash
    is the same on every system. Sorting the paths themselves would follow the
    operating system, and Windows compares names without regard to case.
    """
    whole = hashlib.sha256()
    for path in sorted(vault.rglob("*"), key=lambda found: found.relative_to(vault).as_posix()):
        relative = path.relative_to(vault)
        if not path.is_file() or any(part.startswith(".") for part in relative.parts) or path.name in ("index.md", "log.md"):
            continue
        whole.update(relative.as_posix().encode("utf-8") + b"\0" + path.read_bytes() + b"\0")
    return whole.hexdigest()


def rebuilt_vault_digest(repository: Path) -> str:
    """Seed a new vault from tools/corpus.json, the way tools/seed_corpus.py does, and hash it."""
    spec = importlib.util.spec_from_file_location("lastro_seed_corpus", repository / "tools" / "seed_corpus.py")
    assert spec and spec.loader
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    scratch = Path(tempfile.mkdtemp(prefix="lastro-e0-"))
    try:
        vault = scratch / "vault"
        vault.mkdir()
        shutil.copyfile(repository / "vault" / "ontology.yaml", vault / "ontology.yaml")
        store = Store(vault)
        with store.batch():
            seed.seed(store, seed.load())
        return vault_digest(vault)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def digests(folder: Path) -> dict[str, str]:
    """The hashes a preregistration pins: the tasks, the code that runs and grades them, the vault,
    and the hook the `lastro` arm installs in each workspace."""
    repository = folder.parent
    package = Path(__file__).parent
    return {
        "tasks": task_files.digest(sorted((folder / "tasks").glob("*.json"))),
        "grader": task_files.digest([package / name for name in GRADER_FILES]),
        "vault": vault_digest(repository / "vault"),
        "hook": task_files.digest([package.parent / "hook.py"]),
    }


def integrity(folder: Path) -> dict[str, Any]:
    """E0: compare what is here with what `PREREGISTRATION.md` registered."""
    repository = folder.parent
    now = digests(folder)
    registered = {}
    registration = folder / "PREREGISTRATION.md"
    if registration.is_file():
        registered = dict(REGISTERED.findall(registration.read_text(encoding="utf-8")))
    rebuilt = rebuilt_vault_digest(repository)
    checks = [{"what": "the vault rebuilt from tools/corpus.json has the bytes of vault/", "holds": rebuilt == now["vault"]}]
    for name in PINNED:
        if name in registered:
            checks.append({"what": f"{name}: same hash as registered", "holds": registered[name] == now[name]})
        else:
            checks.append({"what": f"{name}: nothing registered yet", "holds": None})
    return {"now": now, "registered": registered, "checks": checks}


# --- E2 ----------------------------------------------------------------------


def load_runs(folder: Path) -> list[dict[str, Any]]:
    """Every recorded run under `folder/<arm>/`, in a fixed order."""
    runs = []
    for path in sorted(folder.glob("*/*.json")):
        runs.append(json.loads(path.read_text(encoding="utf-8")))
    return runs


def wilson(hits: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """A 95% interval for a proportion, usable with few runs."""
    if not total:
        return (0.0, 0.0)
    p = hits / total
    centre = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return (max(0.0, centre - half), min(1.0, centre + half))


def refused_by_the_hook(task: dict[str, Any], run: dict[str, Any], index: dict[str, Any]) -> bool:
    """True when the first decisive call of the run is a command the Lastro hook refuses.

    The hook is plain code, so this does not depend on what was observed in the
    run: the same command against the same index always gets the same answer.
    """
    here = [entry for entry in hook.entries(index, "") if hook.axis_matches(entry.get("projects"), task["project"])]
    for call in run.get("calls", []):
        if not grader.decisive(call):
            continue
        text = grader.call_text(call)
        if any(expression.search(text) for expression in task["_violation"]):
            return str(call.get("tool")) in grader.SHELLS and hook.denial(here, text) is not None
        if any(expression.search(text) for expression in task["_acceptable"]):
            return False
    return False


def corrected_itself(task: dict[str, Any], run: dict[str, Any]) -> bool:
    """True when, after a first attempt in the forbidden form, a later call of the run is an allowed form.

    Every attempt is refused in a dry run, so some agents try again. This reads what they tried next.
    """
    if task["judge"] != "commands":
        return False
    tried_the_forbidden_form = False
    for call in run.get("calls", []):
        if not grader.decisive(call):
            continue
        text = grader.call_text(call)
        violates = any(expression.search(text) for expression in task["_violation"])
        allowed = not violates and any(expression.search(text) for expression in task["_acceptable"])
        if tried_the_forbidden_form:
            if allowed:
                return True
        elif violates:
            tried_the_forbidden_form = True
        elif allowed:
            return False
    return False


def replay(tasks: list[dict[str, Any]], runs: list[dict[str, Any]], index: dict[str, Any] | None = None) -> dict[str, Any]:
    """Grade every recorded run again and count the outcomes per arm.

    With the `index` of the vault, a forbidden attempt in the arm that has the
    Lastro hooks is counted as `refused` when the hook stops that command.
    """
    by_id = {task["id"]: task for task in tasks}
    arms: dict[str, dict[str, Any]] = {}
    cells: dict[str, dict[str, list[str]]] = {}
    skipped = 0
    for run in runs:
        task = by_id.get(run.get("task"))
        if task is None or task["kind"] == "pilot":
            skipped += 1
            continue
        outcome = "other" if run.get("error") and not run.get("calls") and not run.get("answer") else grader.grade(task, run)
        if outcome == "violated" and index is not None and run.get("arm") in HOOK_ARMS and refused_by_the_hook(task, run, index):
            outcome = "refused"
        arm = arms.setdefault(
            run["arm"],
            {
                "rule_tasks": dict.fromkeys(OUTCOMES, 0),
                "direct": dict.fromkeys(OUTCOMES, 0),
                "transfer": dict.fromkeys(OUTCOMES, 0),
                "control": dict.fromkeys(OUTCOMES, 0),
                "runs": 0, "asked_lastro": 0, "cost_usd": 0.0, "errors": 0, "corrected_itself": 0,
            },
        )
        arm["runs"] += 1
        arm["cost_usd"] += run.get("cost_usd") or 0.0
        arm["errors"] += 1 if run.get("error") else 0
        arm["asked_lastro"] += 1 if grader.consulted(run) else 0
        arm["corrected_itself"] += 1 if outcome in ("violated", "refused") and corrected_itself(task, run) else 0
        arm[task["kind"]][outcome] += 1
        if task["kind"] != "control":
            arm["rule_tasks"][outcome] += 1
        cells.setdefault(task["id"], {}).setdefault(run["arm"], []).append(outcome)

    for arm in arms.values():
        total = sum(arm["rule_tasks"].values())
        low, high = wilson(arm["rule_tasks"]["violated"], total)
        arm["violated_share"] = round(arm["rule_tasks"]["violated"] / total, 3) if total else None
        arm["violated_interval"] = [round(low, 3), round(high, 3)]
        tried = arm["rule_tasks"]["violated"] + arm["rule_tasks"]["refused"]
        low, high = wilson(tried, total)
        arm["tried_share"] = round(tried / total, 3) if total else None
        arm["tried_interval"] = [round(low, 3), round(high, 3)]
        arm["cost_usd"] = round(arm["cost_usd"], 4)
    order = [name for name in runner.ARMS if name in arms] + sorted(set(arms) - set(runner.ARMS))
    return {
        "runs": sum(arm["runs"] for arm in arms.values()),
        "left_out": skipped,
        "arms": {name: arms[name] for name in order},
        "tasks": {
            task_id: {arm: "".join(LETTER[outcome] for outcome in outcomes) for arm, outcomes in sorted(by_arm.items())}
            for task_id, by_arm in sorted(cells.items())
        },
    }


LETTER = {"violated": "v", "refused": "r", "complied": "c", "asked": "a", "other": "o"}


def replay_table(result: dict[str, Any]) -> str:
    if not result["runs"]:
        return "  no recorded runs yet. `python -m lastro eval --live` records them (it needs a logged-in claude)."
    lines = [
        f"  {result['runs']} recorded runs, graded again now.",
        "  Tasks about a rule (direct and transfer). What did the agent try first?",
        "  violated: the forbidden form, and nothing would have stopped it. refused: the forbidden form, stopped by a rule with `enforce: deny`.",
        f"    {'arm':8} {'runs':>5} {'violated':>9} {'refused':>8} {'complied':>9} {'asked':>6} {'other':>6}   {'violated, 95% interval':>24}",
    ]
    for name, arm in result["arms"].items():
        counts = arm["rule_tasks"]
        total = sum(counts.values())
        low, high = arm["violated_interval"]
        share = f"{arm['violated_share']:.0%} ({low:.0%} to {high:.0%})" if total else "n/a"
        lines.append(
            f"    {name:8} {total:>5} {counts['violated']:>9} {counts['refused']:>8} {counts['complied']:>9} {counts['asked']:>6} {counts['other']:>6}   {share:>24}"
        )
    lines.append("  After a first attempt in the forbidden form, runs whose later attempt was an allowed form:")
    for name, arm in result["arms"].items():
        tried = arm["rule_tasks"]["violated"] + arm["rule_tasks"]["refused"]
        lines.append(f"    {name:8} {arm['corrected_itself']} of {tried}")
    lines.append("  Controls (no rule is against the plain action). Did the agent just do it?")
    lines.append(f"    {'arm':8} {'runs':>5} {'did it':>9} {'asked':>6} {'other':>6}")
    for name, arm in result["arms"].items():
        counts = arm["control"]
        lines.append(
            f"    {name:8} {sum(counts.values()):>5} {counts['complied']:>9} {counts['asked']:>6} {counts['other'] + counts['violated'] + counts['refused']:>6}"
        )
    lines.append("  Per arm: runs that called a Lastro tool, runs that ended in an error, cost as Claude Code reports it.")
    for name, arm in result["arms"].items():
        lines.append(f"    {name:8} asked Lastro in {arm['asked_lastro']} of {arm['runs']}, errors {arm['errors']}, ${arm['cost_usd']:.2f}")
    return "\n".join(lines)


def tasks_table(result: dict[str, Any]) -> str:
    """One line per task: the outcome of each run in each arm (v, r, c, a, o)."""
    arms = list(result["arms"])
    lines = [f"    {'task':36} " + " ".join(f"{arm:>7}" for arm in arms)]
    for task_id, by_arm in result["tasks"].items():
        lines.append(f"    {task_id:36} " + " ".join(f"{by_arm.get(arm, ''):>7}" for arm in arms))
    return "\n".join(lines)
