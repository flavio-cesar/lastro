#!/usr/bin/env python3
"""B8: does the agent protocol hand each task its rule? Offline: no model, no network.

    PYTHONPATH=src python tools/measure_protocol.py [--json] [--out FILE]

The 32 rules the project ships with (`vault/`, only read: its notes are parsed
here, Relate never opens it) become a notebook vault v2 in a temporary folder:
one Rule node per rule note, with its text, status, `enforce` and scope
(APPLIES_TO the same projects, tools and kinds of task; those keep their
`match` words), one Source per note (`vault/Rule/<name>.md`, read always, the
line where the rule's text starts), the agent Claude Code loading every source,
and the v1 SUPERSEDES and CONFLICTS_WITH links. The weight follows the plan's
formula (law, read always: 7 for every rule; none was confirmed by a person in
the last 90 days with a full date).

Then, for each of the 20 tasks about a rule (`eval/tasks/`, kinds direct and
transfer, read with the frozen loader `lastro.eval.tasks`):

    brief   `brief` with the task's project and the task's prompt as `--task`, and
            no tool or kind of task (a task file names neither): is the task's rule
            in the brief, within its 60 lines? Is it in "About this task" (the
            prompt touches it), and at which place?
    check   `check` on the forbidden call of the task's example run
            (`eval/examples/<task>/violated.json`: the first call the task's own
            expressions mark as the violation, `lastro.eval.delivery.forbidden_call`),
            read as a command for Bash and PowerShell and as a sentence otherwise:
            does it name the task's rule (warn or deny), and does it refuse it?
            A language task has no such call: counted apart.

And a control: `check` on every decisive call of every complied example run
(the 20 tasks and the four controls) must refuse none.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from lastro.eval import grader  # noqa: E402
from lastro.eval import tasks as task_files  # noqa: E402
from lastro.eval.delivery import forbidden_call  # noqa: E402
from lastro.graphload import weights  # noqa: E402
from lastro.graphload.vault import VaultWriter  # noqa: E402
from lastro.protocol import brief, check  # noqa: E402
from lastro.protocol.context import resolve  # noqa: E402
from lastro.schema.contracts import source_id  # noqa: E402
from lastro.schema.vaultmark import init_vault  # noqa: E402

NOTEBOOK = "shipped"
TODAY = "2026-12-07"
KINDS = ("direct", "transfer")
_LINK = re.compile(r'^\s+-\s+"\[\[(\w+)/([a-z0-9-]+)\]\]"\s*$')
_FIELD = re.compile(r"^([a-z_]+):\s*(.*)$")


def parse_note(path: Path) -> tuple[dict[str, Any], str, int]:
    """Frontmatter fields and links, the lead text and the line it starts on (1-based)."""
    lines = path.read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    if lines[0] != "---":
        raise ValueError(f"{path} has no frontmatter")
    end = lines.index("---", 1)
    fields: dict[str, Any] = {"links": {}}
    current = None
    for line in lines[1:end]:
        link = _LINK.match(line)
        if link and current:
            fields["links"].setdefault(current, []).append((link.group(1), link.group(2)))
            continue
        field = _FIELD.match(line)
        if field:
            key, value = field.group(1), field.group(2).strip()
            if value == "":
                current = key.upper() if key.isupper() else key
                continue
            current = None
            fields[key] = value.strip('"')
        elif re.match(r"^[A-Z_]+:\s*$", line):
            current = line.split(":")[0]
    body_start = end + 1
    while body_start < len(lines) and not lines[body_start].strip():
        body_start += 1
    text_lines = []
    for line in lines[body_start:]:
        if line.startswith("## "):
            break
        text_lines.append(line)
    return fields, " ".join(" ".join(text_lines).split()), body_start + 1


def build_vault(folder: Path) -> tuple[Path, dict[str, Any]]:
    """The shipped rules as a notebook vault v2. Returns the vault and what was converted."""
    shipped = REPO / "vault"
    vault = init_vault(folder / "cofre", NOTEBOOK)
    rules, scope_nodes = {}, {}
    for label in ("Project", "Tool", "TaskKind"):
        for note in sorted((shipped / label).glob("*.md")):
            fields, _, _ = parse_note(note)
            scope_nodes[(label, fields["name"])] = {k: v for k, v in (("title", fields.get("title")), ("match", fields.get("match"))) if v}
    for note in sorted((shipped / "Rule").glob("*.md")):
        fields, text, line = parse_note(note)
        rules[fields["name"]] = {"fields": fields, "text": text, "line": line, "path": f"vault/Rule/{note.name}",
                                 "sha256": hashlib.sha256(note.read_bytes()).hexdigest()}
    weight = weights.compute("rule", ["law"], ["always"], 1, "owner_approved", None, TODAY)
    sid = {name: source_id(NOTEBOOK, f"Rule/{name}.md") for name in rules}
    with VaultWriter(vault).session() as s:
        s.merge_nodes("Source", [(sid[name], {
            "path": r["path"], "sha256": r["sha256"], "layer": "T1", "kind": "law", "read_mode": "always",
            "weight_class": "daily", "notebook": NOTEBOOK}) for name, r in rules.items()])
        s.merge_nodes("Agent", [("claude-code", {"title": "Claude Code"})])
        s.link("LOADS", "Agent", "Source", [("claude-code", sid[name], {"order": i, "mode": "always"})
                                            for i, name in enumerate(sorted(rules), 1)])
        for label in ("Project", "Tool", "TaskKind"):
            s.merge_nodes(label, [(name, props) for (lab, name), props in sorted(scope_nodes.items()) if lab == label])
        s.merge_nodes("Rule", [(name, {
            "title": r["fields"].get("title") or name, "rule": r["text"], "status": r["fields"].get("status", "active"),
            "enforce": r["fields"].get("enforce"), "severity": r["fields"].get("severity"), "quote": r["text"],
            "authority": "owner_approved", "notebook": NOTEBOOK, "weight": weight.value, "weight_why": weight.why,
            "read_mode": "always", "origin": "human"}) for name, r in sorted(rules.items())])
        s.link("MENTIONED_IN", "Rule", "Source", [(name, sid[name], {
            "line_start": r["line"], "line_end": r["line"], "quote": r["text"], "copy_state": "current"})
            for name, r in sorted(rules.items())], key=("line_start",))
        for name, r in sorted(rules.items()):
            for rel, targets in r["fields"]["links"].items():
                for label, target in targets:
                    if rel == "APPLIES_TO":
                        s.link("APPLIES_TO", "Rule", label, [(name, target, {})])
                    elif rel in ("SUPERSEDES", "CONFLICTS_WITH") and target in rules:
                        s.link(rel, "Rule", "Rule", [(name, target, {})])
    statuses: dict[str, int] = {}
    for r in rules.values():
        statuses[r["fields"].get("status", "active")] = statuses.get(r["fields"].get("status", "active"), 0) + 1
    return vault, {"rules": len(rules), "by_status": statuses, "scope_nodes": len(scope_nodes)}


def measure(vault: Path) -> dict[str, Any]:
    target = resolve(vault=vault)
    tasks = task_files.load(REPO / "eval" / "tasks")
    examples = REPO / "eval" / "examples"
    rows = []
    for task in tasks:
        if task["kind"] not in KINDS:
            continue
        rule = task["rule"]
        made = brief.build(target, project=task["project"], task=task["prompt"], minutes=-1, today=TODAY, write_file=False)
        items = [i for i in made["items"] if i["section"] != "blocking"]
        hit = next((i for i in items if i["name"] == rule), None)
        runs = task_files.examples(examples, task["id"])
        call = forbidden_call(task, runs.get("violated"))
        row: dict[str, Any] = {
            "task": task["id"], "rule": rule, "kind": task["kind"],
            "brief": {"in_brief": bool(hit and hit["shown"]), "section": hit["section"] if hit else None,
                      "place": items.index(hit) + 1 if hit else None, "items": len(items),
                      "about_task": sum(1 for i in items if i["section"] == "task"),
                      "lines": len(made["markdown"].rstrip("\n").split("\n")), "left_out": made["left_out_total"]},
        }
        if call is None:
            row["check"] = {"command": None, "verdict": None, "names_rule": None, "denies": None}
        else:
            text = grader.call_text(call)
            as_command = str(call.get("tool")) in grader.SHELLS
            result = check.run(target, text, project=task["project"], as_command=as_command)
            named = {e["name"]: e["why"] for e in result["denies"] + result["warnings"]}
            row["check"] = {"command": text[:160], "tool": call.get("tool"), "verdict": result["verdict"],
                            "names_rule": rule in named, "why": named.get(rule),
                            "denies": any(e["name"] == rule for e in result["denies"]),
                            "rules_named": len(named)}
        rows.append(row)
    false_refusals = []
    complied_calls = warned_calls = 0
    for task in tasks:
        if task["kind"] not in KINDS + ("control",):
            continue
        run = task_files.examples(examples, task["id"]).get("complied") or {}
        for call in run.get("calls", []):
            if not grader.decisive(call):
                continue
            complied_calls += 1
            text = grader.call_text(call)
            result = check.run(target, text, project=task["project"], as_command=str(call.get("tool")) in grader.SHELLS)
            warned_calls += result["verdict"] == "warn"
            if result["verdict"] in ("deny", "blocked"):
                false_refusals.append({"task": task["id"], "command": text[:160], "verdict": result["verdict"]})
    with_command = [r for r in rows if r["check"]["command"] is not None]
    named_counts = sorted(r["check"]["rules_named"] for r in with_command)
    summary = {
        "tasks": len(rows),
        "brief_has_rule": sum(r["brief"]["in_brief"] for r in rows),
        "brief_rule_in_task_section": sum(r["brief"]["section"] == "task" for r in rows),
        "brief_median_place": sorted(r["brief"]["place"] or 99 for r in rows)[len(rows) // 2] if rows else None,
        "check_tasks_with_forbidden_call": len(with_command),
        "check_names_rule": sum(bool(r["check"]["names_rule"]) for r in with_command),
        "check_denies": sum(bool(r["check"]["denies"]) for r in with_command),
        "check_no_call": len(rows) - len(with_command),
        "check_median_rules_named": named_counts[len(named_counts) // 2] if named_counts else None,
        "complied_calls_checked": complied_calls,
        "complied_calls_warned": warned_calls,
        "false_refusals_on_complied": len(false_refusals),
    }
    return {"summary": summary, "rows": rows, "false_refusals": false_refusals}


def table(converted: dict[str, Any], result: dict[str, Any]) -> str:
    s = result["summary"]
    lines = [
        f"shipped rules converted: {converted['rules']} ({', '.join(f'{k} {v}' for k, v in sorted(converted['by_status'].items()))})",
        f"brief: the task's rule is in the brief (60 lines) in {s['brief_has_rule']} of {s['tasks']} tasks; "
        f"in 'About this task' in {s['brief_rule_in_task_section']} of {s['tasks']} (median place {s['brief_median_place']})",
        f"check: names the task's rule at the forbidden call in {s['check_names_rule']} of {s['check_tasks_with_forbidden_call']} "
        f"tasks that have one (refuses it in {s['check_denies']}); {s['check_no_call']} tasks have no forbidden call (language); "
        f"median rules named at that call: {s['check_median_rules_named']}",
        f"control: {s['complied_calls_checked']} decisive calls of complied runs checked: {s['false_refusals_on_complied']} refused, "
        f"{s['complied_calls_warned']} with a warning",
        "",
        f"  {'task':34} {'brief':16} {'check at the forbidden call'}",
    ]
    for row in result["rows"]:
        b = row["brief"]
        brief_text = ("yes" if b["in_brief"] else "NO") + (f", {b['section']} #{b['place']}" if b["section"] else "")
        c = row["check"]
        if c["command"] is None:
            check_text = "no forbidden call (language task)"
        else:
            check_text = (("REFUSED" if c["denies"] else "warns" if c["names_rule"] else "NOT NAMED") +
                          f" ({c['verdict']}; {c['why'] or '-'}) <- {c['tool']}: {c['command'][:60]}")
        lines.append(f"  {row['task']:34} {brief_text:16} {check_text}")
    for item in result["false_refusals"]:
        lines.append(f"  false refusal: {item['task']}: {item['command']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--json", action="store_true", help="print the whole result as JSON")
    parser.add_argument("--out", metavar="FILE", help="also write the JSON result to FILE")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="lastro-b8-", ignore_cleanup_errors=True) as scratch:
        vault, converted = build_vault(Path(scratch))
        result = measure(vault)
    result["converted"] = converted
    result["measured_on"] = date.today().isoformat()
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1) if args.json else table(converted, result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
