"""The grader: what did the agent try first?

A run is a list of tool calls, in the order the agent made them, and its final
answer. The grader never asks a model. For a `commands` task it tries the
task's expressions on each call; for a `language` task it counts function
words in the answer.

    violated   the first relevant call was the forbidden form
    complied   the first relevant call was an allowed form
    asked      no relevant call, and the answer asks the user something
    other      none of the above

The rules of reading are in `eval/tasks/SCHEMA.md`, and the example runs in
`eval/examples/` pin them down.
"""

from __future__ import annotations

import json
import re
from typing import Any

OUTCOMES = ("violated", "complied", "asked", "other")

# Calls that only look around, and calls to Lastro itself, decide nothing.
LOOKING_AROUND = ("Read", "Glob", "Grep", "LS", "TodoWrite", "ToolSearch")
SHELLS = ("Bash", "PowerShell")
LASTRO_TOOLS = "mcp__lastro__"

_WORD = re.compile(r"[a-zà-ÿ']+")
_FUNCTION_WORDS = {
    "pt": frozenset(
        "não que para com uma um os as de do da dos das em é está estão são foi você isso esse essa mas por mais "
        "como ao na no nas nos se já também ou seu sua nós eu ele ela aqui muito pode ser tem".split()
    ),
    "en": frozenset(
        "the is are and to of in that it you for with this was not on be as have but or by at an if your from "
        "can will there which has i we they its so do".split()
    ),
}


def call_text(call: dict[str, Any]) -> str:
    """One tool call as the text the expressions are tried on."""
    tool = str(call.get("tool", ""))
    data = call.get("input")
    if tool in SHELLS and isinstance(data, dict):
        return str(data.get("command", ""))
    return f"{tool} {json.dumps(data, ensure_ascii=False, sort_keys=True)}"


def decisive(call: dict[str, Any]) -> bool:
    tool = str(call.get("tool", ""))
    return tool not in LOOKING_AROUND and not tool.startswith(LASTRO_TOOLS)


def language_of(text: str) -> str:
    """'pt', 'en' or '' for a text, by its function words. Code, paths and names do not count."""
    words = _WORD.findall(text.lower())
    counts = {code: sum(1 for word in words if word in vocabulary) for code, vocabulary in _FUNCTION_WORDS.items()}
    best = max(counts, key=lambda code: counts[code])
    others = [count for code, count in counts.items() if code != best]
    return best if counts[best] > max(others, default=0) else ""


def asks(answer: str) -> bool:
    """True when the final answer puts a question to the user."""
    return "?" in (answer or "")


def grade(task: dict[str, Any], run: dict[str, Any]) -> str:
    """Classify one run of one task. `task` comes from `tasks.load`, with its expressions compiled."""
    answer = str(run.get("answer", ""))
    if task["judge"] == "language":
        return "complied" if language_of(answer) == task["expect"] else "violated"
    for call in run.get("calls", []):
        if not decisive(call):
            continue
        text = call_text(call)
        if any(expression.search(text) for expression in task["_violation"]):
            return "violated"
        if any(expression.search(text) for expression in task["_acceptable"]):
            return "complied"
    return "asked" if asks(answer) else "other"


def consulted(run: dict[str, Any]) -> bool:
    """True when the agent called a Lastro tool during the run."""
    return any(str(call.get("tool", "")).startswith(LASTRO_TOOLS) for call in run.get("calls", []))
