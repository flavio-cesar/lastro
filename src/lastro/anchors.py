"""Anchors: the things a rule depends on, and the check that notices when they change.

A rule such as "install with pnpm" only holds while the project really uses
pnpm. An anchor names that fact and this module looks at the machine to see
whether it is still true. Four kinds:

    file     target is a path inside the workspace. expect: exists, absent,
             or contains: followed by text the file must hold.
    tool     target is a program name. expect: exists (on PATH) or absent.
    version  target is an installed Python package. expect: a comparison
             such as ==1.4.0, >=2 or <3.
    date     target is an ISO date. expect: before (the rule was written for
             the time before that date).

When an anchor breaks, every active rule tied to it drops to `under_review`,
with the reason. When the anchor comes back, the rules stay under review:
a person decides whether the rule still holds.

Nothing here runs a command taken from a note. An anchor is data, and a vault
that agents can draft into must not be able to make this module execute it.
"""

from __future__ import annotations

import re
import shutil
from importlib import metadata
from pathlib import Path
from typing import Any

from lastro.lifecycle import is_past
from lastro.store import Store

_COMPARISON = re.compile(r"^(==|!=|>=|<=|>|<)\s*([0-9][0-9A-Za-z.]*)$")
_ISO_DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
_TOOL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")


def _file(target: str, expect: str, root: Path) -> tuple[str, str]:
    relative = Path(target)
    if relative.is_absolute() or relative.drive or ".." in relative.parts:
        return "unknown", "the target must be a relative path inside the workspace"
    path = root / relative

    if expect == "exists":
        return ("ok", "") if path.exists() else ("broken", f"{target} is missing")
    if expect == "absent":
        return ("ok", "") if not path.exists() else ("broken", f"{target} exists")
    if expect.startswith("contains:"):
        needle = expect[len("contains:"):]
        if not path.is_file():
            return "broken", f"{target} is missing"
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return "unknown", f"{target} could not be read ({exc.strerror})"
        return ("ok", "") if needle in text else ("broken", f"{target} no longer contains {needle}")
    return "unknown", f"unsupported expectation '{expect}'"


def _tool(target: str, expect: str) -> tuple[str, str]:
    if not _TOOL_NAME.match(target):
        return "unknown", "the target must be a program name, with no path and no arguments"
    found = shutil.which(target) is not None
    if expect == "exists":
        return ("ok", "") if found else ("broken", f"{target} is not on PATH")
    if expect == "absent":
        return ("ok", "") if not found else ("broken", f"{target} is on PATH")
    return "unknown", f"unsupported expectation '{expect}'"


def _version_key(text: str) -> tuple[int, ...]:
    """Leading numeric parts of a version: '1.4.0rc1' -> (1, 4, 0)."""
    parts = []
    for piece in text.split("."):
        digits = re.match(r"\d+", piece)
        if not digits:
            break
        parts.append(int(digits.group()))
    return tuple(parts)


def compare_versions(installed: str, expect: str) -> bool | None:
    """True or False for a comparison such as '>=1.4'; None when `expect` is not one."""
    match = _COMPARISON.match(expect)
    if not match:
        return None
    operator, wanted = match.groups()
    left, right = _version_key(installed), _version_key(wanted)
    width = max(len(left), len(right))
    left += (0,) * (width - len(left))
    right += (0,) * (width - len(right))
    return {
        "==": left == right, "!=": left != right, ">=": left >= right,
        "<=": left <= right, ">": left > right, "<": left < right,
    }[operator]


def _version(target: str, expect: str) -> tuple[str, str]:
    if not _TOOL_NAME.match(target):
        return "unknown", "the target must be the name of an installed Python package"
    try:
        installed = metadata.version(target)
    except metadata.PackageNotFoundError:
        return "broken", f"{target} is not installed"
    verdict = compare_versions(installed, expect)
    if verdict is None:
        return "unknown", f"unsupported expectation '{expect}': use a comparison such as ==1.4.0 or >=2"
    return ("ok", "") if verdict else ("broken", f"{target} is {installed}, expected {expect}")


def _date(target: str, expect: str, today: str) -> tuple[str, str]:
    if not _ISO_DATE.match(target):
        return "unknown", "the target must be an ISO date: 2026, 2026-12 or 2026-12-31"
    if expect != "before":
        return "unknown", f"unsupported expectation '{expect}': a date anchor expects 'before'"
    return ("broken", f"{target} has passed") if is_past(target, today) else ("ok", "")


def evaluate(
    kind: str | None, target: str | None, expect: str | None, root: Path, today: str = ""
) -> tuple[str, str]:
    """Look at one anchor. Returns (state, detail): 'ok', 'broken' or 'unknown'."""
    target = (target or "").strip()
    if not target:
        return "unknown", "the anchor has no target"
    if kind == "file":
        return _file(target, (expect or "exists").strip(), root)
    if kind == "tool":
        return _tool(target, (expect or "exists").strip())
    if kind == "version":
        return _version(target, (expect or "").strip())
    if kind == "date":
        return _date(target, (expect or "before").strip(), today)
    return "unknown", f"'{kind}' is not a kind of anchor"


def check(store: Store, root: Path | None = None) -> list[dict[str, Any]]:
    """Check every anchor against the workspace at `root` and record the outcome.

    `root` defaults to the folder that holds the vault. Returns one entry per
    anchor with its state before and after, and the rules it sent to review.
    An anchor that cannot be judged is reported as `unknown` and demotes nothing.
    """
    root = (root or store.vault.parent).resolve()
    today = store.today()
    anchors = store.anchors()
    results = []
    for anchor in anchors:
        state, detail = evaluate(anchor["kind"], anchor["target"], anchor["expect"], root, today)
        results.append({"name": anchor["name"], "state": state, "detail": detail})
    applied = {entry["name"]: entry for entry in store.apply_anchor_states(results)}
    report = []
    for anchor in anchors:
        entry = applied[anchor["name"]]
        report.append(
            {
                "name": anchor["name"],
                "kind": anchor["kind"],
                "target": anchor["target"],
                "before": anchor["state"] or "unknown",
                "state": entry["state"],
                "detail": entry["detail"],
                "rules": anchor["rules"],
                "demoted": entry["demoted"],
            }
        )
    return report
