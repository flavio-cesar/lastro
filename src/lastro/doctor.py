"""`lastro doctor`: say what is wrong with a vault, and what to do about it.

A person edits these notes by hand in Obsidian, and other programs may touch
the same folder. Most of what can go wrong is visible in the files themselves,
so the doctor reads them first and opens the store last:

1. the notes: file names, line endings, repeated sections, values the ontology
   does not accept, links that point nowhere;
2. the engine's own files: writes that never reached the notes, a checkpoint
   that was cut short, notes changed since Relate last saw them;
3. the store: does it open?

With `open_vault=False` nothing is opened and nothing on disk changes.
Opening is what every other command does: it absorbs manual edits and replays
writes left in the log.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from lastro import guard, vaultfiles
from lastro.guard import GuardError
from lastro.model import (
    ANCHOR_KINDS,
    ANCHOR_STATES,
    BODY_PROPERTIES,
    LABELS,
    ORIGINS,
    RELATIONSHIPS,
    SEVERITIES,
    STATUSES,
    TEXT_PROPERTIES,
)
from lastro.store import Store, VaultError

ERROR, WARNING, INFO = "error", "warning", "info"

# Property values the Lastro code compares against a fixed list.
KNOWN_VALUES = {
    ("Rule", "status"): STATUSES,
    ("Rule", "origin"): ORIGINS,
    ("Rule", "severity"): SEVERITIES,
    ("Anchor", "kind"): ANCHOR_KINDS,
    ("Anchor", "state"): ANCHOR_STATES,
}

# Sections of the note body. The first body property is the lead text and has no heading.
SECTIONS = BODY_PROPERTIES[1:]
_SECTION = re.compile(r"^## (%s)(?:\s|$)" % "|".join(SECTIONS), re.IGNORECASE | re.MULTILINE)
_WIKILINK = re.compile(r"\[\[([^\]|#]+)")
_NUMBER = re.compile(r"^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$")
_BOOLEAN = ("true", "false")


@dataclass(frozen=True)
class Finding:
    level: str  # "error": the vault is stuck or will be; "warning": works, but look at it; "info"
    code: str
    note: str  # path relative to the vault, or '' when it is about the vault as a whole
    message: str
    fix: str = ""


# --- reading a note without a YAML library ----------------------------------


def split_note(text: str) -> tuple[list[str] | None, str, bool]:
    """Frontmatter lines, body, and whether a frontmatter was opened and never closed."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None, text, False
    for position in range(1, len(lines)):
        if lines[position].strip() == "---":
            return lines[1:position], "\n".join(lines[position + 1:]), False
    return None, text, True


def _scalar(raw: str) -> tuple[str, str]:
    """A YAML scalar as written -> (kind, text). Kinds: text, boolean, number, empty."""
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return "text", raw[1:-1]
    if raw in ("", "null", "~"):
        return "empty", ""
    if raw.lower() in _BOOLEAN:
        return "boolean", raw
    if _NUMBER.match(raw):
        return "number", raw
    return "text", raw


def parse_frontmatter(lines: list[str]) -> dict[str, tuple[str, Any]]:
    """Top-level keys of a frontmatter: {key: (kind, value)}.

    Kinds are text, boolean, number, empty and list (a list of text items).
    This reads what Relate and Obsidian write. It is not a YAML parser.
    """
    properties: dict[str, tuple[str, Any]] = {}
    key = None
    for line in lines:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        stripped = line.lstrip()
        if line[0] not in " \t-" and ":" in line:
            name, _, value = line.partition(":")
            key = name.strip()
            value = value.strip()
            if value.startswith("[") and value.endswith("]"):
                items = [_scalar(item)[1] for item in value[1:-1].split(",") if item.strip()]
                properties[key] = ("list", items)
            elif value in ("|", ">", "|-", ">-", "|+", ">+"):
                properties[key] = ("text", "")
            else:
                properties[key] = _scalar(value)
        elif stripped.startswith("- ") and key is not None:
            kind, current = properties[key]
            items = current if kind == "list" else []
            items.append(_scalar(stripped[2:])[1])
            properties[key] = ("list", items)
    return properties


