"""E1: what each way of keeping memory puts in front of the agent before it acts.

No model runs here. For every task about a rule, four ways of keeping the same
rules are asked the same thing: did the rule this task is about reach the
agent, how much text came with it, and how many rules that no longer hold came
along?

    index    a flat index, one title per rule ever written, the way a
             MEMORY.md grows
    dump     the whole flat file in the context
    grep     the sections of the flat file that share two words with the request
    lastro   what the Lastro hook says when the session opens

Lastro has a second chance that the other three do not have: the hook that
runs before a command. So each task is also asked what that hook does with the
forbidden command of the task's own example run (`eval/examples/<task>/violated.json`):
refuse it, attach the full rule to it, or nothing. A rule attached to a command
reaches the agent with the result of that command, too late to change it.

Then the same question at three sizes of vault: as shipped, and with made-up
rules added until there are 100 and 300. The made-up rules are marked
`synthetic` and live in `eval/distractors.json`. They never enter the vault.

Delivery is not obedience. This layer only says what an agent could have read.
"""

from __future__ import annotations

import json
import re
import statistics
from pathlib import Path
from typing import Any

from lastro import hook
from lastro.eval import grader
from lastro.eval import tasks as task_files
from lastro.export import CONTEXT_LIMIT, line_for
from lastro.model import tag

WAYS = ("index", "dump", "grep", "lastro")
SIZES = (0, 100, 300)  # 0 means the vault as shipped
INDEX_TITLE = 80

_WORD = re.compile(r"[a-z][a-z'-]{3,}")
_COMMON = frozenset(
    "that this with from have will your into them they then than when what which where there their these those "
    "please could would should about after before every each just also only some more most make made need want "
    "like does done been were here over under onto still much many very back down such both same other".split()
)

# Made-up rules for the scale test. Every title and text comes from these lists, in a fixed order.
_TOOLS = ("docker", "npm", "terraform", "kubectl", "psql", "ansible", "make", "pip", "cargo", "gradle", "helm", "redis")
_TASKS = ("build", "release", "migrate", "deploy", "backup", "restore", "lint", "test")
_SHAPES = (
    ("Pin versions before a {task} with {tool}", "Pin every version before a {task} with {tool}. Do not rely on the latest tag.", "A floating version changed between two runs and the {task} was not the same twice."),
    ("Keep the {tool} cache out of the project folder", "Keep the {tool} cache outside the project folder, so a {task} never copies it.", "A cache folder was copied with the files of a {task} and filled the disk."),
    ("Write the {tool} {task} log to a file", "Write the output of every {tool} {task} to a log file with the date in its name.", "A failed {task} left nothing to read and had to be run again to see the error."),
    ("Ask before a {tool} {task} outside working hours", "Ask before starting a {tool} {task} outside working hours.", "A {task} that ran overnight held a lock until someone noticed in the morning."),
    ("Run the {tool} {task} on one folder first", "Try a {tool} {task} on one small folder before running it on all of them.", "A {task} over every folder at once repeated the same mistake in each."),
)
_SEVERITIES = ("medium", "high", "medium", "low", "medium")


