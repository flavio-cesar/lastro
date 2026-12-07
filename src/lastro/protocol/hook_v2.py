"""The v2 hook for Claude Code: the brief when a session opens, the check before a shell command.

    python -m lastro.protocol.hook_v2 --workspace FILE [--notebook N]
    python -m lastro.protocol.hook_v2 --vault DIR

Claude Code sends the event on stdin and reads the answer on stdout:

    SessionStart   the brief (at most SESSION_LINES lines), as additional context; the
                   sweep runs first when it is due
    PreToolUse     for Bash and PowerShell, `check` on the command: a rule that says
                   `enforce: deny` refuses it (permissionDecision deny, with the rule and
                   its file); a blocking item or a rule in force that the command
                   touches comes back as additional context, each claim once per session

This file is new; the v1 hook (`lastro/hook.py`) is frozen and stays as it is.
Unlike the v1 hook it opens the vault (read-only, under the vault lock), so it
needs the Python that has Lastro installed: the installer writes the
interpreter's full path into the command. It never breaks a session: if
anything fails it prints nothing and exits 0. LASTRO_PROJECT names the project
for the scope of the rules; without it, every project's rules count.

    lastro install-hook-v2   FOLDER (--workspace FILE [--notebook N] | --vault DIR) [--write]
    lastro uninstall-hook-v2 FOLDER [--write]

write and take out the two hooks in FOLDER/.claude/settings.json, and nothing
else (other hooks, the v1 hook included, stay). Without --write they show the
diff. A settings file that held only these hooks goes away on uninstall.
"""

from __future__ import annotations

import difflib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

SESSION_LINES = 40
SESSION_DAYS = 7
MARK = "lastro.protocol.hook_v2"
SHELL_TOOLS = ("Bash", "PowerShell")


def _target(workspace: str | None, notebook: str | None, vault: str | None) -> Any:
    from lastro.protocol.context import resolve

    return resolve(workspace=workspace, notebook=notebook, vault=vault)


def _answer(event: str, text: str = "", deny: str = "") -> dict[str, Any] | None:
    output: dict[str, Any] = {"hookEventName": event}
    if deny:
        output["permissionDecision"] = "deny"
        output["permissionDecisionReason"] = deny
    if text:
        output["additionalContext"] = text
    return {"hookSpecificOutput": output} if (text or deny) else None


def _seen_file(target: Any, session: str | None) -> Path | None:
    if not session:
        return None
    from lastro.protocol.context import safe_file_part

    return target.state / "hook-sessions" / (safe_file_part(str(session)) + ".json")


def _load_seen(path: Path | None) -> set[str]:
    if path is None:
        return set()
    try:
        return set(json.loads(path.read_text(encoding="utf-8")).get("seen", []))
    except (OSError, ValueError, AttributeError):
        return set()


def _save_seen(path: Path | None, seen: set[str]) -> None:
    if path is None:
        return
    from lastro.protocol.context import write_json

    try:
        write_json(path, {"seen": sorted(seen)})
        cutoff = time.time() - SESSION_DAYS * 86400
        for old in path.parent.glob("*.json"):
            if old.stat().st_mtime < cutoff:
                old.unlink()
    except OSError:
        pass  # a hook that cannot remember still warns


def respond(raw: dict[str, Any], workspace: str | None = None, notebook: str | None = None,
            vault: str | None = None) -> dict[str, Any] | None:
    """The answer to one Claude Code hook event, or None when there is nothing to say."""
    from lastro.protocol import brief, check

    event = str(raw.get("hook_event_name") or "")
    target = _target(workspace, notebook, vault)
    project = os.environ.get("LASTRO_PROJECT", "").strip() or None
    if event == "SessionStart":
        result = brief.build(target, project=project, max_lines=SESSION_LINES)
        return _answer(event, result["markdown"].rstrip("\n"))
    if event != "PreToolUse" or str(raw.get("tool_name") or "") not in SHELL_TOOLS:
        return None
    tool_input = raw.get("tool_input") or {}
    command = str(tool_input.get("command") or "") if isinstance(tool_input, dict) else ""
    if not command.strip():
        return None
    result = check.run(target, command, project=project, as_command=True)
    if result["verdict"] == "deny":
        entry = result["denies"][0]
        reason = f"Lastro: `{entry['name']}` denies this command. {entry['text']}"
        if entry["where"]:
            reason += f" (source: {entry['where']})"
        return _answer(event, deny=reason)
    seen_path = _seen_file(target, raw.get("session_id"))
    seen = _load_seen(seen_path)
    fresh = dict(result, warnings=[w for w in result["warnings"] if w["name"] not in seen])
    if not fresh["warnings"] and not fresh["blocking"]:
        return None
    _save_seen(seen_path, seen | {w["name"] for w in fresh["warnings"]})
    return _answer(event, "Lastro, about this command:\n" + check.render(fresh))


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    options: dict[str, str | None] = {"--workspace": None, "--notebook": None, "--vault": None}
    for i, arg in enumerate(args):
        if arg in options and i + 1 < len(args):
            options[arg] = args[i + 1]
    try:
        raw = json.load(sys.stdin)
    except ValueError:
        raw = {}
    try:
        reply = respond(raw if isinstance(raw, dict) else {}, options["--workspace"], options["--notebook"], options["--vault"])
    except Exception:  # noqa: BLE001 - a hook must never take the session down with it
        reply = None
    if reply is not None:
        sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
    return 0


