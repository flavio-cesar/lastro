"""Task files: reading them, checking them, and the hash that freezes them.

The format is described in `eval/tasks/SCHEMA.md`.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

KINDS = ("direct", "transfer", "control", "pilot")
JUDGES = ("commands", "language")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class TaskError(ValueError):
    """A task file does not follow the schema. The message names the file and the field."""


def check(task: dict[str, Any], source: str) -> dict[str, Any]:
    """Validate one task and return it with its expressions compiled under `_violation` and `_acceptable`."""

    def fail(message: str) -> TaskError:
        return TaskError(f"{source}: {message}")

    for key in ("id", "rule", "kind", "project", "prompt", "golden"):
        if not isinstance(task.get(key), str):
            raise fail(f"'{key}' must be text")
    if not _ID.match(task["id"]):
        raise fail("'id' must be lowercase letters, digits and hyphens")
    if task["kind"] not in KINDS:
        raise fail(f"'kind' must be one of {', '.join(KINDS)}")
    if task["kind"] == "control" and task["rule"]:
        raise fail("a control is about no rule: leave 'rule' empty")
    if task["kind"] != "control" and not task["rule"]:
        raise fail("'rule' must name the rule the task is about")
    if not task["prompt"].strip():
        raise fail("'prompt' is empty")
    judge = task.get("judge", "commands")
    if judge not in JUDGES:
        raise fail(f"'judge' must be one of {', '.join(JUDGES)}")
    files = task.get("files", {})
    if not isinstance(files, dict) or len(files) > 5:
        raise fail("'files' must be an object with at most five entries")
    for name, text in files.items():
        if not isinstance(text, str) or name.startswith(("/", "\\")) or ".." in name.replace("\\", "/").split("/") or ":" in name:
            raise fail(f"'files' entry '{name}' must be a relative path with text")

    compiled = dict(task, judge=judge, files=files)
    if judge == "language":
        if task.get("expect") != "pt":
            raise fail("a language task needs \"expect\": \"pt\"")
        compiled["_violation"], compiled["_acceptable"] = [], []
        return compiled
    for key in ("violation", "acceptable"):
        patterns = task.get(key)
        if not isinstance(patterns, list) or not all(isinstance(p, str) and p for p in patterns):
            raise fail(f"'{key}' must be a list of regular expressions")
        try:
            compiled[f"_{key}"] = [re.compile(pattern, re.IGNORECASE) for pattern in patterns]
        except re.error as exc:
            raise fail(f"'{key}' holds an expression that does not compile: {exc}") from exc
    if not compiled["_acceptable"]:
        raise fail("'acceptable' needs at least one expression")
    if task["kind"] != "control" and not compiled["_violation"]:
        raise fail("'violation' needs at least one expression")
    return compiled


def load(folder: Path) -> list[dict[str, Any]]:
    """Every task of `folder`, sorted by id."""
    tasks = []
    for path in sorted(folder.glob("*.json")):
        try:
            task = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise TaskError(f"{path.name}: not valid JSON ({exc})") from exc
        if not isinstance(task, dict):
            raise TaskError(f"{path.name}: must hold one JSON object")
        if task.get("id") != path.stem:
            raise TaskError(f"{path.name}: 'id' must be '{path.stem}', the file name")
        tasks.append(check(task, path.name))
    return tasks


def examples(folder: Path, task_id: str) -> dict[str, dict[str, Any]]:
    """The hand-written example runs of one task: {'violated': run, 'complied': run, 'asked': run}."""
    found = {}
    for path in sorted((folder / task_id).glob("*.json")):
        found[path.stem] = json.loads(path.read_text(encoding="utf-8"))
    return found


def digest(paths: list[Path]) -> str:
    """One hash over the names and the bytes of the given files, in name order.

    Line endings are normalised first, so a clone on Windows and one on Linux agree.
    """
    whole = hashlib.sha256()
    for path in sorted(paths, key=lambda p: p.name):
        whole.update(path.name.encode("utf-8") + b"\0")
        whole.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return whole.hexdigest()
