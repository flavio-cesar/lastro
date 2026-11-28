#!/usr/bin/env python3
"""The Lastro hook: hand an agent the rules that hold, at the moment they matter.

One script for three agents. It reads the event the agent sends on stdin and
answers on stdout in that agent's format:

    session start    the rules that hold everywhere, in full, and the other
                     rules in force for the project by title, most severe
                     first, as far as the limit of characters goes
    before a tool    a refusal when a rule denies the command. Otherwise the
                     full text of the rules about this action that the session
                     has not read yet. The agent reads that text together with
                     the result of the command, so only a refusal stops one.

It reads `index.json` and nothing else. It never opens the Relate store,
because a second opener can break a save in progress. It needs only the
standard library, so it runs with whatever Python is on PATH.

    python -I lastro_hook.py                     Claude Code and Codex: the event names itself
    python -I lastro_hook.py --agent agy --event SessionStart
    python -I lastro_hook.py --agent agy --event PreToolUse

This file is `lastro/hook.py` in the package. `lastro install` copies it,
unchanged, into the project of each agent as `lastro_hook.py`.

Where the index is: LASTRO_INDEX, or the nearest `.lastro/index.json` in the
project folder or one of its parents. Which project this is: LASTRO_PROJECT,
or the name of the project folder.

The hook never breaks a session. If anything is missing it prints nothing.
"""

import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

LIMIT = 1500
SESSION_DAYS = 7
SEVERITY = {"high": 0, "medium": 1, "low": 2}
HEADERS = {
    "active": "Lastro rules in force here. Each one comes from a past incident; follow them.",
    "under_review": "Under review: what these depended on has changed. Ask before relying on them.",
    "more": "(+{n} more: ask the lastro rules_for tool)",
    "action": "Lastro rules about this action. Each one comes from a past incident; follow them.",
    "titles": "Also in force, by title (the full rule comes with its action, or from the lastro rules_for tool):",
}
FRESH_START = ("compact", "clear")  # the earlier deliveries are gone from the context: start again
SHELLS = ("bash", "sh", "zsh", "dash", "pwsh", "powershell", "cmd", "wsl", "sudo", "env")
_SAFE_ID = re.compile(r"[^A-Za-z0-9_.-]")


# --- reading the index ------------------------------------------------------


def find_index(start):
    override = os.environ.get("LASTRO_INDEX", "").strip()
    if override:
        return Path(override)
    for folder in [start, *start.parents][:6]:
        candidate = folder / ".lastro" / "index.json"
        if candidate.is_file():
            return candidate
    return None


def is_past(value, today):
    """Same rule as lastro.lifecycle.is_past: a date cut to a month or a year covers the period."""
    value = (value or "").strip()
    return bool(value) and value < today[: len(value)]


def entries(index, today):
    """The rules of the index, with one that ran out since the file was written moved to review."""
    result = []
    for entry in index.get("rules", []):
        if entry.get("status") == "active" and is_past(entry.get("valid_until"), today):
            reason = "valid_until {} passed (noticed on {})".format(entry["valid_until"], today)
            entry = dict(entry, status="under_review", review_reason=reason)
            entry["line"] = "- {} {} ({})".format(entry["tag"], entry["title"], reason)
        result.append(entry)
    return result


def axis_matches(linked, asked):
    return not linked or asked in linked or not asked


# --- recognising an action --------------------------------------------------


def _word(token):
    """A word of a command line, lowercase: 'C:/tools/Robocopy.exe' reads as 'robocopy', '/MIR' stays '/mir'.

    A quoted phrase keeps its spaces, so it never equals a command word.
    """
    token = token.strip().strip("[],$").lower().replace("\\", "/")
    if " " in token and "/" not in token.split(" ", 1)[0]:
        return token  # a quoted phrase, not a path with spaces in it
    if "/" in token[1:] and not token.startswith("-"):
        token = token.rstrip("/").rsplit("/", 1)[-1]
    return token[:-4] if token.endswith(".exe") else token


