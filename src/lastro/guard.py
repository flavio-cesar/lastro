"""Name and text guards.

Relate's Markdown codec maps one node to one file. Three kinds of input pass
a write and then fail the next checkpoint, which leaves the vault stuck until
someone repairs it by hand:

* a name that is not a safe file name on every system,
* two names that differ only in letter case,
* a text value holding a heading the codec would read back as a section.

Everything that reaches the vault goes through this module first.
"""

from __future__ import annotations

import re
import unicodedata

from lastro.model import BODY_PROPERTIES, LABELS, TAG_PREFIX

SLUG_PATTERN = r"^[a-z0-9][a-z0-9-]{0,78}[a-z0-9]$"
_SLUG = re.compile(SLUG_PATTERN)

# Windows device names, plus the two files the vault regenerates in every folder.
RESERVED_NAMES = (
    "con", "prn", "aux", "nul",
    *(f"com{n}" for n in range(1, 10)),
    *(f"lpt{n}" for n in range(1, 10)),
    "index", "log",
)

# A line "## why ..." inside a value collides with the section of the same name.
_SECTION_HEADING = re.compile(
    r"^## (?=(?:%s)(?:\s|$))" % "|".join(BODY_PROPERTIES), re.IGNORECASE | re.MULTILINE
)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class GuardError(ValueError):
    """The input would not survive as a note. The message says what to change."""


def check_label(label: str) -> str:
    if label not in LABELS:
        raise GuardError(f"'{label}' is not a label of this vault (known: {', '.join(LABELS)})")
    return label


def check_name(name: object) -> str:
    """Accept a name only if it is a lowercase slug that is safe as a file name."""
    if not isinstance(name, str) or not _SLUG.match(name):
        raise GuardError(
            f"'{name}' is not a valid name: use 2 to 80 lowercase letters, digits and hyphens, "
            "starting and ending with a letter or a digit"
        )
    if name in RESERVED_NAMES:
        raise GuardError(f"'{name}' is reserved: Windows or the vault itself uses that file name")
    return name


def slugify(text: str) -> str:
    """Best-effort slug for a free-text title. May return '' when nothing usable is left."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:80].strip("-")
    if len(slug) < 2 or slug in RESERVED_NAMES:
        return ""
    return slug


def clean_text(value: object) -> str:
    """Normalize a text value so it round-trips through a note unchanged."""
    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text).strip()
    return _SECTION_HEADING.sub("### ", text)


def refuse_echo(*values: str) -> None:
    """Text that carries a delivery tag is an existing rule coming back, not a new one."""
    for value in values:
        if TAG_PREFIX in value:
            raise GuardError(
                f"this text carries a '{TAG_PREFIX}...]' tag, so it is a rule Lastro already delivered. "
                "Look the tagged rule up instead of drafting it again"
            )


def create_statement(label: str) -> str:
    """Cypher that creates a node only if its name passes every check, in one atomic step.

    The checks run inside the statement on purpose: two processes cannot both
    pass a check in Python and then both write.
    """
    check_label(label)
    reserved = ", ".join(f"'{name}'" for name in RESERVED_NAMES)
    return (
        "WITH $name AS name "
        f"WHERE name =~ '{SLUG_PATTERN}' "
        f"AND NOT name IN [{reserved}] "
        f"AND NOT EXISTS {{ MATCH (other:{label}) WHERE toLower(other.name) = name }} "
        f"CREATE (node:{label} {{name: name}}) "
        "SET node += $props "
        "RETURN node.name AS name"
    )