# --- the installer ---------------------------------------------------------------------------


def command_line(python: str, workspace: str | None, notebook: str | None, vault: str | None) -> str:
    parts = [f'"{Path(python).as_posix()}"', "-m", MARK]
    if vault:
        parts += ["--vault", f'"{Path(vault).as_posix()}"']
    else:
        parts += ["--workspace", f'"{Path(workspace or "").as_posix()}"']
        if notebook:
            parts += ["--notebook", notebook]
    return " ".join(parts)


def settings_entries(command: str) -> dict[str, list[dict[str, Any]]]:
    hook = {"type": "command", "command": command, "timeout": 15}
    return {
        "SessionStart": [{"matcher": "startup|resume|clear|compact", "hooks": [dict(hook)]}],
        "PreToolUse": [{"matcher": "|".join(SHELL_TOOLS), "hooks": [dict(hook)]}],
    }


def _is_ours(entry: Any) -> bool:
    return MARK in json.dumps(entry)


def _read_settings(path: Path) -> tuple[dict[str, Any], bytes | None]:
    from lastro.protocol.context import ProtocolError

    if not path.is_file():
        return {}, None
    data = path.read_bytes()
    try:
        settings = json.loads(data.decode("utf-8-sig"))
    except ValueError as exc:
        raise ProtocolError(f"{path} is not valid JSON ({exc}); fix it by hand, Lastro will not overwrite it") from exc
    if not isinstance(settings, dict):
        raise ProtocolError(f"{path} does not hold a JSON object")
    return settings, data


def _dump(settings: dict[str, Any]) -> bytes:
    return (json.dumps(settings, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _folder(folder: str | Path) -> Path:
    from lastro.protocol.context import ProtocolError

    root = Path(folder).expanduser().resolve()
    if not root.is_dir():
        raise ProtocolError(f"{root} is not a folder")
    if root == Path.home().resolve() or root.name in (".claude", ".codex", ".gemini"):
        raise ProtocolError(f"{root} is a home or agent configuration folder; the hook goes in a project folder")
    return root


def _diff(path: Path, before: bytes | None, after: bytes | None, root: Path) -> str:
    name = path.relative_to(root).as_posix()
    old = (before or b"").decode("utf-8-sig").splitlines(keepends=True)
    new = (after or b"").decode("utf-8").splitlines(keepends=True)
    return "".join(difflib.unified_diff(old, new, "/dev/null" if before is None else f"a/{name}",
                                        "/dev/null" if after is None else f"b/{name}"))


def _finish(root: Path, path: Path, before: bytes | None, after: bytes | None, write: bool) -> dict[str, Any]:
    action = "unchanged" if before == after else "create" if before is None else "delete" if after is None else "update"
    if write and action != "unchanged":
        if after is None:
            path.unlink()
            for folder in (path.parent,):
                try:
                    folder.rmdir()  # only an empty .claude goes
                except OSError:
                    pass
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(after)
    return {"folder": str(root), "file": path.relative_to(root).as_posix(), "action": action, "written": write,
            "diff": "" if action == "unchanged" else _diff(path, before, after, root)}


def install(folder: str | Path, workspace: str | None = None, notebook: str | None = None, vault: str | None = None,
            python: str | None = None, write: bool = False) -> dict[str, Any]:
    root = _folder(folder)
    path = root / ".claude" / "settings.json"
    settings, before = _read_settings(path)
    command = command_line(python or sys.executable, workspace, notebook, vault)
    hooks = settings.setdefault("hooks", {})
    for event, entries in settings_entries(command).items():
        kept = [entry for entry in hooks.get(event, []) if not _is_ours(entry)]
        hooks[event] = kept + entries
    after = _dump(settings)
    if before is not None and json.loads(before.decode("utf-8-sig")) == settings:
        after = before  # already there: not even the spacing changes
    return _finish(root, path, before, after, write)


def uninstall(folder: str | Path, write: bool = False) -> dict[str, Any]:
    root = _folder(folder)
    path = root / ".claude" / "settings.json"
    settings, before = _read_settings(path)
    if before is None:
        return {"folder": str(root), "file": ".claude/settings.json", "action": "unchanged", "written": write, "diff": ""}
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
    if not changed:
        return _finish(root, path, before, before, write)
    if not hooks:
        settings.pop("hooks", None)
    after = _dump(settings) if any(v not in ({}, [], None, "") for v in settings.values()) else None
    return _finish(root, path, before, after, write)


def short_text(result: dict[str, Any]) -> str:
    lines = [result["diff"].rstrip("\n")] if result["diff"] else []
    lines.append(f"{result['file']}: {result['action']}")
    if not result["written"] and result["action"] != "unchanged":
        lines.append("dry run: nothing was written. Run again with --write to write it.")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
