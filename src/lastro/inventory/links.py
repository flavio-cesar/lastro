"""Links between files and the "read these first" lists, with no model.

Two kinds of link count: wikilinks (`[[target]]`, `[[target|text]]`,
`[[target#section]]`) and relative Markdown links to a note (`[x](path.md)`).
Links inside code (fenced blocks and inline code) are examples, not links.

How a target becomes a file, always the same way:

* A path (a Markdown link, or a wikilink with a folder) is tried next to the
  file, then from each folder above it. Notes often write paths from the top
  of the workspace, and this finds them without knowing where the top is.
* A wikilink with a folder that is still not found matches the files whose
  path ends with it, as Obsidian does.
* A wikilink without a folder looks for the file name, as Obsidian does.
  Files of the same root win over files of other roots. When several match,
  the one nearest to the linking file wins: the longest shared folder path,
  then the shortest path, then the path in alphabetical order.

A record's `links` keeps only targets in its own root. A target in another
root is counted as `cross_root`; a target that matches nothing is counted as
unresolved. A web address, and a wikilink to an attachment (an image, a PDF,
a canvas) that is not in the inventory, are not notes and are not counted.
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Iterable
from urllib.parse import unquote

from lastro.inventory.scan import Found, file_name, path_key

WIKILINK = re.compile(r"\[\[([^\[\]\n]+?)\]\]")
MDLINK = re.compile(
    r"\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\]\(\s*(<[^<>\n]+>|[^()\s<>]+)(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\s*\)"
)
CODE_SPAN = re.compile(r"`([^`\n]+)`")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
DRIVE = re.compile(r"^[A-Za-z]:/")
ATTACHMENT = re.compile(r"\.[A-Za-z0-9]{1,5}$")
NOTE_LINK_SUFFIXES = (".md", ".markdown", ".mdc", ".txt", ".rst", ".org", ".adoc")

# The lists an agent is told to read first: a heading or sentence with one of
# these phrases, and the numbered or bulleted items right below it.
READ_TRIGGER = re.compile(
    r"\b(?:leia sempre|leia nesta ordem|ler nesta ordem|read always|always read|read in this order|read these first)\b",
    re.IGNORECASE,
)
LIST_ITEM = re.compile(r"^([ \t]*)(?:\d+[.)]|[-*+])[ \t]+(.*)$")


def without_code(text: str) -> str:
    """The text with fenced blocks and inline code blanked out."""
    out = []
    fence = ""
    for line in text.split("\n"):
        mark = FENCE.match(line)
        if fence:
            closing = mark.group(1) if mark else ""
            if closing and closing[0] == fence[0] and len(closing) >= len(fence) and line.strip() == closing:
                fence = ""
            out.append("")
        elif mark:
            fence = mark.group(1)
            out.append("")
        else:
            out.append(CODE_SPAN.sub(" ", line))
    return "\n".join(out)


def _in_order(text: str) -> list[tuple[str, str]]:
    found = [(m.start(), "wiki", m.group(1)) for m in WIKILINK.finditer(text)]
    found += [(m.start(), "md", m.group(1)) for m in MDLINK.finditer(text)]
    return [(kind, raw) for _, kind, raw in sorted(found)]


def wiki_target(raw: str) -> str | None:
    """`target` of `[[target#section|text]]`; None for a section of the same note or a web address."""
    target = raw.split("|", 1)[0].rstrip("\\").split("#", 1)[0].strip().replace("\\", "/")
    if URL_SCHEME.match(target) and not DRIVE.match(target):
        return None
    return target or None


def md_target(raw: str) -> str | None:
    """The path of a Markdown link when it points to a note; None for a web address or another file."""
    target = raw.strip()
    if target.startswith("<") and target.endswith(">"):
        target = target[1:-1].strip()
    target = target.replace("\\", "/")
    if URL_SCHEME.match(target) and not DRIVE.match(target):
        return None
    target = unquote(target.split("#", 1)[0].split("?", 1)[0]).strip()
    return target if target.casefold().endswith(NOTE_LINK_SUFFIXES) else None


def _without_md(relpath: str) -> str:
    return relpath[:-3] if relpath.casefold().endswith(".md") else relpath


class Resolver:
    """Turns a link target into the id of a file of the inventory."""

    def __init__(self, files: Iterable[Found]):
        self.files = {item.id: item for item in files}
        self.by_path = {path_key(item.path): item.id for item in self.files.values()}
        self.by_stem: dict[str, list[str]] = defaultdict(list)
        for item in self.files.values():
            name = file_name(item.relpath)
            if name.casefold().endswith(".md"):
                self.by_stem[name[:-3].casefold()].append(item.id)

    def path(self, source: str, target: str) -> str | None:
        target = target.replace("\\", "/")
        if DRIVE.match(target):
            return self.by_path.get(path_key(Path(target)))
        target = target.lstrip("/")
        folder = self.files[source].path.parent
        for base in (folder, *folder.parents):
            hit = self.by_path.get(path_key(base / target))
            if hit:
                return hit
        return None

    def wiki(self, source: str, target: str) -> str | None:
        stem = _without_md(target).strip("/")
        if "/" in stem:
            hit = self.path(source, stem + ".md")
            if hit:
                return hit
            tail = stem.casefold()
            candidates = []
            for key in self.by_stem.get(tail.rsplit("/", 1)[-1], ()):
                own = _without_md(self.files[key].relpath).casefold()
                if own == tail or own.endswith("/" + tail):
                    candidates.append(key)
        else:
            candidates = self.by_stem.get(stem.casefold(), [])
        if not candidates:
            return None
        root = self.files[source].root
        same = [key for key in candidates if self.files[key].root == root]
        return self.nearest(source, same or candidates)

    def nearest(self, source: str, candidates: list[str]) -> str:
        folder = [part.casefold() for part in self.files[source].relpath.split("/")[:-1]]

        def rank(key: str) -> tuple[int, int, str, str]:
            parts = [part.casefold() for part in self.files[key].relpath.split("/")]
            shared = 0
            for mine, theirs in zip(folder, parts[:-1]):
                if mine != theirs:
                    break
                shared += 1
            return (-shared, len(parts), "/".join(parts), key)

        return min(candidates, key=rank)

    def ref(self, source: str, kind: str, raw: str) -> tuple[str | None, str | None]:
        """A target of any root, for the reading lists: (id or None, the cleaned target).
        The target is None when the reference is not a note (a web address, a section)."""
        if kind == "wiki":
            target = wiki_target(raw)
            return (self.wiki(source, target) if target else None), target
        target = md_target(raw) if kind == "md" else raw.strip()
        if not target:
            return None, None
        hit = self.path(source, target)
        if hit is None and not target.casefold().endswith(".md"):
            hit = self.path(source, target + ".md")
        return hit, target


def links_of(source: str, text: str, resolver: Resolver) -> tuple[list[str], int, int]:
    """Ids of the same root this file links to, in order of first appearance;
    and how many distinct targets were unresolved or in another root."""
    root = resolver.files[source].root
    links: list[str] = []
    seen: set[str] = set()
    unresolved: set[tuple[str, str]] = set()
    cross: set[str] = set()
    for kind, raw in _in_order(without_code(text)):
        if kind == "wiki":
            target = wiki_target(raw)
            if target is None:
                continue
            hit = resolver.wiki(source, target)
            if hit is None and not target.casefold().endswith(".md") and ATTACHMENT.search(target):
                continue
        else:
            target = md_target(raw)
            if target is None:
                continue
            hit = resolver.path(source, target)
        if hit is None:
            unresolved.add((kind, target.casefold()))
        elif hit == source:
            continue
        elif resolver.files[hit].root != root:
            cross.add(hit)
        elif hit not in seen:
            seen.add(hit)
            links.append(hit)
    return links, len(unresolved), len(cross)


def read_list_items(text: str) -> list[str]:
    """The items of every "Leia SEMPRE" / "Leia nesta ordem" / "ler nesta ordem" list, in order.

    The list is the run of items (`1.`, `1)`, `-`, `*`, `+`) that starts at the
    first non-blank line below the phrase. Items nested deeper, and the lines
    that continue an item, are not items of the list. A line at the list's
    depth that is not an item ends it.
    """
    lines = text.split("\n")
    items: list[str] = []
    i = 0
    while i < len(lines):
        if not READ_TRIGGER.search(lines[i]):
            i += 1
            continue
        j = i + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        first = LIST_ITEM.match(lines[j]) if j < len(lines) else None
        if first is None:
            i += 1
            continue
        depth = len(first.group(1).expandtabs(4))
        while j < len(lines):
            line = lines[j].expandtabs(4)
            if not line.strip():
                j += 1
                continue
            item = LIST_ITEM.match(line)
            if item and len(item.group(1)) == depth:
                items.append(item.group(2))
            elif len(line) - len(line.lstrip()) <= depth:
                break
            j += 1
        i = j
    return items


def item_refs(item: str) -> list[tuple[str, str]]:
    """What a list item points to, in order: paths in code (`a/b.md`), wikilinks and Markdown links."""
    refs = []
    for m in CODE_SPAN.finditer(item):
        value = m.group(1).strip()
        # A wikilink written in code is picked up as a wikilink below.
        if not value.startswith("[[") and ("/" in value or value.casefold().endswith(".md")):
            refs.append((m.start(), "path", value))
    refs += [(m.start(), "wiki", m.group(1)) for m in WIKILINK.finditer(item)]
    refs += [(m.start(), "md", m.group(1)) for m in MDLINK.finditer(item)]
    return [(kind, value) for _, kind, value in sorted(refs)]