def segments(command, depth=0):
    """A command line as lists of words, one list per simple command.

    Quotes are respected: a quoted message is one word, so a commit message that
    mentions a command is not mistaken for it. The quoted argument of a shell
    (bash -c "...", pwsh -Command "...") is read as a command line of its own.
    """
    found, nested = [], []
    words, token, quote, quoted = [], "", "", ""

    def close_segment():
        nonlocal words, token
        if token:
            words.append(token)
        if words:
            found.append(words)
        words, token = [], ""

    for ch in (command or "") + "\n":
        if quote:
            if ch == quote:
                quote = ""
                if " " in quoted.strip():
                    nested.append((len(found), quoted))
                quoted = ""
            else:
                token += ch
                quoted += ch
        elif ch in "\"'":
            quote = ch
        elif ch in ";|&\n(){}`":
            close_segment()
        elif ch.isspace():
            if token:
                words.append(token)
            token = ""
        else:
            token += ch
    close_segment()

    result = [[word for word in map(_word, words) if word] for words in found]
    if depth < 2:
        for position, text in nested:
            if position < len(result) and result[position] and result[position][0] in SHELLS:
                result.extend(segments(text, depth + 1))
    return [words for words in result if words]


def phrase_in(words, phrase):
    """True when the words of `phrase` appear in order and the first one is where a command word sits."""
    wanted = [_word(t) for t in phrase.split() if _word(t)]
    if not wanted:
        return False
    position = 0
    for index, word in enumerate(words):
        if word == wanted[position]:
            if position == 0 and index > 3:
                return False  # deep inside the line: an argument or a message, not the command
            position += 1
            if position == len(wanted):
                return True
    return False


def matches(command, phrases):
    return any(phrase_in(words, phrase) for words in segments(command) for phrase in phrases)


def recognise(index, tool_name, command):
    """Which tools and kinds of task of the vault this action is, by the words in `match`."""
    text = "{} ; {}".format(tool_name or "", command or "")
    triggers = index.get("triggers", {})
    tools = sorted(name for name, phrases in triggers.get("tools", {}).items() if matches(text, phrases))
    kinds = sorted(name for name, phrases in triggers.get("task_kinds", {}).items() if matches(text, phrases))
    return tools, kinds


def about_action(entry, tools, kinds):
    """A rule is about this action when it names one of its tools or kinds of task, and no axis disagrees."""
    rule_tools, rule_kinds = entry.get("tools") or [], entry.get("task_kinds") or []
    if not rule_tools and not rule_kinds:
        return False
    if rule_tools and not set(rule_tools) & set(tools):
        return False
    if rule_kinds and not set(rule_kinds) & set(kinds):
        return False
    return True


def arrives_before_action(entry, index):
    """True when the before-tool hook can recognise every action this rule is about.

    A rule about rendering and uploading counts only if the hook knows the
    words of both. A rule it cannot recognise never arrives with an action, so
    it is the first to get its full text when the session opens.
    """
    tools, kinds = entry.get("tools") or [], entry.get("task_kinds") or []
    if not tools and not kinds:
        return False
    triggers = index.get("triggers", {})
    known_tools, known_kinds = triggers.get("tools", {}), triggers.get("task_kinds", {})
    return all(t in known_tools for t in tools) and all(k in known_kinds for k in kinds)


def denial(rules, command):
    """The first rule in force whose `enforce: deny ...` matches the command, or None."""
    for entry in rules:
        enforce = (entry.get("enforce") or "").strip()
        if entry.get("status") != "active" or not enforce.lower().startswith("deny "):
            continue
        alternatives = [part.strip() for part in enforce[5:].split("|") if part.strip()]
        if matches(command, alternatives):
            return entry
    return None


# --- what the session has already been given --------------------------------


def session_file(index_path, session_id):
    if not session_id:
        return None
    return index_path.parent / "sessions" / (_SAFE_ID.sub("_", str(session_id))[:80] + ".json")


def load_seen(path):
    if path is None:
        return []
    try:
        return list(json.loads(path.read_text(encoding="utf-8")).get("seen", []))
    except (OSError, ValueError, AttributeError):
        return []


