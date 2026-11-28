"""Which rules apply here: project AND tool AND kind of task.

A rule can be tied to any number of projects, tools and task kinds. An axis
with no link means "any value on that axis", so a rule with no links at all
applies everywhere. A rule is selected when every axis matches.

The same logic exists twice on purpose: once as the `in-force` Cypher query
(the graph is the source of truth) and once here over `index.json`, for hooks
that must not open the store. A test keeps the two in agreement.
"""

from __future__ import annotations

from typing import Any

from lastro.export import line_for
from lastro.lifecycle import expiry_reason, is_past
from lastro.model import SCOPE_LABELS

AXES = {"Project": "projects", "Tool": "tools", "TaskKind": "task_kinds"}
assert tuple(AXES) == SCOPE_LABELS


def _axis_matches(linked: list[str], asked: str | None, strict: bool) -> bool:
    if not linked:
        return True  # the rule does not restrict this axis
    if asked:
        return asked in linked
    return not strict  # the caller does not know the value: include unless asked to be strict


def in_scope(
    entry: dict[str, Any],
    project: str | None = None,
    tool: str | None = None,
    task_kind: str | None = None,
    strict: bool = False,
) -> bool:
    return (
        _axis_matches(entry.get("projects") or [], project, strict)
        and _axis_matches(entry.get("tools") or [], tool, strict)
        and _axis_matches(entry.get("task_kinds") or [], task_kind, strict)
    )


def from_index(
    index: dict[str, Any],
    project: str | None = None,
    tool: str | None = None,
    task_kind: str | None = None,
    strict: bool = False,
    today: str = "",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Select from an index document. Returns (in force, under review)."""
    active: list[dict[str, Any]] = []
    review: list[dict[str, Any]] = []
    for entry in index.get("rules", []):
        if not in_scope(entry, project, tool, task_kind, strict):
            continue
        if today and entry.get("status") == "active" and is_past(entry.get("valid_until"), today):
            # The index was written before the date passed: the rule is no longer in force.
            entry = {**entry, "status": "under_review", "review_reason": expiry_reason(entry["valid_until"], today)}
            entry["line"] = line_for(entry)
        (active if entry.get("status") == "active" else review).append(entry)
    return active, review
