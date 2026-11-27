"""Scope: a rule applies when project AND tool AND kind of task all match."""

from __future__ import annotations

import itertools

import pytest

from lastro.export import read_index
from lastro.model import RuleDraft
from lastro.select import from_index, in_scope

PUSH = "no-force-push-on-shared-branches"
PNPM = "install-with-pnpm"
MIGRATE = "rehearse-migrations-on-a-copy"
CLEAN = "ask-before-cleaning-untracked-files"


def names(rows):
    return sorted(row["rule"] for row in rows)


@pytest.mark.parametrize(
    "situation, expected",
    [
        # A rule tied to a tool and a task shows up for that pair, in any project.
        ({"project": "workstation", "tool": "git", "task_kind": "push"}, [PUSH]),
        ({"project": "another-project", "tool": "git", "task_kind": "push"}, [PUSH]),
        # A rule of one tool does not show up in a task done with another tool.
        ({"project": "workstation", "tool": "docker", "task_kind": "push"}, []),
        # A project rule stays in its project.
        ({"project": "workstation", "tool": "pnpm", "task_kind": "install"}, [PNPM]),
        ({"project": "another-project", "tool": "pnpm", "task_kind": "install"}, []),
        # A rule with no project and no tool applies to that task everywhere.
        ({"project": "another-project", "tool": "psql", "task_kind": "migrate"}, [MIGRATE]),
        ({"project": "workstation", "tool": "git", "task_kind": "cleanup"}, [CLEAN]),
    ],
)
def test_selection_scenarios(store, situation, expected):
    assert names(store.rules_for(**situation)["in_force"]) == expected


def test_superseded_and_draft_rules_are_never_in_force(store):
    store.draft_rule(RuleDraft(name="a-draft", title="A draft", rule="Draft text."))
    everything = names(store.rules_for()["in_force"])
    assert everything == sorted([PUSH, PNPM, MIGRATE, CLEAN])


def test_unknown_axes_include_by_default_and_exclude_when_strict(store):
    assert names(store.rules_for(project="workstation")["in_force"]) == sorted([PUSH, PNPM, MIGRATE, CLEAN])
    # Strict: every example rule restricts the task axis, so nothing matches an unknown task.
    assert names(store.rules_for(project="workstation", strict=True)["in_force"]) == []
    assert names(store.rules_for(task_kind="migrate", strict=True)["in_force"]) == [MIGRATE]


def test_a_rule_past_its_valid_until_is_left_out(store):
    for name, until in (("expired", "2026-11-30"), ("still-valid", "2026-12-01")):
        store.record_rule(
            RuleDraft(name=name, title=name, rule="Freeze deploys.", origin="human", task_kinds=("deploy",), valid_until=until),
            status="active",
            confirmed_on="2026-11-01",
        )
    assert names(store.rules_for(task_kind="deploy")["in_force"]) == ["still-valid"]


def test_the_index_selects_exactly_what_the_graph_selects(store):
    """Hooks read index.json instead of the graph. Both must give the same answer."""
    store.record_rule(
        RuleDraft(name="global-rule", title="Global rule", rule="Applies everywhere.", origin="human"),
        status="active",
        confirmed_on="2026-11-01",
    )
    store.sync()
    index = read_index(store.index_path)
    projects = (None, "workstation", "another-project")
    tools = (None, "git", "docker")
    tasks = (None, "push", "install", "migrate", "cleanup", "deploy")
    for project, tool, task, strict in itertools.product(projects, tools, tasks, (False, True)):
        graph = store.rules_for(project, tool, task, strict=strict)
        active, review = from_index(index, project, tool, task, strict=strict, today=store.today())
        assert sorted(e["slug"] for e in active) == names(graph["in_force"]), (project, tool, task, strict)
        assert sorted(e["slug"] for e in review) == names(graph["under_review"]), (project, tool, task, strict)


def test_in_scope_treats_an_empty_axis_as_any():
    entry = {"projects": [], "tools": ["git"], "task_kinds": []}
    assert in_scope(entry, project="anything", tool="git", task_kind="whatever")
    assert not in_scope(entry, tool="docker")
    assert in_scope(entry) and not in_scope(entry, strict=True)
