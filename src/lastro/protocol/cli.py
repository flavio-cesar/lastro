"""The protocol's commands. `lastro/cli.py` calls `register` once; the v1 commands stay as they are.

Names chosen not to collide with v1: `check-action` (v1 `check` checks anchors),
`agent-serve` (v1 `serve`), `install-block`/`uninstall-block` and
`install-hook-v2`/`uninstall-hook-v2` (v1 `install`/`uninstall` wire the v1 hook).
"""

from __future__ import annotations

import argparse
import json
import sys
from functools import wraps
from typing import Any, Callable

from lastro.protocol.context import ProtocolError, resolve
from lastro.schema.profile import ProfileError
from lastro.schema.vaultmark import NotAVault


def _print(args: argparse.Namespace, data: Any, text: str) -> None:
    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    else:
        print(text)


def _explained(func: Callable[[argparse.Namespace], int]) -> Callable[[argparse.Namespace], int]:
    @wraps(func)
    def run(args: argparse.Namespace) -> int:
        try:
            return func(args)
        except (ProtocolError, NotAVault, ProfileError) as exc:
            print(f"lastro: {exc}", file=sys.stderr)
            return 1

    return run


def _target(args: argparse.Namespace) -> Any:
    return resolve(workspace=args.workspace, notebook=args.notebook, vault=args.nb_vault, profile=getattr(args, "profile", None))


@_explained
def cmd_brief(args: argparse.Namespace) -> int:
    from lastro.protocol import brief

    result = brief.build(_target(args), agent=args.agent, project=args.project, tool=args.tool, task_kind=args.task_kind,
                         subject=args.subject, task=args.task, max_lines=args.max_lines, minutes=args.sweep_minutes)
    _print(args, result, brief.short_text(result))
    return 0


@_explained
def cmd_check_action(args: argparse.Namespace) -> int:
    from lastro.protocol import check

    as_command = True if args.command else False if args.phrase else None
    result = check.run(_target(args), " ".join(args.action), project=args.project, as_command=as_command)
    _print(args, result, result["message"])
    return result["exit_code"]


@_explained
def cmd_ingest(args: argparse.Namespace) -> int:
    from lastro.protocol import ingest

    raw = sys.stdin.read() if args.source_file == "-" else open(args.source_file, encoding="utf-8-sig").read()
    result = ingest.ingest(
        _target(args), raw, root=args.root, default_agent=args.agent, dry_run=args.dry_run,
    )
    _print(args, result, ingest.short_text(result))
    return 1 if args.strict and result["rejected"] else 0


@_explained
def cmd_capture(args: argparse.Namespace) -> int:
    from lastro.protocol import capture

    result = capture.capture(
        _target(args), args.text, category=args.category, agent=args.agent, subject=args.subject,
        projects=tuple(args.project or ()), tools=tuple(args.tool or ()), task_kinds=tuple(args.task_kind or ()),
        source=args.source, line=args.line, title=args.title,
    )
    _print(args, result, capture.short_text(result))
    return 0


@_explained
def cmd_audit_review(args: argparse.Namespace) -> int:
    from lastro.protocol import review

    target = _target(args)
    if args.answers:
        raw = sys.stdin.read() if args.answers == "-" else open(args.answers, encoding="utf-8-sig").read()
        try:
            data = json.loads(raw)
        except ValueError:
            data = [json.loads(line) for line in raw.splitlines() if line.strip()]
        result = review.record(target, args.agent, data if isinstance(data, list) else [data], session=args.session)
        _print(args, result, review.short_text(result))
        return 0 if not result["refused"] else 1
    result = review.suspects(target, args.agent, session=args.session, limit=args.limit, candidates=args.candidates)
    _print(args, result, review.short_text(result))
    return 0


@_explained
def cmd_timeline(args: argparse.Namespace) -> int:
    from lastro.protocol import timeline

    result = timeline.run(_target(args), args.claim)
    _print(args, result, timeline.short_text(result))
    return 0 if result["events"] else 1


@_explained
def cmd_sweep(args: argparse.Namespace) -> int:
    from lastro.protocol import brief, sweep

    target = _target(args)
    result = sweep.run(target, inventory_file=args.inventory)
    brief.write_brief_file(target)
    _print(args, result, sweep.short_text(result))
    return 0


@_explained
def cmd_agent_serve(args: argparse.Namespace) -> int:
    from lastro.protocol import server

    if not args.workspace and not args.nb_vault:
        resolve(workspace=None)  # raises with the sentence that says what to give
    server.serve(workspace=args.workspace, vault=args.nb_vault, host=args.host, port=args.port, transport=args.transport)
    return 0


