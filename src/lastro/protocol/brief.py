"""brief: what holds for this agent, project, tool and task, and what blocks, in short Markdown.

    lastro brief --workspace FILE [--notebook N] [--agent A] [--project P] [--tool T]
                 [--task-kind K] [--subject S] [--task "what the agent was asked"]
                 [--max-lines 60] [--sweep-minutes 30] [--json]

The selection is the `brief` named query (queries/v2/brief.cypher): claims in
force whose scope matches (an axis a claim does not restrict matches anything;
a parameter left out matches anything), read by the agent when one is named,
and the open blocking items of the queue about the subject (all of them with
no subject). A tool, a kind of task or a project may be typed as a person says
it (`rclone`, `Git`): it is matched to the vault's node by name, title or
`match` phrase first.

The order: blocking items first; then, when `--task` is given, the claims the
task touches (`match.touches`: its tool and task words, or two content words in
common), heaviest first; then the rest of what holds, heaviest first (weight
never decides a conflict, it only orders what holds). Every line counts toward
`--max-lines`; what does not fit is counted, never dropped in silence.

Before it reads, the brief runs the sweep when the last one is older than
`--sweep-minutes` (default 30, or LASTRO_SWEEP_MINUTES; 0 always, a negative
number never) and says what it found.

Every brief also rewrites BRIEF.md in the vault, the brief with no filter, when
its text changed (capture and sweep do it too, after each write). Relate reads
that file as a note of its own (`type: Vault`, name BRIEF) and adds that
frontmatter on its next write, so the file is written with it already: a later
write by Relate leaves it byte for byte. No heading of the brief is the name of
a body property (`## why`, `## summary`...), which Relate would split off.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from lastro.graphload import queries as named
from lastro.protocol import match, sweep
from lastro.protocol.context import ProtocolError, Target, agent_name, write_atomic

DEFAULT_MAX_LINES = 60
MIN_LINES = 10
DEFAULT_SWEEP_MINUTES = 30.0
ENV_SWEEP = "LASTRO_SWEEP_MINUTES"
TEXT_LIMIT = 220
FRONTMATTER = "---\ntype: Vault\nname: BRIEF\n---\n\n"
SECTIONS = {
    "blocking": "## Blocking: ask the owner before acting on these",
    "task": "## About this task",
    "holds": "## In force, heaviest first",
}


@dataclass
class Item:
    section: str
    name: str
    category: str
    text: str
    weight: int | None = None
    why: str | None = None
    where: str = ""
    touch: str | None = None


def _short(text: str, limit: int = TEXT_LIMIT) -> str:
    line = " ".join((text or "").split())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def _line(item: Item) -> str:
    if item.section == "blocking":
        return f"- {_short(item.text)} (`{item.name}`, {item.category}, {item.why or 'owner_decides'})"
    weight = f"weight {item.weight}" + (f" ({item.why})" if item.why else "") if item.weight is not None else "no weight"
    return f"- {item.category} · {_short(item.text)} · {weight} · `{item.name}`"


def sweep_minutes(value: float | None) -> float:
    if value is not None:
        return value
    text = os.environ.get(ENV_SWEEP, "").strip()
    try:
        return float(text) if text else DEFAULT_SWEEP_MINUTES
    except ValueError:
        return DEFAULT_SWEEP_MINUTES


def maybe_sweep(target: Target, minutes: float) -> tuple[dict[str, Any] | None, str | None]:
    """Run the sweep when it is due. (summary, None), or (None, why it did not run)."""
    if not sweep.due(target, minutes):
        return None, None
    try:
        return sweep.run(target), None
    except ProtocolError as exc:
        return None, f"sweep skipped: {exc}"


def compose(notebook_name: str, items: list[Item], max_lines: int, header: list[str], footer: list[str]) -> tuple[str, dict[str, int]]:
    """The Markdown, at most `max_lines` lines, and how many items of each section were left out."""
    max_lines = max(MIN_LINES, max_lines)
    lines = [f"# Lastro brief: {notebook_name}", ""] + header
    left_out = {name: 0 for name in SECTIONS}
    # room for the body: what is left after the footer (a blank line and its lines) and,
    # in case something does not fit, a blank line and the "left out" line
    budget = max_lines - len(lines) - (len(footer) + 1 if footer else 0) - 2
    body: list[str] = []
    for section, heading in SECTIONS.items():
        part = [item for item in items if item.section == section]
        if not part:
            continue
        if budget - len(body) < 3:
            left_out[section] += len(part)
            continue
        body += ["", heading]
        for item in part:
            if len(body) >= budget:
                left_out[section] += 1
                continue
            body.append(_line(item))
    lines += body
    total = sum(left_out.values())
    if total:
        detail = ", ".join(f"{n} {name}" for name, n in left_out.items() if n)
        lines += ["", f"({total} more left out: {detail}. `lastro brief --max-lines 200` lists them, "
                      "the `in-force` query lists every claim in force.)"]
    if footer:
        lines += [""] + footer
    return "\n".join(lines).rstrip("\n") + "\n", left_out


def _rows(target: Target, agent: str | None, project: str | None, tool: str | None, task_kind: str | None,
          subject: str | None, today: str | None) -> list[dict[str, Any]]:
    params = {"agent": agent, "project": project, "tool": tool, "task_kind": task_kind, "subject": subject}
    return named.run(target.vault, "brief", params, today=today)


def build(
    target: Target,
    agent: str | None = None,
    project: str | None = None,
    tool: str | None = None,
    task_kind: str | None = None,
    subject: str | None = None,
    task: str | None = None,
    max_lines: int = DEFAULT_MAX_LINES,
    minutes: float | None = None,
    today: str | None = None,
    write_file: bool = True,
) -> dict[str, Any]:
    """The brief, as Markdown and as items. Rewrites BRIEF.md when `write_file` and its text changed."""
    today = today or date.today().isoformat()
    swept, sweep_note = maybe_sweep(target, sweep_minutes(minutes))
    notes = [sweep_note] if sweep_note else []
    if not target.loaded:
        markdown = (f"# Lastro brief: {target.notebook}\n\nThe vault has not been loaded yet: "
                    "run `lastro load-graph` first. Nothing holds here yet.\n")
        return {"notebook": target.notebook, "markdown": markdown, "items": [], "left_out": {}, "left_out_total": 0,
                "notes": notes + ["the vault was never loaded"], "sweep": swept, "context": {}}
    notebook = match.read_notebook(target.vault)
    who = agent_name(agent)
    if who and who not in notebook.agents:
        notes.append(f"agent '{who}' loads no file of this notebook as far as the inventory knows: listed what holds for any agent")
        who = None
    resolved: dict[str, str | None] = {}
    for key, value, label in (("project", project, "Project"), ("tool", tool, "Tool"), ("task_kind", task_kind, "TaskKind")):
        name, known = match.resolve_scope(value, label, notebook)
        resolved[key] = name
        if not known:
            notes.append(f"{key.replace('_', ' ')} '{value}' is not in this notebook: only claims it does not restrict are listed")
    rows = _rows(target, who, resolved["project"], resolved["tool"], resolved["task_kind"], subject, today)
    action = match.read_action(task, notebook, as_command=False) if task and task.strip() else None
    items = _items(rows, notebook, action)
    header = _header(today, items, notebook, swept, {"agent": who, "subject": subject, **resolved}, task,
                     _sweep_line(target))
    footer = _footer()
    markdown, left_out = compose(target.notebook, items, max_lines, header, footer)
    result = {
        "notebook": target.notebook, "markdown": markdown, "items": [asdict(item) for item in items],
        "left_out": left_out, "left_out_total": sum(left_out.values()), "notes": notes, "sweep": swept,
        "context": {"agent": who, "subject": subject, "task": task, **resolved},
    }
    shown = _shown(markdown, items)
    for item in result["items"]:
        item["shown"] = item["name"] in shown
    if write_file:
        plain = not any((who, subject, task, *resolved.values())) and max_lines == DEFAULT_MAX_LINES
        general = markdown if plain else None
        result["brief_file"] = str(write_brief_file(target, notebook=notebook, today=today, markdown=general, swept=swept))
    return result


def _shown(markdown: str, items: list[Item]) -> set[str]:
    return {item.name for item in items if f"`{item.name}`" in markdown}


def _items(rows: list[dict[str, Any]], notebook: match.Notebook, action: match.Action | None) -> list[Item]:
    claims = notebook.by_name()
    blocking, task, holds = [], [], []
    for row in rows:
        if row["section"] == "blocking":
            blocking.append(Item("blocking", row["name"], row.get("category") or "conflict", row.get("text") or "",
                                 why=row.get("why")))
            continue
        claim = claims.get(row["name"])
        item = Item("holds", row["name"], row.get("category") or "", row.get("text") or "", row.get("weight"),
                    row.get("why"), claim.where() if claim else "")
        if action is not None and claim is not None:
            item.touch = match.touches(claim, action)
            if item.touch:
                item.section = "task"
                task.append(item)
                continue
        holds.append(item)
    return blocking + task + holds


def _sweep_line(target: Target) -> str | None:
    last = sweep.last(target)
    if not last.get("message"):
        return None
    return f"Sweep ({last.get('swept_at', '')[:16].replace('T', ' ')} UTC): {last['message']}"


def _header(today: str, items: list[Item], notebook: match.Notebook, swept: dict[str, Any] | None,
            context: dict[str, Any], task: str | None, sweep_line: str | None = None) -> list[str]:
    in_force = sum(1 for c in notebook.claims if c.in_force)
    drafts = sum(1 for c in notebook.claims if c.status == "draft")
    blocking = sum(1 for item in items if item.section == "blocking")
    first = (f"Updated {today} · {in_force} claim{'s' if in_force != 1 else ''} in force · {blocking} blocking · "
             f"{drafts} draft{'s wait' if drafts != 1 else ' waits'} for a person")
    lines = [first]
    asked = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in context.items() if v)
    if asked or task:
        lines.append("For: " + (asked or "any agent, project, tool") + (f" · task: {_short(task, 120)}" if task else ""))
    if sweep_line:  # the sweep that just ran, or the last one: it keeps its own time
        lines.append(sweep_line)
    return lines


def _footer() -> list[str]:
    return [
        "History of a claim: `lastro timeline <name>`. Before a step that is hard to undo: "
        "`lastro check-action \"<command>\"` (exit code 3: stop and ask). A lesson: `lastro capture` (a draft).",
    ]


def write_brief_file(target: Target, notebook: match.Notebook | None = None, today: str | None = None,
                     markdown: str | None = None, swept: dict[str, Any] | None = None) -> Any:
    """Rewrite BRIEF.md in the vault (the brief with no filter) when its text changed. Returns its path."""
    today = today or date.today().isoformat()
    if markdown is None:
        if not target.loaded:
            markdown = f"# Lastro brief: {target.notebook}\n\nThe vault has not been loaded yet.\n"
        else:
            notebook = notebook or match.read_notebook(target.vault)
            items = _items(_rows(target, None, None, None, None, None, today), notebook, None)
            header = _header(today, items, notebook, swept, {}, None, _sweep_line(target))
            markdown, _ = compose(target.notebook, items, DEFAULT_MAX_LINES, header, _footer())
    data = (FRONTMATTER + markdown).encode("utf-8")
    path = target.brief_file
    with target.lock():
        try:
            same = path.read_bytes() == data
        except OSError:
            same = False
        if not same:
            write_atomic(path, data)
    return path


def short_text(result: dict[str, Any]) -> str:
    text = result["markdown"].rstrip("\n")
    for note in result["notes"]:
        text += f"\n(note: {note})"
    return text