def save_seen(path, seen):
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        scratch = path.with_name("{}.{}.tmp".format(path.name, os.getpid()))
        scratch.write_text(json.dumps({"seen": sorted(set(seen))}), encoding="utf-8")
        os.replace(str(scratch), str(path))
        cutoff = time.time() - SESSION_DAYS * 86400
        for old in path.parent.glob("*.json"):
            if old.stat().st_mtime < cutoff:
                old.unlink()
    except OSError:
        pass  # a hook that cannot remember still delivers


# --- the text an agent receives ---------------------------------------------


def render(active, review, limit, headers, first="active"):
    lines = []
    if active:
        lines.append(headers.get(first, HEADERS[first]))
        lines.extend(entry["line"] for entry in active)
    if review:
        lines.append(headers.get("under_review", HEADERS["under_review"]))
        lines.extend(entry["line"] for entry in review)
    full = "\n".join(lines)
    if len(full) <= limit:
        return full, [entry["slug"] for entry in active + review]

    total = len(active) + len(review)
    budget = limit - 60
    kept, size = [], 0
    for line in lines:
        extra = len(line) + (1 if kept else 0)
        if size + extra > budget:
            break
        kept.append(line)
        size += extra
    while kept and not kept[-1].startswith("- "):
        kept.pop()
    shown = [entry["slug"] for entry in active + review if entry["line"] in kept]
    kept.append(headers.get("more", HEADERS["more"]).format(n=total - len(shown)))
    return "\n".join(kept), shown


def split(rules):
    return [r for r in rules if r.get("status") == "active"], [r for r in rules if r.get("status") != "active"]


def by_severity(entry):
    return (SEVERITY.get(entry.get("severity"), 9), entry.get("slug", ""))


def is_scoped(entry):
    return bool(entry.get("tools") or entry.get("task_kinds"))


def session_start(index, here, seen, limit, headers):
    """What a session opens with. Returns (text, slugs delivered in full).

    Nobody knows the task yet, so, inside `limit` characters:

    1. the rules that hold everywhere come in full, with their reason;
    2. the other rules in force are listed by title, most severe first, so
       the agent knows they exist before it acts;
    3. if room is left, the rules no command will ever announce are raised
       from a title to their full text.

    When it does not all fit, the reasons of the general rules go first (they
    come back with `why` or `rules_for`), then the least severe titles.

    A rule that is listed by title is not counted as delivered: its full text
    still comes once, with the action it is about.
    """
    fresh = [entry for entry in here if entry["slug"] not in seen]
    full_active, full_review = split(sorted((e for e in fresh if not is_scoped(e)), key=by_severity))
    scoped = sorted((e for e in fresh if is_scoped(e)), key=by_severity)

    def header(name):
        return headers.get(name, HEADERS[name])

    def compose(active, review, titles, left_out, reasons=True):
        lines = []
        if active:
            lines.append(header("active"))
            lines.extend(entry["line"] if reasons else "- {} {}".format(entry["tag"], entry["rule"]) for entry in active)
        if review:
            lines.append(header("under_review"))
            lines.extend(entry["line"] for entry in review)
        if titles:
            lines.append(header("titles"))
            lines.extend(
                "- " + entry["title"] + ("" if entry["status"] == "active" else " (under review)") for entry in titles
            )
        if left_out:
            lines.append(header("more").format(n=left_out))
        return "\n".join(lines)

    if len(compose(full_active, full_review, [], len(scoped))) > limit:
        # The general rules alone do not fit: keep what fits and count the rest.
        text, shown = render(full_active, full_review, limit, headers)
        hidden = len(full_active) + len(full_review) - len(shown) + len(scoped)
        return "\n".join(text.splitlines()[:-1] + [header("more").format(n=hidden)]), shown

    titles, left_out = list(scoped), 0
    reasons = len(compose(full_active, full_review, titles, 0)) <= limit
    while titles and len(compose(full_active, full_review, titles, left_out, reasons)) > limit:
        titles.pop()
        left_out += 1
    if reasons:
        for entry in scoped:
            if arrives_before_action(entry, index):
                continue  # its full text comes with the action
            rest = [other for other in titles if other is not entry]
            active = full_active + [entry] if entry["status"] == "active" else full_active
            review = full_review if entry["status"] == "active" else full_review + [entry]
            if len(compose(active, review, rest, 0)) <= limit:
                full_active, full_review, titles = active, review, rest
    text = compose(full_active, full_review, titles, left_out, reasons)
    return text, [entry["slug"] for entry in full_active + full_review]