# --- 1. the notes -----------------------------------------------------------


def _check_note(vault: Path, relative: str, path: Path, findings: list[Finding]) -> None:
    folder, _, filename = relative.rpartition("/")
    stem = filename[:-3]
    data = path.read_bytes()

    def add(level: str, code: str, message: str, fix: str = "") -> None:
        findings.append(Finding(level, code, relative, message, fix))

    if data.startswith(b"\xef\xbb\xbf"):
        add(WARNING, "byte-order-mark", "the note starts with a byte order mark", "save it as UTF-8 without BOM")
    if b"\r\n" in data:
        add(
            WARNING,
            "crlf",
            "the note has Windows line endings (CRLF)",
            "nothing to do if the vault opens: Relate rewrites the note with LF. "
            "If the vault is stuck, `lastro repair` converts it",
        )

    if folder == "":
        add(
            WARNING,
            "stray-note",
            "a note in the vault root is read as a node with the label 'Vault'",
            f"move it into one of the folders ({', '.join(LABELS)})",
        )
        return
    if folder not in LABELS:
        return  # reported once per folder

    try:
        guard.check_name(stem)
    except GuardError:
        add(
            ERROR,
            "bad-name",
            f"'{stem}' is not a valid note name. It becomes a {folder} all the same, and names like this "
            "collide on other systems",
            "rename the file to lowercase letters, digits and hyphens, for example "
            f"'{guard.slugify(stem) or 'a-short-name'}.md'",
        )

    text = data.decode("utf-8", errors="replace").replace("\r\n", "\n")
    frontmatter, body, unclosed = split_note(text.lstrip("﻿"))
    if unclosed:
        add(
            WARNING,
            "unclosed-frontmatter",
            "the note opens a '---' block and never closes it, so its properties are read as text",
            "add a line with '---' after the last property",
        )
    properties = parse_frontmatter(frontmatter) if frontmatter is not None else {}

    seen: dict[str, int] = {}
    for match in _SECTION.finditer(body):
        seen[match.group(1).lower()] = seen.get(match.group(1).lower(), 0) + 1
    for section, times in seen.items():
        if times > 1:
            add(
                ERROR,
                "repeated-section",
                f"the heading '## {section}' appears {times} times. Relate refuses to open a vault with a note like this",
                f"merge the '## {section}' sections into one, or turn the extra heading into '### {section}'",
            )

    declared_name = properties.get("name")
    if declared_name and declared_name[0] == "text" and declared_name[1] != stem:
        add(
            ERROR,
            "name-mismatch",
            f"the property 'name' says '{declared_name[1]}' but the file is '{filename}'",
            "make them equal: the file name is the key of the note",
        )

    for key in TEXT_PROPERTIES.get(folder, ()):
        kind, value = properties.get(key, ("empty", ""))
        if kind in ("boolean", "number"):
            add(
                ERROR,
                "not-text",
                f"'{key}: {value}' is a {kind}, and this property holds text. The vault opens, "
                "but every write to this note fails",
                f"put the value in quotes ('{key}: \"{value}\"') or remove the line",
            )
        elif kind == "list":
            add(ERROR, "not-text", f"'{key}' is a list, and this property holds text", f"keep a single value in '{key}'")

    for (label, key), known in KNOWN_VALUES.items():
        if label != folder:
            continue
        kind, value = properties.get(key, ("empty", ""))
        if kind == "text" and value not in known:
            add(
                WARNING,
                "unknown-value",
                f"'{key}: {value}' is not one of {', '.join(known)}"
                + (". A rule with an unknown status is never in force" if key == "status" else ""),
                f"use one of: {', '.join(known)}",
            )

    for key, (kind, value) in properties.items():
        if not key.isupper():
            continue
        targets = value if kind == "list" else [value] if kind == "text" else []
        allowed = RELATIONSHIPS.get(key)
        if folder != "Rule" or allowed is None:
            add(
                INFO,
                "unknown-relationship",
                f"'{key}' is not a relationship Lastro uses. Relate keeps it, Lastro ignores it",
            )
            continue
        for target in targets:
            link = _WIKILINK.search(str(target))
            if not link:
                add(WARNING, "not-a-link", f"'{key}' holds '{target}', which is not a [[Folder/name]] link")
                continue
            destination = link.group(1).strip()
            label, _, name = destination.rpartition("/")
            if label not in allowed:
                add(
                    WARNING,
                    "unexpected-link",
                    f"{key} points at [[{destination}]], but it should point at {' or '.join(allowed)}. "
                    "Lastro ignores this link",
                    "remove the link or use the right relationship",
                )
            elif not (vault / label / f"{name}.md").is_file():
                add(
                    WARNING,
                    "dangling-link",
                    f"{key} points at [[{destination}]] and there is no such note. "
                    "Relate creates an empty one on the next open",
                    "fix the name if it is a typo, or leave it if the note is meant to be new",
                )

    if folder == "Rule":
        status = properties.get("status", ("empty", ""))[1]
        lead = _SECTION.split(body, maxsplit=1)[0].strip()
        if status == "active" and not lead:
            add(WARNING, "empty-rule", "the rule is active and has no text", "write the rule in the body of the note")