@_explained
def cmd_install_block(args: argparse.Namespace) -> int:
    from pathlib import Path

    from lastro.protocol import block

    target = _target(args)
    root = Path(args.folder).resolve()
    lines = block.lines_for(target.brief_file, target.vault, block.language_of(target.profile))
    changes = block.plan_install(root, lines, create_missing=args.create_missing)
    result = block.report(changes, args.write, root)
    _print(args, result, block.short_text(result))
    return 0


@_explained
def cmd_uninstall_block(args: argparse.Namespace) -> int:
    from pathlib import Path

    from lastro.protocol import block

    root = Path(args.folder).resolve()
    result = block.report(block.plan_uninstall(root), args.write, root)
    _print(args, result, block.short_text(result))
    return 0


@_explained
def cmd_install_hook_v2(args: argparse.Namespace) -> int:
    from lastro.protocol import hook_v2

    target = _target(args)
    if args.nb_vault:
        result = hook_v2.install(args.folder, vault=str(target.vault), python=args.python, write=args.write)
    else:
        result = hook_v2.install(args.folder, workspace=str(target.workspace), notebook=args.notebook,
                                 python=args.python, write=args.write)
    _print(args, result, hook_v2.short_text(result))
    return 0


@_explained
def cmd_uninstall_hook_v2(args: argparse.Namespace) -> int:
    from lastro.protocol import hook_v2

    result = hook_v2.uninstall(args.folder, write=args.write)
    _print(args, result, hook_v2.short_text(result))
    return 0


@_explained
def cmd_init(args: argparse.Namespace) -> int:
    from lastro.protocol import init

    if args.new:
        result = init.new_notebook(args.folder, notebook=args.notebook, vault=args.init_vault)
        _print(args, result, init.short_text(result))
        return 0
    result = init.propose(args.folder, out=args.out, extra_exts=tuple(args.ext or ()))
    if args.write:
        result["written"] = str(init.write_proposal(result))
    _print(args, result, init.short_text(result) if not args.write else f"wrote {result['written']}")
    return 0


def _where(sub: argparse.ArgumentParser, profile: bool = False) -> None:
    sub.add_argument("--workspace", metavar="FILE", help="the workspace file (default: LASTRO_WORKSPACE)")
    sub.add_argument("--notebook", metavar="NAME", help="which notebook of the workspace (default: the only one with a vault)")
    sub.add_argument("--vault", dest="nb_vault", metavar="DIR", help="a notebook vault, instead of --workspace")
    if profile:
        sub.add_argument("--profile", metavar="FILE", help="with --vault: the notebook's lastro.yaml, for the sweep")


