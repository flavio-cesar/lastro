"""Which notebook a memory note belongs to: keywords first, then the readers, then a person.

The keywords live in a file the owner writes in the output folder
(`roteamento.yaml`, YAML or JSON), so no name of a real project ever enters
the code:

    lastro_routing: 1
    notebooks:                        # keywords per notebook
      north: [north, beacon*, "weekly report"]
      global: [git, language]
    tie_break: [north, global]        # optional: who wins a tie of keywords
    memories:                         # optional: the notebook of a whole memory
      claude-north: north

A keyword matches whole words, ignoring case and accents; `beacon*` matches
every word that starts with "beacon"; a keyword of several words matches them
in a row. Three fields are read: the file name, the frontmatter `name` and the
`description` (or, with no frontmatter, the first heading). Each keyword
counts once per field it appears in, so a word in the file name usually counts
twice (file name and `name`).

Order, the first that decides:

    keywords   the notebook with the most hits, when it is alone at the top
    memory     no keyword at all: the notebook given to the whole memory
    readers    the `notebook` most verified claims of this note carry, then its card's
    tie_break  keywords tied at the top: the first of them in `tie_break`
    ambiguous  nothing decided: a person routes it (listed apart)
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lastro.consolidate import ConsolidateError
from lastro.consolidate.notes import Note
from lastro.pairs.candidates import plain
from lastro.schema.profile import ProfileError, load_mapping

ROUTING_FILE = "roteamento.yaml"
_TOKEN = re.compile(r"[a-z0-9]+")


def tokens(text: str) -> list[str]:
    return _TOKEN.findall(plain(text))


@dataclass(frozen=True)
class Keyword:
    words: tuple[str, ...]
    prefix: bool
    text: str

    def found_in(self, toks: list[str]) -> bool:
        size = len(self.words)
        for start in range(len(toks) - size + 1):
            window = toks[start:start + size]
            if all(w == k for w, k in zip(window[:-1], self.words[:-1])):
                last, want = window[-1], self.words[-1]
                if last == want or (self.prefix and last.startswith(want)):
                    return True
        return False


@dataclass(frozen=True)
class RoutingConfig:
    keywords: dict[str, tuple[Keyword, ...]] = field(default_factory=dict)
    tie_break: tuple[str, ...] = ()
    memories: dict[str, str] = field(default_factory=dict)
    source: Path | None = None


def _keyword(text: Any, where: str) -> Keyword:
    if not isinstance(text, str) or not text.strip():
        raise ConsolidateError(f"{where}: a keyword must be a non-empty text")
    prefix = text.strip().endswith("*")
    words = tuple(tokens(text.strip().rstrip("*")))
    if not words:
        raise ConsolidateError(f"{where}: the keyword {text!r} has no letters or digits")
    return Keyword(words, prefix, text.strip())


def load_config(path: Path, notebooks: set[str], memories: set[str]) -> RoutingConfig:
    """Read the routing file. A missing file routes by readers alone (the report says so)."""
    if not path.is_file():
        return RoutingConfig()
    try:
        data = load_mapping(path)
    except (OSError, ProfileError, ValueError) as exc:
        raise ConsolidateError(f"{path}: {exc}") from exc
    if data.get("lastro_routing") != 1:
        raise ConsolidateError(f"{path}: lastro_routing must be 1")
    table = data.get("notebooks") or {}
    if not isinstance(table, dict):
        raise ConsolidateError(f"{path}: notebooks must map each notebook to its keywords")
    keywords: dict[str, tuple[Keyword, ...]] = {}
    for name, items in table.items():
        if name not in notebooks:
            raise ConsolidateError(f"{path}: {name!r} is not a notebook of the workspace ({', '.join(sorted(notebooks))})")
        if not isinstance(items, list):
            raise ConsolidateError(f"{path}: notebooks.{name} must be a list of keywords")
        keywords[name] = tuple(_keyword(item, f"{path} notebooks.{name}") for item in items)
    tie = data.get("tie_break") or []
    if not isinstance(tie, list) or any(t not in notebooks for t in tie):
        raise ConsolidateError(f"{path}: tie_break must list notebooks of the workspace")
    mem = data.get("memories") or {}
    if not isinstance(mem, dict):
        raise ConsolidateError(f"{path}: memories must map a memory name to a notebook")
    for name, notebook in mem.items():
        if name not in memories:
            raise ConsolidateError(f"{path}: memories names {name!r}, which is not an agent memory of the workspace")
        if notebook not in notebooks:
            raise ConsolidateError(f"{path}: memories.{name} is {notebook!r}, not a notebook of the workspace")
    return RoutingConfig(keywords=keywords, tie_break=tuple(tie), memories=dict(mem), source=path)


@dataclass
class Route:
    notebook: str  # a notebook, "global" or "ambiguous"
    method: str  # keywords, memory, readers, cards, tie_break, none
    scores: dict[str, int] = field(default_factory=dict)
    readers: dict[str, int] = field(default_factory=dict)

    def why(self) -> str:
        parts = []
        if self.scores:
            parts.append("keywords " + ", ".join(f"{k} {v}" for k, v in sorted(self.scores.items(), key=lambda i: (-i[1], i[0]))))
        if self.readers:
            parts.append("readers " + ", ".join(f"{k} {v}" for k, v in sorted(self.readers.items(), key=lambda i: (-i[1], i[0]))))
        return "; ".join(parts) or "no keyword and no reader"


def keyword_scores(note: Note, config: RoutingConfig) -> dict[str, int]:
    fields = [tokens(note.stem), tokens(note.name), tokens(note.title)]
    scores: dict[str, int] = {}
    for notebook, keywords in config.keywords.items():
        hits = sum(1 for toks in fields for kw in keywords if toks and kw.found_in(toks))
        if hits:
            scores[notebook] = hits
    return scores


def route_note(note: Note, config: RoutingConfig, readers: Counter[str], card: str | None) -> Route:
    """The notebook of one note. `readers` counts the notebooks of its verified claims; `card` is its card's."""
    scores = keyword_scores(note, config)
    voted = {k: v for k, v in readers.items() if k != "ambiguous"}
    top: list[str] = []
    if scores:
        best = max(scores.values())
        top = sorted(k for k, v in scores.items() if v == best)
        if len(top) == 1:
            return Route(top[0], "keywords", scores, voted)
    elif note.memory in config.memories:
        return Route(config.memories[note.memory], "memory", scores, voted)
    if voted:
        best = max(voted.values())
        winners = sorted(k for k, v in voted.items() if v == best)
        if top:
            winners = [w for w in winners if w in top] or winners
        if len(winners) == 1:
            return Route(winners[0], "readers", scores, voted)
    if card and card != "ambiguous" and (not top or card in top):
        return Route(card, "cards", scores, voted)
    for notebook in config.tie_break:
        if notebook in top:
            return Route(notebook, "tie_break", scores, voted)
    return Route("ambiguous", "none", scores, voted)
