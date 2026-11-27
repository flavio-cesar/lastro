"""Anchors: the things a rule depends on, and the check that notices when they change.

A rule such as "install with pnpm" only holds while the project really uses
pnpm. The anchor names that fact (a file that must exist or must contain a
given text) and this module looks at the disk to see whether it is still true.

When an anchor breaks, every active rule tied to it drops to `under_review`,
with the reason. When the anchor comes back, the rules stay under review:
a person decides whether the rule still holds.

This first version checks anchors of kind `file`. Other kinds are reported as
`unknown` and never demote a rule.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from lastro.store import Store


def evaluate(kind: str | None, target: str | None, expect: str | None, root: Path) -> tuple[str, str]:
    """Look at one anchor. Returns (state, detail): 'ok', 'broken' or 'unknown'."""
    if kind != "file":
        return "unknown", f"anchors of kind '{kind}' are not checked yet"
    if not target:
        return "unknown", "the anchor has no target"

    relative = Path(target)
    if relative.is_absolute() or relative.drive or ".." in relative.parts:
        return "unknown", "the target must be a relative path inside the workspace"
    path = root / relative
    expect = (expect or "exists").strip()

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


def check(store: Store, root: Path | None = None) -> list[dict[str, Any]]:
    """Check every anchor against the workspace at `root` and record the outcome.

    `root` defaults to the folder that holds the vault. Returns one entry per
    anchor with its state before and after, and the rules it sent to review.
    """
    root = (root or store.vault.parent).resolve()
    anchors = store.anchors()
    results = []
    for anchor in anchors:
        state, detail = evaluate(anchor["kind"], anchor["target"], anchor["expect"], root)
        results.append({"name": anchor["name"], "state": state, "detail": detail})
    applied = {entry["name"]: entry for entry in store.apply_anchor_states(results)}
    report = []
    for anchor in anchors:
        entry = applied[anchor["name"]]
        report.append(
            {
                "name": anchor["name"],
                "target": anchor["target"],
                "before": anchor["state"] or "unknown",
                "state": entry["state"],
                "detail": entry["detail"],
                "rules": anchor["rules"],
                "demoted": entry["demoted"],
            }
        )
    return report
