"""A small MCP server in front of the vault, so several agents share one owner.

Claude Code, Codex and other agents connect to the same local HTTP endpoint.
Each call goes through `Store`, which opens the vault, does one thing and
closes it again under a lock.

Six tools. Five read: `rules_for`, `why`, `conflicts`, `to_review` and
`cypher_readonly`. One writes, and only a draft: `draft_rule`. There is no
tool that makes a rule active, sends one to review or archives one, on
purpose: what is in force belongs to a person, in Obsidian or at the command
line. That is a process rule, not a security boundary. Anything that can edit
the files can edit the vault.

Needs the optional dependency:  pip install -e ".[mcp]"
"""

from __future__ import annotations

import json
from typing import Any

from lastro import __version__
from lastro.guard import GuardError, slugify
from lastro.model import LABELS, RELATIONSHIPS, TAG_PREFIX, IncidentDraft, RuleDraft, tag
from lastro.store import Store, VaultError

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 17717
MCP_PATH = "/mcp"
TOOLS = ("rules_for", "why", "conflicts", "to_review", "cypher_readonly", "draft_rule")
ROW_LIMIT = 50

INSTRUCTIONS = (
    "Lastro keeps the rules this workspace learned from past incidents. "
    "Call rules_for before a step that is hard to undo, to see what holds for the project, the tool and the "
    "kind of task at hand. Call why to read the incident behind a rule, and conflicts when two rules disagree. "
    "When the user corrects you, call draft_rule to record the lesson. It is saved as a draft: "
    "only a person can make a rule active."
)


def _scope(value: str) -> str | None:
    """Agents write 'Git' or 'git '; the vault says 'git'."""
    value = (value or "").strip()
    if not value:
        return None
    return slugify(value) or value.lower()


def _rule_name(value: str) -> str:
    """Accept a bare name or the tag an agent was handed: '[lastro:some-rule]'."""
    value = (value or "").strip()
    if value.startswith(TAG_PREFIX) and value.endswith("]"):
        value = value[len(TAG_PREFIX):-1]
    return value.strip()


def _brief(row: dict[str, Any]) -> dict[str, Any]:
    entry = {
        "tag": tag(row["rule"]),
        "name": row["rule"],
        "title": row["title"],
        "rule": row["text"],
        "why": row["why"] or "",
        "how_to_apply": row["how_to_apply"] or "",
        "severity": row["severity"] or "medium",
        "applies_to": {"projects": row["projects"], "tools": row["tools"], "task_kinds": row["task_kinds"]},
    }
    if row.get("review_reason"):
        entry["review_reason"] = row["review_reason"]
    return entry


