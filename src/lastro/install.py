"""Wire an agent to Lastro inside one project folder, and take the wiring out again.

Everything goes into the project: hook files, the project's own agent
settings and a short marked block in its instruction file. Nothing is written
to the user's home configuration (`~/.claude`, `~/.codex`, `~/.gemini`), so
removing the project folder, or running `lastro uninstall`, leaves no trace.

    claude-code   .claude/hooks/lastro_hook.py, .claude/settings.json (two hooks),
                  .mcp.json (the lastro server), CLAUDE.md (the short line)
    codex         AGENTS.md (the short line). The MCP server is passed per run.
    agy           .agents/hooks/lastro_hook.py, .agents/hooks.json,
                  .agents/mcp_config.json, GEMINI.md (the short line)
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from lastro.guard import GuardError

AGENTS = ("claude-code", "codex", "agy")
DEFAULT_URL = "http://127.0.0.1:17717/mcp"
HOOK_NAME = "lastro_hook.py"
START, END = "<!-- lastro:start -->", "<!-- lastro:end -->"

# One line an agent reads at every start. It points at the tool; it does not copy the rules.
SHORT_LINE = (
    "This workspace keeps its rules in Lastro. Before a step that is hard to undo (removing, syncing, "
    "pushing, publishing, posting, changing a server), call the `rules_for` tool of the `lastro` MCP "
    "server with the project, the tool and the kind of task, and follow what comes back. "
    "When the user corrects you, record the lesson with `draft_rule`."
)
INSTRUCTION_FILES = {"claude-code": "CLAUDE.md", "codex": "AGENTS.md", "agy": "GEMINI.md"}
CODEX_FLAG = "-c 'mcp_servers.lastro.url=\"{url}\"'"


def hook_source() -> Path:
    return Path(__file__).with_name("hook.py")


def python_command() -> str:
    """The interpreter name a hook command should use on this machine."""
    for name in ("python", "python3"):
        if shutil.which(name):
            return name
    return "python"


def _project(folder: str | Path) -> Path:
    project = Path(folder).expanduser().resolve()
    if not project.is_dir():
        raise GuardError(f"{project} is not a folder")
    home = Path.home().resolve()
    if project == home or project.name in (".claude", ".codex", ".gemini"):
        raise GuardError(
            f"{project} is a home or agent configuration folder. Lastro only installs into a project folder"
        )
    return project


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise GuardError(f"{path} is not valid JSON ({exc}). Fix it by hand; Lastro will not overwrite it") from exc
    if not isinstance(data, dict):
        raise GuardError(f"{path} does not hold a JSON object")
    return data


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def _leave(path: Path, data: dict[str, Any]) -> None:
    """Write what is left of a settings file. When only empty containers are left, the file goes."""
    if any(value not in ({}, [], None, "") for value in data.values()):
        _write_json(path, data)
    elif path.is_file():
        path.unlink()


def _drop_if_empty(*folders: Path) -> None:
    for folder in folders:
        try:
            folder.rmdir()  # only an empty folder goes
        except OSError:
            pass


def _is_ours(entry: Any) -> bool:
    return HOOK_NAME in json.dumps(entry)


def _block(text: str) -> str:
    return f"{START}\n{text}\n{END}\n"


def _put_block(path: Path, text: str) -> str:
    current = path.read_text(encoding="utf-8") if path.is_file() else ""
    block = _block(text)
    if START in current and END in current:
        head, rest = current.split(START, 1)
        updated = head + block + rest.split(END, 1)[1].lstrip("\n")
        action = "updated"
    else:
        updated = current + ("\n" if current and not current.endswith("\n\n") else "") + block
        action = "added to" if current else "created"
    if updated != current:
        path.write_bytes(updated.encode("utf-8"))
    return action


def _drop_block(path: Path) -> bool:
    if not path.is_file():
        return False
    current = path.read_text(encoding="utf-8")
    if START not in current or END not in current:
        return False
    head, rest = current.split(START, 1)
    updated = (head.rstrip("\n") + "\n" + rest.split(END, 1)[1].lstrip("\n")).lstrip("\n")
    if updated.strip():
        path.write_bytes(updated.encode("utf-8"))
    else:
        path.unlink()  # the file held nothing but our block
    return True


# --- Claude Code ------------------------------------------------------------


def claude_settings(python: str) -> dict[str, Any]:
    command = f"{python} -I .claude/hooks/{HOOK_NAME}"
    hook = {"type": "command", "command": command, "timeout": 10}
    return {
        "SessionStart": [{"matcher": "startup|resume|clear|compact", "hooks": [dict(hook)]}],
        "PreToolUse": [{"matcher": "Bash|PowerShell", "hooks": [dict(hook)]}],
    }


def _install_claude(project: Path, python: str, url: str) -> list[str]:
    hook = project / ".claude" / "hooks" / HOOK_NAME
    hook.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(hook_source(), hook)

    settings_path = project / ".claude" / "settings.json"
    settings = _read_json(settings_path)
    hooks = settings.setdefault("hooks", {})
    for event, entries in claude_settings(python).items():
        kept = [entry for entry in hooks.get(event, []) if not _is_ours(entry)]
        hooks[event] = kept + entries
    _write_json(settings_path, settings)

    mcp_path = project / ".mcp.json"
    mcp = _read_json(mcp_path)
    mcp.setdefault("mcpServers", {})["lastro"] = {"type": "http", "url": url}
    _write_json(mcp_path, mcp)

    action = _put_block(project / "CLAUDE.md", SHORT_LINE)
    return [
        f"wrote .claude/hooks/{HOOK_NAME}",
        "set the SessionStart and PreToolUse hooks in .claude/settings.json",
        f"set the lastro server in .mcp.json ({url})",
        f"{action} CLAUDE.md",
    ]


def _uninstall_claude(project: Path) -> list[str]:
    done = []
    hook = project / ".claude" / "hooks" / HOOK_NAME
    if hook.is_file():
        hook.unlink()
        done.append(f"removed .claude/hooks/{HOOK_NAME}")
    settings_path = project / ".claude" / "settings.json"
    settings = _read_json(settings_path)
    hooks = settings.get("hooks", {})
    changed = False
    for event in list(hooks):
        kept = [entry for entry in hooks[event] if not _is_ours(entry)]
        if len(kept) != len(hooks[event]):
            changed = True
            if kept:
                hooks[event] = kept
            else:
                del hooks[event]
    if changed:
        if not hooks:
            settings.pop("hooks", None)
        _leave(settings_path, settings)
        done.append("took the Lastro hooks out of .claude/settings.json")
    mcp_path = project / ".mcp.json"
    mcp = _read_json(mcp_path)
    if "lastro" in mcp.get("mcpServers", {}):
        del mcp["mcpServers"]["lastro"]
        _leave(mcp_path, mcp)
        done.append("took the lastro server out of .mcp.json")
    if _drop_block(project / "CLAUDE.md"):
        done.append("took the Lastro line out of CLAUDE.md")
    _drop_if_empty(project / ".claude" / "hooks", project / ".claude")
    return done


# --- Codex ------------------------------------------------------------------


def _install_codex(project: Path, python: str, url: str) -> list[str]:
    action = _put_block(project / "AGENTS.md", SHORT_LINE)
    return [
        f"{action} AGENTS.md",
        "Codex reads MCP servers from the user configuration, which Lastro does not touch. "
        f"Pass the server for one run with: codex exec {CODEX_FLAG.format(url=url)} ...",
    ]


def _uninstall_codex(project: Path) -> list[str]:
    return ["took the Lastro line out of AGENTS.md"] if _drop_block(project / "AGENTS.md") else []


# --- Antigravity (agy) ------------------------------------------------------


def agy_hooks(python: str) -> dict[str, Any]:
    # Antigravity runs a project hook from the folder that holds hooks.json, which is .agents/.
    base = f"{python} -I hooks/{HOOK_NAME} --agent agy --event"
    return {
        "SessionStart": [{"type": "command", "command": f"{base} SessionStart", "timeout": 10}],
        "PreToolUse": [
            {"matcher": "run_command", "hooks": [{"type": "command", "command": f"{base} PreToolUse", "timeout": 10}]}
        ],
    }


def _install_agy(project: Path, python: str, url: str) -> list[str]:
    hook = project / ".agents" / "hooks" / HOOK_NAME
    hook.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(hook_source(), hook)

    hooks_path = project / ".agents" / "hooks.json"
    hooks = _read_json(hooks_path)
    hooks["lastro"] = agy_hooks(python)
    _write_json(hooks_path, hooks)

    mcp_path = project / ".agents" / "mcp_config.json"
    mcp = _read_json(mcp_path)
    mcp.setdefault("mcpServers", {})["lastro"] = {"serverUrl": url}
    _write_json(mcp_path, mcp)

    action = _put_block(project / "GEMINI.md", SHORT_LINE)
    return [
        f"wrote .agents/hooks/{HOOK_NAME}",
        "set the lastro hooks in .agents/hooks.json",
        f"set the lastro server in .agents/mcp_config.json ({url})",
        f"{action} GEMINI.md",
    ]


def _uninstall_agy(project: Path) -> list[str]:
    done = []
    hook = project / ".agents" / "hooks" / HOOK_NAME
    if hook.is_file():
        hook.unlink()
        done.append(f"removed .agents/hooks/{HOOK_NAME}")
    for name, key, what in (("hooks.json", None, "hooks"), ("mcp_config.json", "mcpServers", "server")):
        path = project / ".agents" / name
        data = _read_json(path)
        holder = data.get(key, {}) if key else data
        if "lastro" in holder:
            del holder["lastro"]
            _leave(path, data)
            done.append(f"took the lastro {what} out of .agents/{name}")
    if _drop_block(project / "GEMINI.md"):
        done.append("took the Lastro line out of GEMINI.md")
    _drop_if_empty(project / ".agents" / "hooks", project / ".agents")
    return done


_INSTALL = {"claude-code": _install_claude, "codex": _install_codex, "agy": _install_agy}
_UNINSTALL = {"claude-code": _uninstall_claude, "codex": _uninstall_codex, "agy": _uninstall_agy}


def _agents(names: list[str] | tuple[str, ...]) -> list[str]:
    wanted = list(names) or list(AGENTS)
    for name in wanted:
        if name not in AGENTS:
            raise GuardError(f"'{name}' is not an agent Lastro knows (known: {', '.join(AGENTS)})")
    return wanted


def install(
    folder: str | Path, agents: list[str] | tuple[str, ...] = (), python: str = "", url: str = DEFAULT_URL
) -> dict[str, list[str]]:
    """Wire the given agents (default: all three) inside `folder`. Safe to run again."""
    project = _project(folder)
    python = python or python_command()
    return {name: _INSTALL[name](project, python, url) for name in _agents(agents)}


def uninstall(folder: str | Path, agents: list[str] | tuple[str, ...] = ()) -> dict[str, list[str]]:
    """Take out exactly what `install` put in. Other hooks, servers and text are left alone.

    A settings file or a folder that held nothing but Lastro is removed, so a
    project that had none of them ends up with none of them.
    """
    project = _project(folder)
    return {name: _UNINSTALL[name](project) for name in _agents(agents)}
