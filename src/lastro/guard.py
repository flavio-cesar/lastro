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


# Characters nobody can see and nobody types: zero-width marks, direction
# overrides, variation selectors and the Unicode tag block. Text with them can
# say one thing to a reviewer and another to a model.
_INVISIBLE_RANGES = (
    (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x2064), (0xFEFF, 0xFEFF),
    (0xFE00, 0xFE0F), (0xE0000, 0xE007F), (0xE0100, 0xE01EF),
)

# What a credential looks like. A rule says where a key lives, never the key.
_SECRETS = (
    ("a private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("an API key", re.compile(r"\b(?:sk|rk)-[A-Za-z0-9_-]{24,}")),
    ("a GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")),
    ("an AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("a Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
)


def refuse_unsafe(*values: str) -> None:
    """Refuse text with hidden characters or something shaped like a credential."""
    for value in values:
        for ch in value:
            code = ord(ch)
            if any(low <= code <= high for low, high in _INVISIBLE_RANGES):
                raise GuardError(
                    f"this text holds an invisible character (U+{code:04X}). "
                    "Type the text again without it: a rule must read the same to a person and to an agent"
                )
        for what, pattern in _SECRETS:
            if pattern.search(value):
                raise GuardError(
                    f"this text looks like it holds {what}. Write where the credential lives, never its value"
                )


# Words that change a graph, in lower case. A query offered as read-only may hold none of them.
_WRITE_WORDS = ("create", "merge", "set", "remove", "drop", "detach", "delete", "foreach", "load", "call")
_QUOTED = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|`[^`]*`")
_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.DOTALL)
MAX_QUERY = 4000


def read_only_statement(query: object) -> str:
    """Accept one Cypher statement that only reads. Returns it stripped."""
    if not isinstance(query, str) or not query.strip():
        raise GuardError("give a Cypher query, for example: MATCH (r:Rule) RETURN r.name LIMIT 5")
    text = query.strip().rstrip(";").strip()
    if len(text) > MAX_QUERY:
        raise GuardError(f"the query is longer than {MAX_QUERY} characters")
    bare = _QUOTED.sub("''", _COMMENT.sub(" ", text))
    if ";" in bare:
        raise GuardError("one statement at a time: remove the ';'")
    for word in re.findall(r"[A-Za-z_]+", bare):
        if word.lower() in _WRITE_WORDS:
            raise GuardError(
                f"this tool only reads, and '{word}' changes the graph. "
                "To record a lesson use draft_rule; everything else is a person's call"
            )
    return text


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