def register(add: Callable[..., argparse.ArgumentParser], with_json: Callable[[argparse.ArgumentParser], argparse.ArgumentParser]) -> None:
    """Add the protocol's commands to the main parser."""
    brief = with_json(add("brief", cmd_brief, "what holds for this agent, project, tool and task, by weight, and what blocks (also rewrites BRIEF.md in the vault)"))
    _where(brief, profile=True)
    brief.add_argument("--agent", help="claude-code, codex, antigravity: only what that agent reads")
    brief.add_argument("--project")
    brief.add_argument("--tool", help="a tool as you would say it (rclone, git)")
    brief.add_argument("--task-kind", help="a kind of task (push, sync, render)")
    brief.add_argument("--subject", help="a subject slug or a word of the title")
    brief.add_argument("--task", help="what the agent was asked: the claims it touches come first")
    brief.add_argument("--max-lines", type=int, default=60, help="the most lines (default 60); what does not fit is counted")
    brief.add_argument("--sweep-minutes", type=float, help="sweep first when the last sweep is older than this (default 30; 0 always; -1 never)")

    check = with_json(add("check-action", cmd_check_action, "before an action: the rules in force and the blocking items it touches; exit code 3 when it must not run"))
    _where(check)
    check.add_argument("action", nargs="+", help="the command or the sentence (quote it)")
    check.add_argument("--project")
    kind = check.add_mutually_exclusive_group()
    kind.add_argument("--command", action="store_true", help="read the action as a command line")
    kind.add_argument("--phrase", action="store_true", help="read the action as a sentence")

    ingest_cmd = with_json(add(
        "ingest", cmd_ingest,
        "bring findings found by your agent (in any text note or source code) into the vault as drafts, checking every quote against its file on disk",
    ))
    _where(ingest_cmd, profile=True)
    ingest_cmd.add_argument("--from", dest="source_file", required=True, metavar="FILE",
                            help="JSON Lines (or JSON array) of findings, or '-' to read stdin")
    ingest_cmd.add_argument("--root", metavar="DIR", help="base folder for relative paths (default: the notebook's root)")
    ingest_cmd.add_argument("--agent", default="agent", help="default agent name for findings that omit it")
    ingest_cmd.add_argument("--dry-run", action="store_true", help="check every quote and show potential conflicts without writing to the vault")
    ingest_cmd.add_argument("--strict", action="store_true", help="exit with code 1 if any finding is refused")

    capture = with_json(add("capture", cmd_capture, "an agent proposes a note: a draft linked to what exists, never in force on its own"))
    _where(capture)
    capture.add_argument("--text", required=True, help="one rule, decision, memory or state, at most 400 characters")
    capture.add_argument("--category", choices=("rule", "decision", "memory", "state"), default="rule")
    capture.add_argument("--agent", default="agent", help="who proposes it (claude-code, codex, antigravity)")
    capture.add_argument("--subject")
    capture.add_argument("--project", action="append")
    capture.add_argument("--tool", action="append")
    capture.add_argument("--task-kind", action="append")
    capture.add_argument("--source", metavar="PATH", help="the file the agent wrote it in, when the vault knows it")
    capture.add_argument("--line", type=int)
    capture.add_argument("--title")

    review = with_json(add("audit-review", cmd_audit_review, "hand the agent the new suspect pairs (a few per session), or record its verdicts as pair records"))
    _where(review)
    review.add_argument("--agent", required=True, help="the agent's name: it becomes the judge of its verdicts")
    review.add_argument("--session", help="the session id (default: the agent's day)")
    review.add_argument("--limit", type=int, default=10, help="pairs per session (default 10)")
    review.add_argument("--candidates", metavar="FILE", help="candidates.jsonl from `lastro pairs`, instead of the vault's claims")
    review.add_argument("--answers", metavar="FILE", help="the verdicts, JSON list or JSON Lines ('-' reads stdin)")

    timeline = with_json(add("timeline", cmd_timeline, "the history of one claim"))
    _where(timeline)
    timeline.add_argument("claim", help="the name of the claim")

    sweep = with_json(add("sweep", cmd_sweep, "incremental pass by hash: new, changed and vanished files, and how many touch a rule in force (no model)"))
    _where(sweep, profile=True)
    sweep.add_argument("--inventory", metavar="FILE", help="B1's inventory.jsonl, to compare with on the first sweep")

    serve = add("agent-serve", cmd_agent_serve, "run the MCP server v2 (brief, check, capture, audit_review, timeline)")
    _where(serve)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=17718)
    serve.add_argument("--transport", choices=("http", "stdio"), default="http")

    for name, func, text in (
        ("install-block", cmd_install_block, "put the managed block in CLAUDE.md, AGENTS.md and GEMINI.md of a folder (shows the diff; --write writes)"),
        ("uninstall-block", cmd_uninstall_block, "take the managed block out again, byte for byte (shows the diff; --write writes)"),
    ):
        sub = with_json(add(name, func, text))
        sub.add_argument("folder", metavar="FOLDER")
        if name == "install-block":
            _where(sub, profile=True)  # the profile also gives the language of the block
            sub.add_argument("--create-missing", action="store_true", help="also create the instruction files that do not exist")
        sub.add_argument("--write", action="store_true", help="write the change (default: only show the diff)")

    for name, func, text in (
        ("install-hook-v2", cmd_install_hook_v2, "put the v2 hook (brief at session start, check before a shell command) in FOLDER/.claude/settings.json"),
        ("uninstall-hook-v2", cmd_uninstall_hook_v2, "take the v2 hook out of FOLDER/.claude/settings.json"),
    ):
        sub = with_json(add(name, func, text))
        sub.add_argument("folder", metavar="FOLDER")
        if name == "install-hook-v2":
            _where(sub)
            sub.add_argument("--python", help="the interpreter the hook runs with (default: this one)")
        sub.add_argument("--write", action="store_true", help="write the change (default: only show the diff)")

    init = with_json(add("init", cmd_init, "propose a lastro.yaml for a notebook that exists, or create a minimal notebook with --new"))
    init.add_argument("folder", metavar="FOLDER")
    init.add_argument("--new", action="store_true", help="create a minimal notebook in a new or empty folder")
    init.add_argument("--notebook", help="with --new: the notebook's name (default: from the folder)")
    init.add_argument("--vault", dest="init_vault", metavar="DIR", help="with --new: where the vault goes (default: FOLDER/.lastro/vault)")
    init.add_argument("--out", metavar="FILE", help="where the proposal is written (default: FOLDER/lastro.yaml)")
    init.add_argument("--ext", action="append", metavar="EXT", help="also include another text note extension (for example --ext .notes)")
    init.add_argument("--write", action="store_true", help="write the proposal (never over an existing file)")
