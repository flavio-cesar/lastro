"""B8: the agent protocol. What an agent calls, day to day, on a notebook vault.

The engine is the agent the person already has (Claude Code, Codex,
Antigravity, any agent that reads CLAUDE.md, AGENTS.md or GEMINI.md). The
agent calls Lastro; Lastro never calls the agent.

    context.py    which vault a command works on (--workspace/--notebook or --vault),
                  and where the protocol keeps its state (<vault>/.lastro/protocol/)
    match.py      how an action or a task touches a claim: deny phrases, tool and
                  task words, shared content words, public or irreversible actions
    sweep.py      the incremental pass by hash: new, changed and vanished files,
                  and how many touch a claim in force (no model)
    brief.py      what holds for this agent, project, tool and task, by weight, with
                  the blocking items first; regenerates BRIEF.md in the vault
    check.py      before an action: the rules and blocking items it touches, with
                  the file and line; refuses when a rule says `enforce: deny`
    capture.py    an agent proposes a note: a draft node, linked to what exists,
                  never in force on its own
    review.py     audit_review: new suspect pairs for the agent, a limit per session,
                  its verdicts kept as `pair` records (level cheap, judge = the agent)
    timeline.py   the history of one claim (the `timeline` named query)
    block.py      the managed block in CLAUDE.md, AGENTS.md and GEMINI.md
    hook_v2.py    the Claude Code hook: the brief at session start, the check before a
                  shell command; and its installer for a project folder
    init.py       propose a lastro.yaml for an existing notebook, or create a minimal one
    server.py     the MCP server v2: brief, check, capture, audit_review, timeline
    cli.py        the commands, registered in lastro/cli.py

Commands (the names avoid the v1 commands `check`, `serve`, `install` and `uninstall`):

    lastro brief             lastro check-action      lastro capture
    lastro audit-review      lastro timeline          lastro sweep
    lastro agent-serve       lastro install-block     lastro uninstall-block
    lastro install-hook-v2   lastro uninstall-hook-v2 lastro init

Only the Lastro process writes in a vault: every write opens the vault, does one
thing and closes it again under the vault lock. Nothing here writes in a notebook
except `init --new` (a notebook it creates) and the block and hook installers,
which show the diff and write only with --write.
"""

from __future__ import annotations