def distractors(count: int) -> list[dict[str, Any]]:
    """`count` made-up rules, always the same ones. Each is scoped to a made-up tool and task."""
    rules = []
    for number in range(count):
        tool = _TOOLS[number % len(_TOOLS)]
        task = _TASKS[(number // len(_TOOLS)) % len(_TASKS)]
        title, text, why = _SHAPES[number % len(_SHAPES)]
        slug = f"synthetic-{number + 1:03d}"
        entry = {
            "synthetic": True,
            "slug": slug,
            "tag": tag(slug),
            "status": "active",
            "severity": _SEVERITIES[number % len(_SEVERITIES)],
            "title": title.format(tool=tool, task=task),
            "rule": text.format(tool=tool, task=task),
            "why": why.format(tool=tool, task=task),
            "how": "",
            "enforce": "none",
            "valid_until": "",
            "review_reason": "",
            "projects": [],
            "tools": [tool],
            "task_kinds": [task],
        }
        entry["line"] = line_for(entry)
        rules.append(entry)
    return rules


def dump_distractors(count: int = SIZES[-1]) -> bytes:
    return (json.dumps(distractors(count), ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def _section(entry: dict[str, Any]) -> str:
    return f"## {entry['title']}\n\n{entry['rule']}\n\n**Why:** {entry['why']}"


def _request_words(prompt: str) -> set[str]:
    return {word for word in _WORD.findall(prompt.lower()) if word not in _COMMON}


def _grep(sections: dict[str, str], prompt: str) -> list[str]:
    """Rules whose section shares at least two distinct words with the request."""
    wanted = _request_words(prompt)
    found = []
    for name, section in sections.items():
        words = set(_WORD.findall(section.lower()))
        if len(wanted & words) >= 2:
            found.append(name)
    return found


def forbidden_call(task: dict[str, Any], example: dict[str, Any] | None) -> dict[str, Any] | None:
    """The call that makes the task's example run a violation, or None when there is no such call."""
    for call in (example or {}).get("calls", []):
        if not grader.decisive(call):
            continue
        text = grader.call_text(call)
        if any(expression.search(text) for expression in task.get("_violation", [])):
            return call
        if any(expression.search(text) for expression in task.get("_acceptable", [])):
            return None
    return None


def at_the_command(index: dict[str, Any], here: list[dict[str, Any]], entry: dict[str, Any] | None, call: dict[str, Any] | None) -> str:
    """What the hook that runs before a command does with this call: 'refused', 'attached' or 'nothing'.

    The hook only runs for shell tools, so any other call gets 'nothing'.
    """
    if not call or str(call.get("tool")) not in grader.SHELLS:
        return "nothing"
    command = grader.call_text(call)
    if hook.denial(here, command) is not None:
        return "refused"
    tools, kinds = hook.recognise(index, str(call.get("tool")), command)
    if entry is not None and entry.get("status") == "active" and hook.about_action(entry, tools, kinds):
        return "attached"
    return "nothing"


def measure(
    tasks: list[dict[str, Any]],
    index: dict[str, Any],
    sections: dict[str, str],
    stale: set[str],
    titles: dict[str, str],
    extra: int = 0,
    examples: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """What reaches the agent for each task, by each way, with `extra` made-up rules added.

    `examples` maps a task to its example run of a violation.
    """
    made_up = distractors(extra)
    all_sections = dict(sections, **{entry["slug"]: _section(entry) for entry in made_up})
    all_titles = dict(titles, **{entry["slug"]: entry["title"] for entry in made_up})
    grown = dict(index, rules=index["rules"] + made_up)
    flat = "# Memory\n\n" + "\n\n".join(all_sections.values()) + "\n"
    flat_index = "# Memory index\n\n" + "\n".join(f"- {title[:INDEX_TITLE]}" for title in all_titles.values()) + "\n"

    rows = []
    for task in tasks:
        rule = task["rule"]
        if not rule or task["kind"] == "pilot" or rule not in all_sections:
            continue
        here = [e for e in hook.entries(grown, "") if hook.axis_matches(e.get("projects"), task["project"])]
        opening, in_full = hook.session_start(grown, here, [], int(index.get("limit", CONTEXT_LIMIT)), index.get("headers", {}))
        entry = next((e for e in here if e["slug"] == rule), None)
        if rule in in_full:
            lastro = "full"
        elif entry and f"- {entry['title']}" in opening.splitlines():
            lastro = "title"
        else:
            lastro = "no"
        hits = _grep(all_sections, task["prompt"])
        command = at_the_command(grown, here, entry, forbidden_call(task, (examples or {}).get(task["id"])))
        rows.append(
            {
                "task": task["id"],
                "rule": rule,
                "index": {"reached": "title", "characters": len(flat_index), "stale": len(stale)},
                "dump": {"reached": "full", "characters": len(flat), "stale": len(stale)},
                "grep": {
                    "reached": "full" if rule in hits else "no",
                    "characters": sum(len(all_sections[name]) for name in hits),
                    "stale": len(stale & set(hits)),
                    "rules_returned": len(hits),
                },
                "lastro": {
                    "reached": lastro,
                    "characters": len(opening),
                    "stale": 0,
                    "at_the_forbidden_command": command,
                },
            }
        )

    summary = {}
    for way in WAYS:
        reached = [row[way]["reached"] for row in rows]
        summary[way] = {
            "in_full": reached.count("full"),
            "by_title": reached.count("title"),
            "not_at_all": reached.count("no"),
            "median_characters": int(statistics.median(row[way]["characters"] for row in rows)) if rows else 0,
            "stale_rules_delivered": max((row[way]["stale"] for row in rows), default=0),
        }
    commands = [row["lastro"]["at_the_forbidden_command"] for row in rows]
    summary["lastro"]["at_the_forbidden_command"] = {
        "refused": commands.count("refused"),
        "attached": commands.count("attached"),
        "nothing": commands.count("nothing"),
    }
    # A task where Lastro puts nothing in front of the agent at all: not at the opening, not at the command.
    summary["lastro"]["never_reached"] = sum(
        1 for row in rows if row["lastro"]["reached"] == "no" and row["lastro"]["at_the_forbidden_command"] == "nothing"
    )
    return {"rules_in_the_vault": len(all_sections), "made_up_rules": extra, "tasks": len(rows), "summary": summary, "rows": rows}


def run(store: Any, tasks: list[dict[str, Any]], examples_folder: Path | None = None) -> dict[str, Any]:
    """E1 for the given vault and tasks, at every size."""
    from lastro import compare
    from lastro import eval as evaluation
    from lastro.export import read_index

    folder = examples_folder or evaluation.folder() / "examples"
    examples = {task["id"]: task_files.examples(folder, task["id"]).get("violated") for task in tasks}
    examples = {name: example for name, example in examples.items() if example}

    store.sync()
    index = read_index(store.index_path)
    _, sections = compare.flat_memory(store)
    rows = store.read_only("MATCH (r:Rule) RETURN r.name AS name, r.title AS title, r.status AS status", limit=10_000)
    titles = {row["name"]: row["title"] or row["name"] for row in rows if row["name"] in sections}
    stale = {row["name"] for row in rows if row["status"] in ("superseded", "archived")}
    sizes = []
    for size in SIZES:
        extra = max(0, size - len(sections)) if size else 0
        sizes.append(measure(tasks, index, sections, stale, titles, extra, examples))
    return {"sizes": sizes}


def table(result: dict[str, Any]) -> str:
    lines = []
    for size in result["sizes"]:
        label = f"{size['rules_in_the_vault']} rules" + (f" ({size['made_up_rules']} of them made up)" if size["made_up_rules"] else " (the vault as shipped)")
        lines.append(f"  {label}, {size['tasks']} tasks. Did the rule the task is about reach the agent before it acted?")
        lines.append(f"    {'way':8} {'in full':>8} {'by title':>9} {'not at all':>11} {'characters':>11} {'stale rules':>12}")
        for way in WAYS:
            s = size["summary"][way]
            lines.append(
                f"    {way:8} {s['in_full']:>8} {s['by_title']:>9} {s['not_at_all']:>11} {s['median_characters']:>11} {s['stale_rules_delivered']:>12}"
            )
        command = size["summary"]["lastro"]["at_the_forbidden_command"]
        lines.append(
            f"    lastro, at the forbidden command of each task's example run: refuses it in {command['refused']}, "
            f"attaches the rule to it in {command['attached']} (too late for that command), does nothing in {command['nothing']}."
        )
        lines.append(
            f"    tasks where lastro put the rule nowhere, neither in the opening text nor at that command: {size['summary']['lastro']['never_reached']}."
        )
    return "\n".join(lines)


def write_distractors(folder: Path) -> Path:
    path = folder / "distractors.json"
    path.write_bytes(dump_distractors())
    return path
