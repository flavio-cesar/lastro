"""The vocabulary of the vault: labels, statuses, relationships and note layout.

`vault/ontology.yaml` declares the same vocabulary to Relate. This module is
what the Python code checks against before anything is written.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# One folder of notes per label.
LABELS = ("Rule", "Incident", "Anchor", "Family", "Project", "Tool", "TaskKind")

# The three axes of a rule's scope.
SCOPE_LABELS = ("Project", "Tool", "TaskKind")

STATUSES = ("draft", "active", "under_review", "superseded", "archived")
ORIGINS = ("human", "agent", "importer", "hook", "test")
SEVERITIES = ("low", "medium", "high")
ANCHOR_KINDS = ("file", "tool", "version", "date")
ANCHOR_STATES = ("ok", "broken", "unknown")

# Every relationship leaves the Rule note, as a plain list of wikilinks.
RELATIONSHIPS: dict[str, tuple[str, ...]] = {
    "BORN_FROM": ("Incident",),
    "APPLIES_TO": SCOPE_LABELS,
    "ANCHORED_ON": ("Anchor",),
    "IN_FAMILY": ("Family",),
    "SUPERSEDES": ("Rule",),
    "CONFLICTS_WITH": ("Rule",),
}

# Properties the ontology declares as text, per label. A note that holds a
# number or a checkbox in one of them still opens, but every later write to
# that note fails, so `lastro doctor` looks for those values.
TEXT_PROPERTIES: dict[str, tuple[str, ...]] = {
    "Rule": (
        "name", "title", "status", "rule", "why", "how_to_apply", "origin", "created_on",
        "confirmed_on", "valid_until", "severity", "enforce", "original_pt", "review_reason",
        "needs_why", "source",
    ),
    "Incident": ("name", "title", "happened_on", "what_happened"),
    "Anchor": ("name", "title", "kind", "target", "expect", "state", "detail", "checked_on"),
    "Family": ("name", "title", "description"),
    "Project": ("name", "title"),
    "Tool": ("name", "title", "match"),
    "TaskKind": ("name", "title", "match"),
}

# Text that lives in the body of a note instead of its frontmatter, so a rule
# reads like a document in Obsidian. The first one is the lead text; each of
# the others becomes a "## name" section.
BODY_PROPERTIES = ("rule", "why", "how_to_apply", "what_happened")

TAG_PREFIX = "[lastro:"


def tag(name: str) -> str:
    """The marker carried by every rule Lastro hands to an agent."""
    return f"{TAG_PREFIX}{name}]"


@dataclass(frozen=True)
class IncidentDraft:
    """What happened, in enough detail that the rule makes sense a year later."""

    name: str
    title: str
    what_happened: str = ""
    happened_on: str = ""


@dataclass(frozen=True)
class RuleDraft:
    """A rule as proposed, before a person decides whether it holds."""

    name: str
    title: str
    rule: str
    why: str = ""
    how_to_apply: str = ""
    origin: str = "agent"
    severity: str = "medium"
    enforce: str = "none"
    created_on: str = ""
    valid_until: str = ""
    original_pt: str = ""
    projects: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    task_kinds: tuple[str, ...] = ()
    family: str = ""
    incident: IncidentDraft | None = None
    anchors: tuple[str, ...] = ()
    supersedes: tuple[str, ...] = ()
    conflicts_with: tuple[str, ...] = ()
    extra: dict[str, str] = field(default_factory=dict)