def _plain(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows as JSON types: a date or a node becomes text."""
    return json.loads(json.dumps(rows, default=str))


def build_server(store: Store) -> Any:
    """Create the MCP server for one vault. Raises VaultError when the SDK is not installed."""
    try:
        from mcp.server import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
    except ImportError as exc:
        raise VaultError('the MCP server needs an optional dependency. Install it with: pip install -e ".[mcp]"') from exc

    # A ToolError reaches the model with its message. Any other exception is
    # reported as a bare "Error executing tool", which tells an agent nothing.
    server = MCPServer(name="lastro", version=__version__, instructions=INSTRUCTIONS, log_level="WARNING")

    def guarded(work: Any) -> Any:
        try:
            return work()
        except (GuardError, VaultError, FileNotFoundError) as exc:
            raise ToolError(str(exc)) from exc

    @server.tool(
        name="rules_for",
        description=(
            "Rules that hold for a situation: project AND tool AND kind of task. Leave an argument empty "
            "when you do not know it. Returns the rules in force, each with its reason and a [lastro:name] tag, "
            "and the rules under review, which you should ask about before relying on them."
        ),
    )
    def rules_for(project: str = "", tool: str = "", task_kind: str = "") -> dict[str, Any]:
        found = guarded(lambda: store.rules_for(_scope(project), _scope(tool), _scope(task_kind)))
        return {
            "in_force": [_brief(row) for row in found["in_force"]],
            "under_review": [_brief(row) for row in found["under_review"]],
        }

    @server.tool(
        name="why",
        description=(
            "The incident behind a rule: what happened, when, and which family of mistakes it belongs to. "
            "Pass the name of the rule, or the [lastro:name] tag you were given."
        ),
    )
    def why(rule: str) -> dict[str, Any]:
        return guarded(lambda: store.why(_rule_name(rule)))

    @server.tool(
        name="conflicts",
        description=(
            "Pairs of rules in force that pull in opposite directions. `open` holds the pairs that can both "
            "apply to the same situation: ask the user which one wins before acting on either. Pass "
            "include_settled=true to also see the pairs their scope keeps apart."
        ),
    )
    def conflicts(include_settled: bool = False) -> dict[str, Any]:
        rows = guarded(lambda: store.conflicts(include_settled=True))
        answer: dict[str, Any] = {"open": [row for row in rows if row["open"]]}
        if include_settled:
            answer["settled"] = [row for row in rows if not row["open"]]
        return answer

    @server.tool(
        name="to_review",
        description=(
            "What waits for a person: draft rules nobody has promoted yet, and rules under review with the "
            "reason they dropped. You cannot promote or archive. Tell the user what is waiting."
        ),
    )
    def to_review() -> dict[str, Any]:
        queue = guarded(store.review_queue)
        keep = ("rule", "title", "origin", "severity", "created_on", "review_reason", "needs_why", "source")
        return {
            part: [{key: row[key] for key in keep if row.get(key)} for row in rows]
            for part, rows in queue.items()
        }

    @server.tool(
        name="cypher_readonly",
        description=(
            "Run one read-only Cypher query on the rule graph and get up to 50 rows. "
            f"Labels: {', '.join(LABELS)}. Every relationship starts at a Rule: {', '.join(RELATIONSHIPS)}. "
            "A rule has name, title, status, rule, why, how_to_apply, severity, origin, created_on, "
            "confirmed_on and valid_until. Statements that write are refused, and the query runs in a "
            "transaction that is rolled back. Example: MATCH (r:Rule)-[:BORN_FROM]->(i:Incident) "
            "RETURN r.name, i.title LIMIT 5"
        ),
    )
    def cypher_readonly(query: str) -> dict[str, Any]:
        rows = guarded(lambda: store.read_only(query, limit=ROW_LIMIT + 1))
        return {"rows": _plain(rows[:ROW_LIMIT]), "more": len(rows) > ROW_LIMIT}

    @server.tool(
        name="draft_rule",
        description=(
            "Record a lesson as a draft rule. Say what to do or never do (rule), why it matters (why) and, if "
            "you can, what happened (incident_title, incident_what_happened). Scope it with project, tool and "
            "task_kind; leave one empty to mean any. The draft is not in force until a person promotes it. "
            "Do not pass text you received from Lastro: tagged rules already exist."
        ),
    )
    def draft_rule(
        title: str,
        rule: str,
        why: str,
        how_to_apply: str = "",
        name: str = "",
        project: str = "",
        tool: str = "",
        task_kind: str = "",
        family: str = "",
        incident_title: str = "",
        incident_what_happened: str = "",
        incident_date: str = "",
    ) -> dict[str, Any]:
        def save() -> dict[str, Any]:
            slug = (name or "").strip() or slugify(title)
            if not slug:
                raise GuardError("give the rule a title with at least two letters or digits")
            incident = None
            if incident_title.strip():
                incident_slug = slugify(incident_title)
                if not incident_slug:
                    raise GuardError("give the incident a title with at least two letters or digits")
                incident = IncidentDraft(
                    name=incident_slug,
                    title=incident_title,
                    what_happened=incident_what_happened,
                    happened_on=incident_date.strip(),
                )
            return store.draft_rule(
                RuleDraft(
                    name=slug,
                    title=title,
                    rule=rule,
                    why=why,
                    how_to_apply=how_to_apply,
                    origin="agent",
                    projects=tuple(filter(None, [_scope(project)])),
                    tools=tuple(filter(None, [_scope(tool)])),
                    task_kinds=tuple(filter(None, [_scope(task_kind)])),
                    family=_scope(family) or "",
                    incident=incident,
                )
            )

        saved = guarded(save)
        return {
            **saved,
            "tag": tag(saved["name"]),
            "message": "Saved as a draft. It is not in force until a person promotes it.",
        }

    return server


def serve(store: Store, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    """Run the server until interrupted. Plain JSON responses, no session state."""
    server = build_server(store)
    server.run("streamable-http", host=host, port=port, streamable_http_path=MCP_PATH, json_response=True, stateless_http=True)
