"""Lastro v2 contracts: the notebook ontology, the record formats every block
writes and reads, the profile of a notebook and the table of reader models.

Everything that runs in parallel in v2 agrees through this package. Only the
orchestrator changes it; a block that needs a new field asks for it.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ONTOLOGY_V2 = HERE / "ontology-v2.yaml"
MODELS_TABLE = HERE / "models.json"
READER_HEADER = HERE / "reader_header.md"

# One folder of notes per label, in a notebook vault.
CLAIM_LABELS = ("Rule", "Decision", "Memory", "State")
LABELS_V2 = CLAIM_LABELS + (
    "Reference", "Source", "Resolution", "Agent",
    "Incident", "Anchor", "Family", "Project", "Tool", "TaskKind",
)

# Notes whose text lives in the body instead of the frontmatter. The first is
# the lead text; each of the others becomes a "## name" section.
BODY_PROPERTIES_V2 = ("rule", "statement", "summary", "proposal", "why", "how_to_apply", "what_happened", "original_text")

RELATE_ENV_V2 = {
    "RELATE_SNAPSHOT_FORMAT": "markdown",
    "RELATE_MARKDOWN_BODY_PROPERTIES": ",".join(BODY_PROPERTIES_V2),
}


class LinkRefused(ValueError):
    """A relationship the v2 ontology does not declare."""


_ENTRY = re.compile(r"^  ([A-Z][A-Z0-9_]*):(.*)$")
_FIELD = re.compile(r"\b(type|from|to):\s*(?:\{\s*node:\s*)?([A-Za-z_][A-Za-z0-9_]*)")


@lru_cache(maxsize=1)
def relationship_endpoints() -> frozenset[tuple[str, str, str]]:
    """Every (type, from label, to label) the v2 ontology declares.

    relate-db 1.4.0 checks property types but not the endpoints of a
    relationship, nor whether its type is declared at all (tested in B0).
    So the v2 writer checks each link against this set before it writes.
    Reads only the `relationships:` section, in the two shapes the file uses.
    """
    lines = ONTOLOGY_V2.read_text(encoding="utf-8").splitlines()
    start = lines.index("relationships:") + 1
    entries: list[list[str]] = []
    for line in lines[start:]:
        if line.strip().startswith("#") or not line.strip():
            continue
        if _ENTRY.match(line):
            entries.append([line])
        elif entries and line.startswith("    "):
            entries[-1].append(line)
    found = set()
    for block in entries:
        fields: dict[str, str] = {}
        for line in block:
            if line.strip().startswith(("line_", "quote", "copy_state", "order", "mode", "properties")):
                continue
            for key, value in _FIELD.findall(line):
                fields.setdefault(key, value)
        if {"type", "from", "to"} <= fields.keys():
            found.add((fields["type"], fields["from"], fields["to"]))
    return frozenset(found)


def check_link(rel_type: str, from_label: str, to_label: str) -> None:
    """Raise LinkRefused unless the ontology declares this relationship."""
    if (rel_type, from_label, to_label) not in relationship_endpoints():
        raise LinkRefused(f"the notebook ontology has no {rel_type} from {from_label} to {to_label}")
