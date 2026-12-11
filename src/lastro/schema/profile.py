"""The map of a notebook (`lastro.yaml`) and the workspace that lists them.

A profile says, for one notebook, which files are law, state, log, plan or
research, in which order an agent reads them, what is never sent to a model
and which marks the owner uses for a decision. Lastro maps a notebook; it
never moves or renames anything in it.

    lastro_profile: 1
    notebook: personal
    title: Personal notebook
    root: ../notes/personal            # relative to this file, or absolute
    language: pt-BR
    layers:                          # first match wins, in this order
      law: [constituicao.md, guia/**]
      state: [foco-e-pendencias.md]
      log: [agenda/**]
      plan: [planejamento/**]
      research: [documentos/**]
    read_order: [00-index.md, constituicao.md]
    include: ["**/*.md"]             # files of the notebook under root (the default)
    extra:                           # files outside root that belong to it
      - {path: ../skills/orquestrador/SKILL.md, layer: law}
    exclude: ["**/segredos/**"]      # never read, not even catalogued by content
    catalog_only: ["**/leads/**"]    # listed by name and size, never sent to a model
    decision_marks: ["Decisão", "REVOGADA", "NUNCA"]
    date_formats: [DD/MM/YYYY, DD/MM, YYYY-MM-DD]

Files that match no pattern are `loose`. Layers become reading tiers:
law and state are T1, log, plan and loose are T2, research is T3.

The workspace file lists the notebooks, the global notebook and the agent
memories:

    lastro_workspace: 1
    notebooks:
      - {name: personal, profile: profiles/personal.lastro.yaml, vault: vaults/personal}
    global: {name: global, profile: profiles/global.lastro.yaml, vault: vaults/global}
    agent_memory:
      - {agent: claude, kind: claude-memory, path: ~/.claude/projects/x/memory}
    reader:                          # who is who, for the reader header
      owner: Ana
      owner_aliases: Ana, the owner
      agents: Claude Code, Codex, Antigravity
      notebooks: "work (the day job), global (holds everywhere)"

YAML needs PyYAML (`pip install lastro[audit]`). A file written as JSON is
valid YAML and loads without it.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from lastro.schema.contracts import NOTEBOOK_RE

LAYER_NAMES = ("law", "state", "log", "plan", "research")
TIER_OF_LAYER = {"law": "T1", "state": "T1", "log": "T2", "plan": "T2", "loose": "T2", "research": "T3"}
AGENT_MEMORY_KINDS = ("claude-memory", "codex-memory", "agy-brain")


class ProfileError(ValueError):
    """A profile or workspace file is wrong. The message names the field."""


def load_mapping(path: str | Path) -> dict[str, Any]:
    text = Path(path).read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except ValueError:
        pass
    try:
        import yaml  # type: ignore[import-untyped]
    except ImportError as exc:
        raise ProfileError(f"{path} is YAML: install PyYAML (pip install lastro[audit]) or write it as JSON") from exc
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ProfileError(f"{path} does not hold a mapping")
    return data


@lru_cache(maxsize=512)
def _glob_regex(pattern: str) -> re.Pattern[str]:
    """`**` crosses folders, `*` and `?` stay inside one. Matching ignores case."""
    pattern = pattern.replace("\\", "/").strip("/")
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$", re.IGNORECASE)


def match_glob(relpath: str, pattern: str) -> bool:
    return bool(_glob_regex(pattern).match(relpath.replace("\\", "/").strip("/")))


def _patterns(data: dict[str, Any], key: str, where: str) -> tuple[str, ...]:
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ProfileError(f"{where}: {key} must be a list of patterns")
    return tuple(value)


def extra_relpath(path: Path, home: Path | None = None) -> str:
    """How the inventory names a file that lives outside the notebook root.

    The last four parts of its path, which keeps two copies of a skill in
    different agent folders apart. A file at most four parts below the home
    folder is written from `~/`, so the name of the user never enters an id,
    a pack or a report (`@extra/~/.codex/AGENTS.md`).
    """
    home = (home or Path.home()).resolve()
    try:
        below = path.resolve().relative_to(home).parts
    except ValueError:
        below = ()
    if below and len(below) <= 4:
        return "@extra/~/" + "/".join(below)
    return "@extra/" + "/".join((below or path.parts)[-4:])


@dataclass(frozen=True)
class ExtraFile:
    """A file outside the notebook root that belongs to the notebook.

    `relpath` is how the inventory names it: `@extra/` followed by the last
    four parts of its path, which keeps two copies of a skill in different
    agent folders apart.
    """

    path: Path
    layer: str
    relpath: str


@dataclass(frozen=True)
class Profile:
    notebook: str
    root: Path
    title: str = ""
    language: str = ""
    layers: dict[str, tuple[str, ...]] = field(default_factory=dict)
    read_order: tuple[str, ...] = ()
    include: tuple[str, ...] = ("**/*.md",)
    extra: tuple[ExtraFile, ...] = ()
    exclude: tuple[str, ...] = ()
    catalog_only: tuple[str, ...] = ()
    decision_marks: tuple[str, ...] = ()
    date_formats: tuple[str, ...] = ()
    source: Path | None = None

    def includes(self, relpath: str) -> bool:
        return any(match_glob(relpath, p) for p in self.include)

    def layer_of(self, relpath: str) -> str:
        """law, state, log, plan, research, or loose. An extra file keeps the layer it was given."""
        for item in self.extra:
            if relpath == item.relpath:
                return item.layer
        for name in LAYER_NAMES:
            if any(match_glob(relpath, p) for p in self.layers.get(name, ())):
                return name
        return "loose"

    def tier_of(self, relpath: str) -> str:
        return TIER_OF_LAYER[self.layer_of(relpath)]

    def is_excluded(self, relpath: str) -> bool:
        return any(match_glob(relpath, p) for p in self.exclude)

    def is_catalog_only(self, relpath: str) -> bool:
        return any(match_glob(relpath, p) for p in self.catalog_only)


def load_profile(path: str | Path) -> Profile:
    path = Path(path).resolve()
    data = load_mapping(path)
    where = str(path)
    if data.get("lastro_profile") != 1:
        raise ProfileError(f"{where}: lastro_profile must be 1")
    notebook = data.get("notebook")
    if notebook != "global" and not (isinstance(notebook, str) and NOTEBOOK_RE.match(notebook)):
        raise ProfileError(f"{where}: notebook must be a lowercase slug")
    root_text = data.get("root")
    if not isinstance(root_text, str) or not root_text.strip():
        raise ProfileError(f"{where}: root is missing")
    root = Path(os.path.expanduser(root_text))
    if not root.is_absolute():
        root = (path.parent / root).resolve()
    layers_data = data.get("layers", {})
    if not isinstance(layers_data, dict):
        raise ProfileError(f"{where}: layers must be a mapping")
    for name in layers_data:
        if name not in LAYER_NAMES:
            raise ProfileError(f"{where}: unknown layer {name!r} (use {', '.join(LAYER_NAMES)})")
    layers = {name: _patterns(layers_data, name, f"{where} layers") for name in layers_data}
    extra = []
    for i, item in enumerate(data.get("extra", []) or []):
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise ProfileError(f"{where}: extra[{i}] needs a path")
        layer = item.get("layer", "law")
        if layer not in LAYER_NAMES:
            raise ProfileError(f"{where}: extra[{i}] has an unknown layer {layer!r}")
        extra_path = Path(os.path.expanduser(item["path"]))
        if not extra_path.is_absolute():
            extra_path = (path.parent / extra_path).resolve()
        custom_rel = item.get("relpath")
        if custom_rel is not None:
            if not isinstance(custom_rel, str) or not custom_rel.startswith("@extra/") or "\\" in custom_rel or ".." in custom_rel.split("/"):
                raise ProfileError(f"{where}: extra[{i}].relpath must start with '@extra/' and have no '..'")
            rel = custom_rel
        else:
            rel = extra_relpath(extra_path)
        extra.append(ExtraFile(path=extra_path, layer=layer, relpath=rel))
    include = _patterns(data, "include", where) if "include" in data else ("**/*.md",)
    return Profile(
        notebook=notebook,
        root=root,
        title=str(data.get("title", "")),
        language=str(data.get("language", "")),
        layers=layers,
        read_order=_patterns(data, "read_order", where),
        include=include,
        extra=tuple(extra),
        exclude=_patterns(data, "exclude", where),
        catalog_only=_patterns(data, "catalog_only", where),
        decision_marks=_patterns(data, "decision_marks", where),
        date_formats=_patterns(data, "date_formats", where),
        source=path,
    )


@dataclass(frozen=True)
class NotebookEntry:
    name: str
    profile: Path
    vault: Path | None


@dataclass(frozen=True)
class AgentMemory:
    """A folder an agent writes on its own, outside any notebook."""

    agent: str
    kind: str
    path: Path
    layer: str = "T1"
    exclude: tuple[str, ...] = ()
    name: str = ""
    catalog_only: tuple[str, ...] = ()

    def is_excluded(self, relpath: str) -> bool:
        return any(match_glob(relpath, p) for p in self.exclude)

    def is_catalog_only(self, relpath: str) -> bool:
        return any(match_glob(relpath, p) for p in self.catalog_only)


@dataclass(frozen=True)
class Workspace:
    notebooks: tuple[NotebookEntry, ...]
    global_notebook: NotebookEntry | None
    agent_memory: tuple[AgentMemory, ...]
    source: Path
    # Who is who, for the reader header: owner, owner_aliases, agents, notebooks.
    reader_context: dict[str, str] = field(default_factory=dict)

    def all_notebooks(self) -> tuple[NotebookEntry, ...]:
        return self.notebooks + ((self.global_notebook,) if self.global_notebook else ())


def _resolve(base: Path, text: Any, where: str) -> Path:
    if not isinstance(text, str) or not text.strip():
        raise ProfileError(f"{where} is missing")
    p = Path(os.path.expanduser(text))
    return p if p.is_absolute() else (base / p).resolve()


def _entry(base: Path, item: Any, where: str) -> NotebookEntry:
    if not isinstance(item, dict):
        raise ProfileError(f"{where} must be a mapping")
    name = item.get("name")
    if name != "global" and not (isinstance(name, str) and NOTEBOOK_RE.match(name)):
        raise ProfileError(f"{where}: name must be a lowercase slug")
    vault = _resolve(base, item["vault"], f"{where}.vault") if item.get("vault") else None
    return NotebookEntry(name=name, profile=_resolve(base, item.get("profile"), f"{where}.profile"), vault=vault)


def load_workspace(path: str | Path) -> Workspace:
    path = Path(path).resolve()
    data = load_mapping(path)
    where = str(path)
    if data.get("lastro_workspace") != 1:
        raise ProfileError(f"{where}: lastro_workspace must be 1")
    base = path.parent
    items = data.get("notebooks", [])
    if not isinstance(items, list) or not items:
        raise ProfileError(f"{where}: notebooks must be a non-empty list")
    notebooks = tuple(_entry(base, item, f"{where} notebooks[{i}]") for i, item in enumerate(items))
    names = [n.name for n in notebooks]
    if len(set(names)) != len(names):
        raise ProfileError(f"{where}: a notebook name repeats")
    global_nb = _entry(base, data["global"], f"{where} global") if data.get("global") else None
    memories = []
    for i, item in enumerate(data.get("agent_memory", []) or []):
        if not isinstance(item, dict) or item.get("kind") not in AGENT_MEMORY_KINDS:
            raise ProfileError(f"{where} agent_memory[{i}]: kind must be one of {', '.join(AGENT_MEMORY_KINDS)}")
        layer = item.get("layer", "T1")
        if layer not in ("T1", "T2", "T3"):
            raise ProfileError(f"{where} agent_memory[{i}]: layer must be T1, T2 or T3")
        name = item.get("name") or f"{item['kind']}-{i}"
        if not NOTEBOOK_RE.match(name):
            raise ProfileError(f"{where} agent_memory[{i}]: name must be a lowercase slug")
        memories.append(AgentMemory(
            agent=str(item.get("agent", "")),
            kind=item["kind"],
            path=_resolve(base, item.get("path"), f"{where} agent_memory[{i}].path"),
            layer=layer,
            exclude=_patterns(item, "exclude", f"{where} agent_memory[{i}]"),
            name=name,
            catalog_only=_patterns(item, "catalog_only", f"{where} agent_memory[{i}]"),
        ))
    if len({m.name for m in memories}) != len(memories):
        raise ProfileError(f"{where}: an agent_memory name repeats")
    reader = data.get("reader", {}) or {}
    if not isinstance(reader, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in reader.items()):
        raise ProfileError(f"{where}: reader must map names to texts (owner, owner_aliases, agents, notebooks)")
    return Workspace(notebooks=notebooks, global_notebook=global_nb, agent_memory=tuple(memories), source=path,
                     reader_context=dict(reader))
