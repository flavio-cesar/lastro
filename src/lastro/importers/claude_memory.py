"""Import Claude Code memory notes as draft rules.

Claude Code keeps its file memory as a folder of small Markdown notes with an
index called `MEMORY.md`. A note looks like this:

    ---
    name: close-preview-servers
    description: Close preview servers as soon as the check is done
    metadata:
      type: feedback
    ---

    Stop every preview server the moment the check that needed it is done.

    **Why:** Three idle servers left the machine without memory.

    **How to apply:** Stop the server before the next step.

Notes of type `feedback` are corrections a person gave, so they are the ones
that become rules. Each becomes a draft with `origin: importer` and the name
of the file in `source`. A note that gives no reason is still imported, marked
`needs_why: yes`, because a rule without its reason is the problem Lastro
exists to fix. Nothing is activated: a person reads the drafts in Obsidian.

The folder is only read. This module never writes to it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lastro.guard import GuardError, slugify
from lastro.model import RuleDraft
from lastro.store import Store, VaultError

INDEX_NAME = "MEMORY.md"
RULE_TYPE = "feedback"

_TYPE = re.compile(r"(?m)^\s*type:\s*[\"']?([A-Za-z_-]+)")
_FIELD = re.compile(r"(?m)^(name|description):\s*(.*)$")
_WHY = re.compile(r"\*\*\s*(?:why|por qu[eê])\s*:?\s*\*\*\s*:?", re.IGNORECASE)
_HOW = re.compile(r"\*\*\s*(?:how to apply|como aplicar)\s*:?\s*\*\*\s*:?", re.IGNORECASE)
_WIKILINK = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]")


@dataclass
class Parsed:
    """One memory note, read and split."""

    file: str
    kind: str = ""
    name: str = ""
    title: str = ""
    rule: str = ""
    why: str = ""
    how_to_apply: str = ""
    problem: str = ""


@dataclass
class Report:
    imported: list[dict[str, Any]] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "imported": self.imported,
            "skipped": self.skipped,
            "needs_why": [entry["name"] for entry in self.imported if entry["needs_why"]],
        }


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value.strip()


def _plain(text: str) -> str:
    """Body text without wikilink brackets: [[note|label]] reads as label."""
    return _WIKILINK.sub(lambda m: (m.group(2) or m.group(1)).strip(), text).strip()


def _first_sentence(text: str, limit: int = 100) -> str:
    flat = " ".join(text.split())
    sentence = re.split(r"(?<=[.!?])\s", flat, maxsplit=1)[0]
    if len(sentence) <= limit:
        return sentence.rstrip(".")
    return sentence[: limit - 3].rsplit(" ", 1)[0] + "..."


def parse(path: Path) -> Parsed:
    """Read one memory note. Never raises for a note that is merely odd: see `problem`."""
    parsed = Parsed(file=path.name)
    try:
        text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError) as exc:
        parsed.problem = f"could not be read ({type(exc).__name__})"
        return parsed

    frontmatter, body = "", text
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            frontmatter, body = text[4:end], text[end + 4:].lstrip("\n")
    kind = _TYPE.search(frontmatter)
    parsed.kind = kind.group(1).lower() if kind else ""
    fields = {key: _unquote(value) for key, value in _FIELD.findall(frontmatter)}

    why_at, how_at = _WHY.search(body), _HOW.search(body)
    cuts = sorted((m.start(), m.end(), label) for m, label in ((why_at, "why"), (how_at, "how")) if m)
    parsed.rule = _plain(body[: cuts[0][0]] if cuts else body)
    for position, (_, end, label) in enumerate(cuts):
        stop = cuts[position + 1][0] if position + 1 < len(cuts) else len(body)
        value = _plain(body[end:stop])
        if label == "why":
            parsed.why = value
        else:
            parsed.how_to_apply = value

    stem = path.stem
    if stem.lower().startswith(RULE_TYPE + "-"):
        stem = stem[len(RULE_TYPE) + 1:]
    declared = fields.get("name", "")
    if declared.lower().startswith(RULE_TYPE + "-"):
        declared = declared[len(RULE_TYPE) + 1:]
    parsed.name = slugify(declared) or slugify(stem)
    parsed.title = (fields.get("description") or _first_sentence(parsed.rule) or parsed.name)[:120]
    return parsed


def notes(folder: Path) -> list[Path]:
    """The memory notes of a folder, in name order, without the index."""
    if folder.is_file():
        return [folder]
    return sorted(path for path in folder.glob("*.md") if path.name != INDEX_NAME)


def run(store: Store | None, source: Path, dry_run: bool = False) -> Report:
    """Import every feedback note under `source` as a draft. `store` may be None on a dry run."""
    if not source.exists():
        raise FileNotFoundError(f"{source} does not exist")
    report = Report()
    for path in notes(source):
        parsed = parse(path)
        if parsed.problem:
            report.skipped.append({"file": parsed.file, "reason": parsed.problem})
            continue
        if parsed.kind != RULE_TYPE:
            report.skipped.append({"file": parsed.file, "reason": f"type is '{parsed.kind or 'missing'}', not {RULE_TYPE}"})
            continue
        if not parsed.rule or not parsed.name:
            report.skipped.append({"file": parsed.file, "reason": "the note has no text to turn into a rule"})
            continue
        entry = {"name": parsed.name, "file": parsed.file, "title": parsed.title, "needs_why": not parsed.why}
        if dry_run or store is None:
            report.imported.append(entry)
            continue
        extra = {"source": f"claude-memory/{parsed.file}"}
        if not parsed.why:
            extra["needs_why"] = "yes"
        try:
            store.draft_rule(
                RuleDraft(
                    name=parsed.name,
                    title=parsed.title,
                    rule=parsed.rule,
                    why=parsed.why,
                    how_to_apply=parsed.how_to_apply,
                    origin="importer",
                    extra=extra,
                )
            )
        except (GuardError, VaultError) as exc:
            reason = "a rule with this name is already in the vault" if "already exists" in str(exc) else str(exc)
            report.skipped.append({"file": parsed.file, "reason": reason})
            continue
        report.imported.append(entry)
    return report