# --- one answer per agent ---------------------------------------------------


def answer(agent, event, text="", deny_reason=""):
    """The JSON each agent expects. Returns None when there is nothing to say."""
    if agent == "agy":
        if event == "PreToolUse":
            return {"decision": "deny", "reason": deny_reason} if deny_reason else {"decision": "allow"}
        return {"injectSteps": [{"systemMessage": {"systemMessage": text}}]} if text else None
    output = {"hookEventName": event}
    if deny_reason:
        output["permissionDecision"] = "deny"
        output["permissionDecisionReason"] = deny_reason
    if text:
        output["additionalContext"] = text
    return {"hookSpecificOutput": output} if (text or deny_reason) else None


def read_event(agent, event_name, raw):
    """Bring the three input shapes to one: (event, session, folder, tool, command, source)."""
    if agent == "agy":
        folders = raw.get("workspacePaths") or []
        call = raw.get("toolCall") or {}
        arguments = call.get("args") or {}
        command = arguments.get("CommandLine") or arguments.get("command") or " ".join(str(v) for v in arguments.values())
        return event_name, raw.get("conversationId"), folders[0] if folders else None, call.get("name") or "", command, ""
    tool_input = raw.get("tool_input") or {}
    command = tool_input.get("command") if isinstance(tool_input, dict) else ""
    return (
        event_name or raw.get("hook_event_name") or "",
        raw.get("session_id"),
        os.environ.get("CLAUDE_PROJECT_DIR") or raw.get("cwd"),
        raw.get("tool_name") or "",
        command or "",
        raw.get("source") or "",
    )


def respond(agent, event_name, raw):
    event, session_id, folder, tool_name, command, source = read_event(agent, event_name, raw)
    project_dir = Path(folder or os.getcwd())
    index_path = find_index(project_dir)
    if index_path is None:
        return None
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    today = os.environ.get("LASTRO_TODAY", "").strip() or date.today().isoformat()
    project = os.environ.get("LASTRO_PROJECT", "").strip() or project_dir.name.lower()
    limit = int(index.get("limit", LIMIT))
    headers = index.get("headers", {})
    here = [entry for entry in entries(index, today) if axis_matches(entry.get("projects"), project)]
    memory = session_file(index_path, session_id)

    if event == "SessionStart":
        seen = [] if source in FRESH_START else load_seen(memory)
        text, shown = session_start(index, here, seen, limit, headers)
        save_seen(memory, seen + shown)
        return answer(agent, event, text)

    if event == "PreToolUse":
        tools, kinds = recognise(index, tool_name, command)
        relevant = [entry for entry in here if about_action(entry, tools, kinds)]
        blocked = denial(here, command)
        if blocked:
            reason = "{} {}".format(blocked["tag"], blocked["rule"])
            if blocked.get("how"):
                reason += " What to do instead: " + blocked["how"]
            return answer(agent, event, deny_reason=reason)
        seen = load_seen(memory)
        fresh = [entry for entry in relevant if entry["slug"] not in seen]
        text, shown = render(*split(fresh), limit, headers, first="action")
        if shown:
            save_seen(memory, seen + shown)
        return answer(agent, event, text)
    return None


def main(argv):
    agent, event_name = "claude", ""
    for position, argument in enumerate(argv):
        if argument == "--agent" and position + 1 < len(argv):
            agent = argv[position + 1]
        if argument == "--event" and position + 1 < len(argv):
            event_name = argv[position + 1]
    try:
        raw = json.load(sys.stdin)
    except ValueError:
        raw = {}
    try:
        reply = respond(agent, event_name, raw if isinstance(raw, dict) else {})
    except Exception:  # noqa: BLE001 - a hook must never take the session down with it
        reply = None
    if reply is None and agent == "agy" and event_name == "PreToolUse":
        reply = {"decision": "allow"}
    if reply is not None:
        print(json.dumps(reply))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
