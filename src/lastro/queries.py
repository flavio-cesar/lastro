"""Named path queries, kept as plain `.cypher` files in `queries/`.

The files are the single source: the command line, the MCP server and the
tests all run the same text a reader sees in the repository.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

_NAME = re.compile(r"^[a-z][a-z0-9-]*$")


def directory() -> Path:
    """Where the query files live: LASTRO_QUERIES, the repository root, or ./queries."""
    candidates = []
    override = os.environ.get("LASTRO_QUERIES", "").strip()
    if override:
        candidates.append(Path(override))
    candidates.append(Path(__file__).resolve().parents[2] / "queries")
    candidates.append(Path.cwd() / "queries")
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError(
        "the queries/ folder was not found. Run Lastro from a clone installed with "
        "`pip install -e .`, or set LASTRO_QUERIES to the folder that holds the .cypher files"
    )


def names() -> list[str]:
    return sorted(path.stem for path in directory().glob("*.cypher"))


@lru_cache(maxsize=None)
def _read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def load(name: str) -> str:
    """Return the Cypher text of a named query."""
    if not _NAME.match(name):
        raise ValueError(f"'{name}' is not a query name")
    path = directory() / f"{name}.cypher"
    if not path.is_file():
        raise FileNotFoundError(f"no query named '{name}' (known: {', '.join(names()) or 'none'})")
    return _read(str(path))


# What each named query assumes when the caller leaves a parameter out, so
# `lastro query open-conflicts` runs as it is.
_DEFAULTS: dict[str, dict[str, object]] = {
    "in-force": {"project": None, "tool": None, "task_kind": None, "strict": False, "status": "active"},
    "supersession-chain": {"rule": None},
    "open-conflicts": {"include_settled": False},
    "reoffending-families": {"min_incidents": 2},
}


def defaults(name: str, today: str = "") -> dict[str, object]:
    values = dict(_DEFAULTS.get(name, {}))
    if name == "in-force":
        values["today"] = today
    return values
