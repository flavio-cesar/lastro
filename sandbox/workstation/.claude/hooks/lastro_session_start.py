#!/usr/bin/env python3
"""Claude Code SessionStart hook: open the session with the rules in force here.

It reads `index.json` and nothing else. It never opens the Relate store,
because a second opener can break a checkpoint that is in progress. It needs
only the standard library, so it runs with whatever Python is on PATH.

Where the index is: LASTRO_INDEX, or the nearest `.lastro/index.json` in this
folder or one of its parents. Which project this is: LASTRO_PROJECT, or the
name of the project folder.

The hook never blocks a session. If anything is missing it prints nothing.
"""

import json
import os
import sys
from pathlib import Path


def find_index(start):
    override = os.environ.get("LASTRO_INDEX", "").strip()
    if override:
        return Path(override)
    for folder in [start, *start.parents][:6]:
        candidate = folder / ".lastro" / "index.json"
        if candidate.is_file():
            return candidate
    return None


def axis_matches(linked, asked):
    return not linked or asked in linked or not asked


def render(index, project):
    """Same selection and layout as lastro.export.render_context."""
    active, review = [], []
    for entry in index.get("rules", []):
        if not axis_matches(entry.get("projects"), project):
            continue
        (active if entry.get("status") == "active" else review).append(entry)

    headers = index.get("headers", {})
    limit = int(index.get("limit", 1500))
    lines = []
    if active:
        lines.append(headers.get("active", "Rules in force:"))
        lines.extend(entry["line"] for entry in active)
    if review:
        lines.append(headers.get("under_review", "Under review:"))
        lines.extend(entry["line"] for entry in review)
    full = "\n".join(lines)
    if len(full) <= limit:
        return full

    total = len(active) + len(review)
    budget = limit - 60
    kept, size = [], 0
    for line in lines:
        extra = len(line) + (1 if kept else 0)
        if size + extra > budget:
            break
        kept.append(line)
        size += extra
    while kept and not kept[-1].startswith("- "):
        kept.pop()
    shown = sum(1 for line in kept if line.startswith("- "))
    kept.append(headers.get("more", "(+{n} more)").format(n=total - shown))
    return "\n".join(kept)


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        event = {}
    project_dir = Path(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd())
    index_path = find_index(project_dir)
    if index_path is None:
        return 0
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    project = os.environ.get("LASTRO_PROJECT", "").strip() or project_dir.name.lower()
    text = render(index, project)
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
