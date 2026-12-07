"""The named queries of a notebook vault, kept as `.cypher` files in `queries/v2/`.

    lastro query --vault <vault> <name> [--param key=value ...] [--json]

Each file says in its header what it answers and which parameters it takes.
A parameter the caller leaves out takes its default here; `$notebook` is the
notebook of the vault (from its marker) and `$today` is today, unless given.
The vault is opened read-only, under the vault lock.
"""

from __future__ import annotations

import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from lastro import queries as v1_queries
from lastro.graphload.vault import open_read

NAMES = (
    "in-force", "stale-copies", "superseded-still-cited", "conflicts-by-precedence", "timeline", "brief",
    "boot-chain", "unreached", "visibility-gap", "heavy-vs-daily", "coverage", "decision-queue", "research-for",
)

DEFAULTS: dict[str, dict[str, Any]] = {
    "in-force": {"category": None, "min_weight": 0},
    "timeline": {"claim": None},
    "brief": {"agent": None, "project": None, "tool": None, "task_kind": None, "subject": None},
    "boot-chain": {"agent": None},
    "visibility-gap": {"mode": None},
    "decision-queue": {"include_decided": False},
    "research-for": {"subject": None},
}

_NAME = re.compile(r"^[a-z][a-z0-9-]*$")
_PARAM = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")


def directory() -> Path:
    return v1_queries.directory() / "v2"


def names() -> list[str]:
    return sorted(path.stem for path in directory().glob("*.cypher"))


@lru_cache(maxsize=None)
def _read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def load(name: str) -> str:
    """The Cypher text of a named v2 query."""
    if not _NAME.match(name):
        raise ValueError(f"'{name}' is not a query name")
    path = directory() / f"{name}.cypher"
    if not path.is_file():
        raise FileNotFoundError(f"no notebook query named '{name}' (known: {', '.join(names()) or 'none'})")
    return _read(str(path))


def parameters(text: str) -> set[str]:
    """The `$names` a query uses, outside its comment lines."""
    body = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("//"))
    return set(_PARAM.findall(body))


def run(vault: str | Path, name: str, params: dict[str, Any] | None = None, today: str | None = None) -> list[dict[str, Any]]:
    """Run a named query on a notebook vault and return its rows."""
    text = load(name)
    used = parameters(text)
    with open_read(vault) as session:
        values: dict[str, Any] = {"notebook": session.notebook, "today": today or date.today().isoformat()}
        values.update(DEFAULTS.get(name, {}))
        values.update(params or {})
        unknown = set(params or {}) - used
        if unknown:
            raise ValueError(f"query '{name}' takes no parameter {', '.join(sorted(unknown))} (it takes: {', '.join(sorted(used)) or 'none'})")
        return session.read(text, {key: values.get(key) for key in used})