def scan_notes(vault: Path) -> list[Finding]:
    """Everything that can be said about the notes without opening the store."""
    findings: list[Finding] = []
    notes = vaultfiles.note_files(vault)

    folders: dict[str, list[str]] = {}
    for relative in notes:
        folder, _, filename = relative.rpartition("/")
        folders.setdefault(folder, []).append(filename)
    for folder, filenames in sorted(folders.items()):
        if folder and folder not in LABELS:
            findings.append(
                Finding(
                    WARNING,
                    "unknown-folder",
                    folder,
                    f"the folder '{folder}' is not a label of this vault. Relate reads its "
                    f"{len(filenames)} note(s) as nodes with the label '{folder}', and Lastro ignores them",
                    f"move the notes into one of: {', '.join(LABELS)}",
                )
            )
        by_fold: dict[str, list[str]] = {}
        for filename in filenames:
            by_fold.setdefault(filename.casefold(), []).append(filename)
        for same in by_fold.values():
            if len(same) > 1:
                findings.append(
                    Finding(
                        ERROR,
                        "case-collision",
                        f"{folder}/{same[0]}" if folder else same[0],
                        f"these names differ only in letter case: {', '.join(sorted(same))}. "
                        "They cannot both exist on Windows or macOS",
                        "rename one of them",
                    )
                )

    for relative, path in notes.items():
        try:
            _check_note(vault, relative, path, findings)
        except OSError as exc:
            findings.append(Finding(ERROR, "unreadable", relative, f"the note could not be read ({exc.strerror})"))
    return findings


# --- 2. the engine's own files ----------------------------------------------


