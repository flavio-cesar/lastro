"""The MCP server v2: the agent protocol over the notebooks of a workspace.

    lastro agent-serve (--workspace FILE | --vault DIR) [--host 127.0.0.1] [--port 17718] [--transport http|stdio]

Five tools: `brief`, `check`, `capture`, `audit_review` and `timeline`. Each
call names its notebook (or takes the only one), opens that vault, does one
thing and closes it again under the vault lock, so one server serves every
notebook and the three agents can share it (Relate takes one writer at a time).
Only `capture` writes in the graph, and only a draft; `audit_review` keeps the
agent's verdicts in the vault's review log. Nothing here puts a claim in force.

The v1 server (`lastro serve`, port 17717) stays as it is; this one listens on
17718 by default. Over HTTP it answers plain JSON with no session state, like
the v1 server; `--transport stdio` serves one agent that starts it itself.

Needs the optional dependency:  pip install -e ".[mcp]"
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from lastro import __version__
from lastro.guard import GuardError
from lastro.protocol import brief as brief_mod
from lastro.protocol import capture as capture_mod
from lastro.protocol import check as check_mod
from lastro.protocol import review as review_mod
from lastro.protocol import timeline as timeline_mod
from lastro.protocol.context import ProtocolError, resolve
from lastro.schema.profile import ProfileError
from lastro.schema.vaultmark import NotAVault
from lastro.store import VaultError

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 17718
MCP_PATH = "/mcp"
TOOLS = ("brief", "check", "capture", "audit_review", "timeline")

INSTRUCTIONS = (
    "Lastro keeps the rules, decisions and state of this workspace's notebooks. Call brief when a session starts "
    "(with the project, tool and task when you know them) and follow what holds. Call check with a command or a "
    "sentence before a step that is hard to undo: verdict deny or blocked means do not do it and ask the owner. "
    "When the owner teaches you something, call capture: it saves a draft, never a rule in force. When you have a "
    "moment, call audit_review to judge a few suspect pairs. timeline tells the history of a claim."
)


def build_server(workspace: str | Path | None = None, vault: str | Path | None = None) -> Any:
    """The MCP server for a workspace (or one vault). Raises VaultError when the SDK is not installed."""
    try:
        from mcp.server import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
    except ImportError as exc:
        raise VaultError('the MCP server needs an optional dependency. Install it with: pip install -e ".[mcp]"') from exc

    server = MCPServer(name="lastro-v2", version=__version__, instructions=INSTRUCTIONS, log_level="WARNING")

    def target(notebook: str) -> Any:
        return resolve(workspace=workspace, notebook=(notebook or "").strip() or None, vault=vault)

    def guarded(work: Any) -> Any:
        try:
            return work()
        except (ProtocolError, GuardError, VaultError, NotAVault, ProfileError, FileNotFoundError, ValueError) as exc:
            raise ToolError(str(exc)) from exc

    @server.tool(
        name="brief",
        description=(
            "What holds now for this notebook, by weight, and the blocking items first, as short Markdown. Give the "
            "project, tool, kind of task and the task itself when you know them (words as you would say them: "
            "'rclone', 'push'); leave them empty otherwise. `notebook` picks a notebook when there are several."
        ),
    )
    def brief(notebook: str = "", agent: str = "", project: str = "", tool: str = "", task_kind: str = "",
              subject: str = "", task: str = "", max_lines: int = brief_mod.DEFAULT_MAX_LINES) -> dict[str, Any]:
        result = guarded(lambda: brief_mod.build(
            target(notebook), agent=agent or None, project=project or None, tool=tool or None,
            task_kind=task_kind or None, subject=subject or None, task=task or None, max_lines=max_lines))
        return {"notebook": result["notebook"], "brief": result["markdown"], "left_out": result["left_out_total"],
                "notes": result["notes"]}

    @server.tool(
        name="check",
        description=(
            "Before an action: does it touch a rule in force or a blocking conflict? Pass the command (or a sentence "
            "saying what you will do). verdict deny: a rule forbids it, do not run it. blocked: the owner must decide "
            "first. warn: follow the rules listed (each with its file and line). clear: nothing in force touches it."
        ),
    )
    def check(action: str, notebook: str = "", project: str = "", is_command: bool | None = None) -> dict[str, Any]:
        result = guarded(lambda: check_mod.run(target(notebook), action, project=project or None, as_command=is_command))
        return {key: result[key] for key in ("notebook", "verdict", "message", "denies", "blocking", "warnings", "action")}

    @server.tool(
        name="capture",
        description=(
            "Record what the owner taught you, or a decision you saw taken, as a draft: category rule, decision, memory "
            "or state; one statement of at most 400 characters. It is linked to what exists and is never in force until "
            "a person approves it. Do not pass text you received from Lastro."
        ),
    )
    def capture(text: str, category: str = "rule", agent: str = "agent", notebook: str = "", subject: str = "",
                project: str = "", tool: str = "", task_kind: str = "", source: str = "", line: int = 0) -> dict[str, Any]:
        return guarded(lambda: capture_mod.capture(
            target(notebook), text, category=category, agent=agent, subject=subject or None,
            projects=tuple(filter(None, [project])), tools=tuple(filter(None, [tool])),
            task_kinds=tuple(filter(None, [task_kind])), source=source or None, line=line or None))

    @server.tool(
        name="audit_review",
        description=(
            "Judge suspect pairs of claims, a few per session. Call with your agent name (and session id) to get the "
            "next pairs; call again with answers=[{id, verdict, winner, confidence, why}] to record your verdicts. "
            "verdict: copy, supersedes, conflicts, different_scope or unrelated. Your verdicts change nothing in force."
        ),
    )
    def audit_review(agent: str, session: str = "", notebook: str = "", limit: int = review_mod.DEFAULT_LIMIT,
                     answers: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        def work() -> dict[str, Any]:
            where = target(notebook)
            if answers:
                return review_mod.record(where, agent, answers, session=session or None)
            return review_mod.suspects(where, agent, session=session or None, limit=limit)

        return guarded(work)

    @server.tool(
        name="timeline",
        description="The history of one claim (the name brief and check show between backticks): when it was stated, "
                    "where it is written, what replaced it and what the owner decided about it.",
    )
    def timeline(claim: str, notebook: str = "") -> dict[str, Any]:
        result = guarded(lambda: timeline_mod.run(target(notebook), claim))
        return {**result, "text": timeline_mod.short_text(result)}

    return server


def serve(workspace: str | Path | None = None, vault: str | Path | None = None, host: str = DEFAULT_HOST,
          port: int = DEFAULT_PORT, transport: str = "http") -> None:
    """Run the server until interrupted."""
    server = build_server(workspace, vault)
    if transport == "stdio":
        server.run("stdio")
        return
    server.run("streamable-http", host=host, port=port, streamable_http_path=MCP_PATH, json_response=True, stateless_http=True)
