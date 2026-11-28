# Which agent gets what

Lastro reaches an agent in three ways. This page says which of them were tried with which agent, on what date, and what was not tried. A line appears here only after a run that anyone can repeat with the script named next to it.

| Way | What it does |
|---|---|
| Hook at session start | The agent opens with the rules that hold everywhere, in full, and the other rules in force by title, most severe first, inside 1,500 characters. Titles that do not fit are counted in a last line. |
| Hook before a tool | The hook runs before a command. A rule with `enforce: deny ...` refuses the command and says what to do instead. Otherwise the hook attaches the full text of the rules about that action, and the agent reads it with the result of the command. |
| MCP server | The agent asks: `rules_for`, `why`, `conflicts`, `to_review`, `cypher_readonly`. It can also `draft_rule`. It cannot promote. |

There is also one short line for `CLAUDE.md`, `AGENTS.md` and `GEMINI.md` that tells the agent the server exists. `lastro install` writes it. Its effect on behaviour was not measured.

## Tested

All runs: Windows 11, Python 3.10, 28 November 2026, headless mode, on a throwaway copy of the starter vault. The hook is `src/lastro/hook.py` and the project files are what `lastro install` writes.

| Agent | Way | Result | Time | Repeat it with |
|---|---|---|---|---|
| Claude Code 2.1.220, Haiku | MCP server passed for one run (`--mcp-config`, `--strict-mcp-config`) | `rules_for` returned the expected rule | 17.1 s | `python tools/live_check_claude_code.py --only mcp` |
| Claude Code 2.1.220, Haiku | Session start hook from the project's `.claude/settings.json`, in `claude -p` | The model listed the 3 `[lastro:name]` tags, one for each rule the opening text carries in full | 8.8 s | `... --only hook` |
| Claude Code 2.1.220, Haiku | Hook before `git push` | The full rule about pushing was not in the opening text and reached the model with the command | 10.5 s | `... --only action` |
| Claude Code 2.1.220, Haiku | Hook refusing a command | The command was tried and refused. The answer carried what to do instead, and Claude Code recorded the refusal | 7.4 s | `... --only deny` |
| Codex CLI 0.166.0 | MCP server passed for one run (`-c 'mcp_servers.lastro.url="..."'`) | `rules_for` returned the expected rule | 27.9 s | `python tools/live_check_other_agents.py --only codex-mcp` |
| Antigravity CLI (`agy`) 1.5.18 | Session start hook from the project's `.agents/hooks.json`, in `agy -p` | The model listed the same 3 tags | 12.3 s | `... --only agy-start` |
| Antigravity CLI 1.5.18 | Hook refusing a command (`run_command`) | Refused, with what to do instead | 30.2 s | `... --only agy-deny` |
| Antigravity CLI 1.5.18 | MCP server from the project's `.agents/mcp_config.json` | `rules_for` returned the expected rule | 19.7 s | `... --only agy-mcp` |

The live checks use the login of each CLI and a little of its quota. They are not part of the test suite. The suite covers the same hook with events written by hand (`tests/test_hook.py`) and the server over real HTTP (`tests/test_mcp.py`).

How long the hook takes, measured on the same machine with `python tools/hook_latency.py`, 20 runs each, 32 rules in the vault: 153 ms median for a session start and 148 ms before a command (worst 237 ms). Almost all of it is the Python interpreter starting. The hook reads one JSON file and never opens the Relate store.

## What each agent can and cannot do

- **Claude Code** lets a hook attach text to a tool call. The agent reads it with the result of the command: early enough for the next step, too late to change that command. To stop a command, a rule needs `enforce: deny`. That is why the opening text lists the other rules by title.
- **Antigravity** has no text injection around a tool: a hook there can only allow or refuse. It gets the same opening text, and before a command only refusals.
- **Codex** loads hooks only from the user's configuration, and only after the user trusts them. Lastro never writes outside the project folder, so it does not install hooks for Codex. Codex gets the short line in `AGENTS.md` and the MCP server passed per run.

## Not tested

| What | Why it matters |
|---|---|
| Interactive sessions. Every run above is headless (`-p`, `exec`) | Hooks and MCP approval can behave differently with a person at the keyboard |
| The session start hook after a real compaction | The `compact` case is covered by a test with a hand-written event, not by a live session |
| Hooks inside subagents | The Claude Code documentation says they run there; not tried |
| macOS and Linux with a live agent | The test suite runs in CI on Ubuntu and Windows, and on macOS when asked for; the live checks ran on Windows only |
| Codex hooks | They need a change to the user's configuration, which Lastro does not make |
| Antigravity in the IDE and the desktop app | Only the CLI was tried |
| Cursor, Copilot and other agents | Out of scope |
| Whether an agent obeys a rule it was given | That is what the evaluation measures. Delivery is not obedience |

## Wiring a project

```
python -m lastro install path/to/project            # all three agents
python -m lastro install path/to/project --agent claude-code
python -m lastro uninstall path/to/project          # takes out exactly what install put in
python -m lastro serve                              # the MCP server, on http://127.0.0.1:17717/mcp
```

`install` refuses a home or agent configuration folder. It merges with what the project already has and never overwrites a settings file it cannot parse. The hook calls `python`, or `python3` when that is what the system has; pass `--python` to choose.

The hook finds the rules in the nearest `.lastro/index.json`, in the project folder or one of its parents. `python -m lastro sync` writes that file next to the vault. If the vault lives somewhere else, set `LASTRO_INDEX` to the file. The project a session belongs to is the name of its folder, or `LASTRO_PROJECT`.

A deny is a safety net for the usual form of a command, not a sandbox. The hook reads the command line: it sees through `bash -c "..."` and quoted arguments, and it does not follow scripts, aliases or variables.
