"""A small MCP server in front of the vault, so several agents share one owner.

Claude Code, Codex and other agents connect to the same local HTTP endpoint.
Each call goes through `Store`, which opens the vault, does one thing and
closes it again under a lock.

Two tools for now: `rules_for` reads, `draft_rule` writes a draft. There is no
tool that makes a rule active, on purpose: promotion belongs to a person, in
Obsidian or with `lastro promote`. That is a process rule, not a security
boundary. Anything that can edit the files can edit the vault.

Needs the optional dependency:  pip install -e ".[mcp]"
"""

from __future__ import annotations

from typing import Any

from lastro import __version__
from lastro.guard import GuardError, slugify
from lastro.model import IncidentDraft, RuleDraft, tag
from lastro.store import Store, VaultError

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 17717
MCP_PATH = "/mcp"

INSTRUCTIONS = (
    "Lastro keeps the rules this workspace learned from past incidents. "
    "Call rules_for before a risky step to see what holds for the project, the tool and the kind of task at hand. "
    "When the user corrects you, call draft_rule to record the lesson. It is saved as a draft: "
    "only a person can make a rule active."
)


def _scope(value: str) -> str | None:
    """Agents write 'Git' or 'git '; the vault says 'git'."""
    value = (value or "").strip()
    if not value:
        return None
    return slugify(value) or value.lower()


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

    @server.tool(
        name="rules_for",
        description=(
            "Rules that hold for a situation: project AND tool AND kind of task. Leave an argument empty "
            "when you do not know it. Returns the rules in force, each with its reason and a [lastro:name] tag, "
            "and the rules under review, which you should ask about before relying on them."
        ),
    )
    def rules_for(project: str = "", tool: str = "", task_kind: str = "") -> dict[str, Any]:
        try:
            found = store.rules_for(_scope(project), _scope(tool), _scope(task_kind))
        except (GuardError, VaultError) as exc:
            raise ToolError(str(exc)) from exc
        return {
            "in_force": [_brief(row) for row in found["in_force"]],
            "under_review": [_brief(row) for row in found["under_review"]],
        }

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
        try:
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
            saved = store.draft_rule(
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
        except (GuardError, VaultError) as exc:
            raise ToolError(str(exc)) from exc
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
