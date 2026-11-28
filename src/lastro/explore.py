"""Look at a vault with Relate's own tools, on a copy.

Lastro has to be the only program that opens the vault it works on: a second
opener can break a save in progress. So exploring with the `relate` command
line, its shell or its MCP server always happens on a copy. This module makes
the copy and says how to open it. It never opens anything itself.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from lastro.demo import copy_vault
from lastro.store import RELATE_ENV

EXAMPLE_QUERY = "MATCH (r:Rule)-[:BORN_FROM]->(i:Incident) RETURN r.name, i.title LIMIT 5"


def prepare(vault: Path, target: Path | None = None) -> Path:
    """Copy the notes and the ontology of `vault` to a new folder and return it."""
    if not (vault / "ontology.yaml").is_file():
        raise FileNotFoundError(f"no vault at {vault}: ontology.yaml is missing")
    folder = target or Path(tempfile.mkdtemp(prefix="lastro-explore-")) / "vault"
    if folder.exists():
        raise FileExistsError(f"{folder} already exists: pick a folder that does not")
    folder.parent.mkdir(parents=True, exist_ok=True)
    return copy_vault(vault, folder)


def commands(copy: Path, query: str = EXAMPLE_QUERY) -> dict[str, str]:
    """How to run the `relate` command line on the copy, for a POSIX shell and for PowerShell.

    The two settings tell Relate that the store is a Markdown vault and which
    properties live in the body of a note. Relate does not remember them.
    """
    posix = " ".join(f"{name}={value}" for name, value in RELATE_ENV.items())
    power = "; ".join(f'$env:{name}="{value}"' for name, value in RELATE_ENV.items())
    return {
        "bash": f"{posix} relate -d \"{copy.as_posix()}\" \"{query}\"",
        "powershell": f"{power}; relate -d \"{copy}\" \"{query}\"",
    }
