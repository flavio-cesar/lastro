"""check: before an action, the rules in force and the blocking items it touches.

    lastro check-action --workspace FILE [--notebook N] [--project P] [--command | --phrase] "ACTION"

The action is a command (`git push --force`) or a sentence ("publish the page
on the public server"); `match.looks_like_command` tells them apart unless the
caller says. How an action touches a claim is in `match`.

Verdicts and exit codes:

    deny      a claim in force says `enforce: deny ...` and the command matches   exit 3
    blocked   an open blocking item of the queue touches the action: two rules in
              force disagree about it, or it is public or irreversible            exit 3
    warn      claims in force touch the action (listed with file and line)        exit 0
    clear     nothing in force touches it                                         exit 0

Only claims in force count (a draft, a superseded or an archived claim never
warns), and a claim scoped to other projects stays out when a project is
given. The check only reads: the vault is opened read-only.
"""

from __future__ import annotations

from typing import Any

from lastro.protocol import match
from lastro.protocol.context import Target

EXIT_CLEAR = 0
EXIT_BLOCKED = 3
MAX_WARNINGS = 8
STRENGTH = {"deny": 0, "scope": 1, "command": 2, "words": 3}


def _entry(claim: match.Claim, why: str) -> dict[str, Any]:
    return {
        "name": claim.name, "category": claim.category, "text": claim.text, "where": claim.where(),
        "weight": claim.weight, "why": why, "enforce": claim.enforce,
    }


def run(target: Target, action_text: str, project: str | None = None, as_command: bool | None = None,
        notebook: match.Notebook | None = None) -> dict[str, Any]:
    """Check one action. Returns the verdict, the exit code and what it touched."""
    text = (action_text or "").strip()
    if not text:
        raise ValueError("give the action to check: a command or a sentence")
    if notebook is None and not target.loaded:
        return {"notebook": target.notebook, "verdict": "clear", "exit_code": EXIT_CLEAR, "action": {"text": text},
                "denies": [], "blocking": [], "warnings": [], "message": "nothing to check: the vault was never loaded"}
    nb = notebook or match.read_notebook(target.vault)
    action = match.read_action(text, nb, as_command)
    project_name, _ = match.resolve_scope(project, "Project", nb)
    touched: dict[str, str] = {}
    denies, warnings = [], []
    for claim in nb.claims:
        if not claim.in_force or not match.in_project(claim, project_name):
            continue
        why = match.touches(claim, action)
        if not why:
            continue
        touched[claim.name] = why
        (denies if why.startswith("deny") else warnings).append(_entry(claim, why))
    warnings.sort(key=lambda e: (STRENGTH[e["why"].split(":")[0]], -(e["weight"] or 0), e["name"]))
    blocking = []
    for item in match.blocking_touched(nb, action, touched):
        blocking.append({
            "name": item["name"], "kind": item["kind"], "proposal": item["proposal"], "rule_applied": item["rule_applied"],
            "status": item["status"], "why": item["why"],
            "claims": [{"name": c.name, "text": c.text, "where": c.where(), "status": c.status} for c in item["claims"]],
        })
    verdict = "deny" if denies else "blocked" if blocking else "warn" if warnings else "clear"
    result = {
        "notebook": target.notebook, "verdict": verdict,
        "exit_code": EXIT_BLOCKED if verdict in ("deny", "blocked") else EXIT_CLEAR,
        "action": {"text": text, "as_command": action.as_command, "tools": sorted(action.tools),
                   "task_kinds": sorted(action.kinds), "project": project_name},
        "denies": denies, "blocking": blocking, "warnings": warnings,
    }
    result["message"] = render(result)
    return result


def render(result: dict[str, Any], max_warnings: int = MAX_WARNINGS) -> str:
    lines = []
    for entry in result["denies"]:
        lines.append(f"DENIED by `{entry['name']}`: {entry['text']}" + (f" ({entry['where']})" if entry["where"] else ""))
        lines.append(f"  the rule says: {entry['enforce']}")
    for item in result["blocking"]:
        lines.append(f"BLOCKED: open blocking item `{item['name']}` ({item['kind']}) touches this action. Ask the owner first.")
        lines.append(f"  proposal: {item['proposal']}")
        for claim in item["claims"]:
            lines.append(f"  - `{claim['name']}` ({claim['status']}): {claim['text']}" + (f" ({claim['where']})" if claim["where"] else ""))
    warnings = result["warnings"]
    if warnings:
        lines.append("In force and about this action:")
        for entry in warnings[:max_warnings]:
            where = f" ({entry['where']})" if entry["where"] else ""
            lines.append(f"- {entry['category']} `{entry['name']}`: {entry['text']}{where} [{entry['why']}]")
        if len(warnings) > max_warnings:
            lines.append(f"(+{len(warnings) - max_warnings} more: `lastro check-action --json` lists them)")
    if not lines:
        lines.append("clear: no rule in force and no blocking item touches this action")
    return "\n".join(lines)