def scan_engine(vault: Path, state_dir: Path) -> list[Finding]:
    """What Relate's bookkeeping says, read from its files without opening the store."""
    findings: list[Finding] = []
    pending = vaultfiles.pending_writes(vault)
    changes = vaultfiles.changed_since_checkpoint(vault)

    if pending and changes:
        listed = ", ".join(f"{change.path} ({change.kind})" for change in changes[:8])
        more = f" and {len(changes) - 8} more" if len(changes) > 8 else ""
        findings.append(
            Finding(
                ERROR,
                "blocked",
                "",
                "a write never reached the notes, and notes changed on disk after it: "
                f"{listed}{more}. Relate will not open the vault in this state",
                "run `lastro repair`. It replays the unsaved write, then puts your edits back",
            )
        )
    elif pending:
        findings.append(
            Finding(
                WARNING,
                "unsaved-writes",
                "",
                "a write never reached the notes: the process that made it stopped before saving",
                "nothing to do: the next Lastro command saves it. Do not edit notes before that",
            )
        )
    elif changes:
        listed = ", ".join(f"{change.path} ({change.kind})" for change in changes[:8])
        more = f" and {len(changes) - 8} more" if len(changes) > 8 else ""
        findings.append(
            Finding(INFO, "edited-by-hand", "", f"changed since Lastro last looked: {listed}{more}", "the next Lastro command absorbs them")
        )

    if vaultfiles.leftover_journal(vault):
        findings.append(
            Finding(
                WARNING,
                "leftover-journal",
                "",
                "a checkpoint was cut short and left its journal behind (.relate/checkpoint-journal)",
                "the next Lastro command finishes it. If another program has the vault open, close it first",
            )
        )

    interrupted = [event for event in vaultfiles.recent_events(state_dir) if event.get("kind") == "checkpoint-interrupted"]
    if interrupted:
        last = interrupted[-1]
        findings.append(
            Finding(
                WARNING,
                "second-opener",
                "",
                f"another program opened the vault while Lastro was saving, {len(interrupted)} time(s) in the "
                f"last 7 days (last: {last.get('at', '?')}, {last.get('detail', '')}). Lastro saved again and nothing was lost",
                "find what else opens this folder with Relate (a `relate` shell, a backup with `relate clone`, "
                "a second server) and stop it. Lastro has to be the only opener",
            )
        )
    return findings


# --- 3. the store -----------------------------------------------------------


def try_open(store: Store) -> tuple[bool, list[Finding], dict[str, Any] | None]:
    """Open the store the way every command does. Returns (opened, findings, counts)."""
    try:
        counts = store.sync()
    except VaultError as exc:
        return False, [Finding(ERROR, "does-not-open", "", str(exc), "see the other findings, then run `lastro repair`")], None
    return True, [], counts


def diagnose(store: Store, open_vault: bool = True) -> dict[str, Any]:
    """Look at the vault and report. The result is plain data, ready for JSON."""
    vault = store.vault
    if not (vault / "ontology.yaml").is_file():
        raise VaultError(f"no vault at {vault}: ontology.yaml is missing")

    findings = scan_notes(vault) + scan_engine(vault, store.state_dir)
    opened: bool | None = None
    counts = None
    if open_vault:
        opened, from_open, counts = try_open(store)
        # When the store does not open, the cause is usually already in the list.
        findings += from_open
        if opened:
            # Opening replays the log and absorbs edits, so those findings are settled now.
            settled = ("unsaved-writes", "edited-by-hand", "leftover-journal")
            findings = [finding for finding in findings if finding.code not in settled]
            # CRLF and a byte order mark are rewritten by the open as well.
            findings = [
                finding
                for finding in findings
                if finding.code not in ("crlf", "byte-order-mark")
                or _still_has(vault / finding.note, finding.code)
            ]

    order = {ERROR: 0, WARNING: 1, INFO: 2}
    findings.sort(key=lambda finding: (order[finding.level], finding.note, finding.code))
    totals = {level: sum(1 for finding in findings if finding.level == level) for level in (ERROR, WARNING, INFO)}
    return {
        "vault": str(vault),
        "healthy": totals[ERROR] == 0,
        "opened": opened,
        "notes_on_disk": vaultfiles.count_notes(vault),
        "counts": counts,
        "totals": totals,
        "findings": [asdict(finding) for finding in findings],
    }


def _still_has(path: Path, code: str) -> bool:
    try:
        data = path.read_bytes()
    except OSError:
        return False
    return data.startswith(b"\xef\xbb\xbf") if code == "byte-order-mark" else b"\r\n" in data
